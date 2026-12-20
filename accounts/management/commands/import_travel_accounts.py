"""Rehearse one immutable TravelDiary account snapshot on a disposable database."""
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from django.conf import settings
from django.contrib.auth.hashers import identify_hasher, is_password_usable
from django.contrib.auth.models import User
from django.core.exceptions import MultipleObjectsReturned, ObjectDoesNotExist, ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connection, transaction

from accounts.models import (
    AccountProfile, DeviceLoginCredential, SocialIdentity, TravelImportMap, TrustedDevice,
)
from accounts.services.identity_scope_service import IdentityScopeService

SCOPE = IdentityScopeService.TRAVEL
MODELS = (User, AccountProfile, SocialIdentity, DeviceLoginCredential, TrustedDevice)
LABELS = {m._meta.label_lower: m for m in MODELS}


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


def target_digest(obj):
    return digest({f.attname: getattr(obj, f.attname) for f in obj._meta.concrete_fields})


def check_target():
    db = connection.settings_dict
    sqlite = connection.vendor == "sqlite" and (
        db["NAME"] == ":memory:" or str(db["NAME"]).startswith("file:memorydb_default?mode=memory")
    )
    mysql = (
        connection.vendor == "mysql"
        and re.fullmatch(r"/tmp/tdmysql\.[\w-]+/db\.sock", db["HOST"])
        and db["NAME"] in ("merge_rehearsal", "test_merge_rehearsal")
        and db["OPTIONS"] == {"charset": "utf8mb4"}
    )
    if settings.SETTINGS_MODULE != "SparkService.test_settings" or not (sqlite or mysql):
        raise CommandError("Only the disposable local rehearsal database is allowed.")
    # In-memory CLI runs start from scratch. Never create tables in a persistent DB.
    if sqlite and not connection.introspection.table_names():
        with connection.schema_editor() as schema:
            for model in (*MODELS, TravelImportMap):
                schema.create_model(model)


def validate_hash(value, *, password=False):
    if password and value and not is_password_usable(value):
        return
    try:
        hasher = identify_hasher(value)
        hasher.decode(value)
    except (AssertionError, AttributeError, IndexError, ValueError, TypeError):
        raise CommandError("Unsupported password or device hash.") from None


def parse_snapshot(rows):
    if not isinstance(rows, list) or not rows:
        raise CommandError("Expected a non-empty dumpdata JSON array.")
    grouped = {m: {} for m in MODELS}
    for row in rows:
        model = LABELS.get(row["model"])
        fields = row["fields"].copy()
        pk = row["pk"]
        if not model or type(pk) is not int or pk < 1 or pk in grouped[model]:
            raise CommandError("Unexpected model, duplicate or invalid source key.")
        if model is User:
            if (fields.pop("groups", []) or fields.pop("user_permissions", [])
                    or fields.get("is_staff") is not False or fields.get("is_superuser") is not False):
                raise CommandError("Privileged users require a separate review.")
            validate_hash(fields["password"], password=True)
        elif model is DeviceLoginCredential:
            validate_hash(fields["secret_hash"])
        if model in (TrustedDevice, SocialIdentity, DeviceLoginCredential):
            scope_key = "identity_scope" if model is DeviceLoginCredential else "bundle_id"
            if fields[scope_key] != SCOPE or fields.get("bundle_identifier", "") not in ("", SCOPE):
                raise CommandError("Missing or conflicting travel scope.")
        names = {f.name for f in model._meta.concrete_fields if not f.primary_key}
        if model is TrustedDevice:
            fields.setdefault("push_environment", "")
        if fields.keys() != names:
            raise CommandError(f"Unexpected field set for {model._meta.label_lower}.")
        if "user" in fields and fields["user"] is not None and type(fields["user"]) is not int:
            raise CommandError("Invalid owner reference.")
        values = {}
        for field in model._meta.concrete_fields:
            if field.primary_key:
                continue
            value = fields[field.name]
            if field.is_relation:
                if not field.null and value is None:
                    raise CommandError("Missing owner.")
            else:
                value = field.clean(value, None)
            values[field.attname] = value
        grouped[model][pk] = (digest(row), values)
    users = grouped[User].keys()
    identities = [fields for _, fields in grouped[SocialIdentity].values()]
    if {item["user_id"] for item in identities} != users:
        raise CommandError("Each owner must have a verified travel identity in this snapshot.")
    devices = {item["device_id"] for _, item in grouped[DeviceLoginCredential].values()}
    for item in identities:
        uid = item["provider_uid"]
        if uid.strip() != uid or (item["provider"] == "device" and uid not in devices):
            raise CommandError("Invalid identity or missing device credential.")
        if item["provider"] == "phone" and not re.fullmatch(r"\+[1-9]\d{6,14}", uid):
            raise CommandError("Expected canonical phone identity.")
        if item["provider"] == "email" and uid.lower() != uid:
            raise CommandError("Expected canonical email identity.")
    return grouped


def insert(model, values, lookup):
    # bulk_create bypasses application signals. Restore source timestamps after
    # Django's auto_now/auto_now_add pre_save handling.
    obj = model(**values)
    model.objects.bulk_create([obj])
    if obj.pk is None:
        # MySQL does not return primary keys from bulk_create. Re-read
        # by the same unique key validated in the transaction.
        obj = model.objects.get(**(lookup or {"username": values["username"]}))
    stamps = {f.attname: values[f.attname] for f in model._meta.concrete_fields
              if getattr(f, "auto_now", False) or getattr(f, "auto_now_add", False)}
    if stamps:
        model.objects.filter(pk=obj.pk).update(**stamps)
    obj.refresh_from_db()
    return obj


def process(grouped, batch, apply):
    seen = set()
    owners = {}
    counts = Counter()

    def reserve(kind, *key):
        slot = (kind, *key)
        if slot in seen:
            raise CommandError(f"Duplicate {kind} in snapshot.")
        seen.add(slot)

    for model in MODELS:
        label = model._meta.label_lower
        for pk, (source_digest, values) in sorted(grouped[model].items()):
            owner = values.get("user_id")
            if owner is not None:
                if owner not in owners:
                    raise CommandError("Unknown owner.")
                values["user_id"] = owners[owner]
            mapping = TravelImportMap.objects.filter(model_label=label, source_pk=str(pk)).first()
            alias = None
            lookup = {}
            if model is User:
                name = values["username"]
                reserve("username", name.casefold())
                if values["email"]:
                    reserve("email", values["email"].casefold())
                if not mapping:
                    users = IdentityScopeService.scoped_users(SCOPE)
                    if (users.filter(username__iexact=name).exists()
                            or TravelImportMap.objects.filter(username_alias__iexact=name).exists()
                            or (values["email"] and users.filter(email__iexact=values["email"]).exists())):
                        raise CommandError("Existing travel account conflict.")
                    if User.objects.filter(username__iexact=name).exists():
                        alias = name
                        internal_name = f"travel_import_{pk}_{source_digest[:16]}"
                        reserve("username", internal_name.casefold())
                        if User.objects.filter(username__iexact=internal_name).exists():
                            raise CommandError("Internal username conflict.")
                        values["username"] = internal_name
                        counts["aliases"] += 1
            else:
                keys = {
                    SocialIdentity: ("bundle_id", "provider", "provider_uid"),
                    DeviceLoginCredential: ("identity_scope", "device_id"),
                    TrustedDevice: ("bundle_id", "device_id", "user_id"),
                    AccountProfile: ("user_id",),
                }[model]
                lookup = {k: values[k] for k in keys}
                reserve(label, *(str(v).casefold() for v in lookup.values()))
            if mapping:
                obj = model.objects.filter(pk=mapping.target_pk).first()
                if (mapping.identity_scope != SCOPE or mapping.source_digest != source_digest
                        or not obj or mapping.target_digest != target_digest(obj)
                        or (owner is not None and obj.user_id != values["user_id"])):
                    raise CommandError(f"Source or target drift for {label}.")
                counts["skipped"] += 1
            else:
                if lookup and model.objects.filter(**lookup).exists():
                    raise CommandError(f"Existing {label} conflict.")
                counts["planned"] += 1
                obj = None
                if apply:
                    obj = insert(model, values, lookup)
                    TravelImportMap.objects.bulk_create([TravelImportMap(
                        batch_id=batch, model_label=label, source_pk=str(pk),
                        target_pk=str(obj.pk), identity_scope=SCOPE, username_alias=alias,
                        source_digest=source_digest, target_digest=target_digest(obj),
                    )])
                    counts["inserted"] += 1
            if model is User:
                # Temporary negative keys let dry runs validate foreign keys
                # and duplicates without allocating database IDs.
                owners[pk] = obj.pk if obj else -pk
    return counts


class Command(BaseCommand):
    help = "Rehearse synthetic TravelDiary account fixtures locally. Default is dry-run."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("snapshot")
        parser.add_argument("--batch", required=True)
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        check_target()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", options["batch"]):
            raise CommandError("Invalid batch identifier.")
        try:
            grouped = parse_snapshot(json.loads(Path(options["snapshot"]).read_text(encoding="utf-8")))
            with transaction.atomic():
                counts = process(grouped, options["batch"], options["apply"])
        except (OSError, ValueError, TypeError, KeyError, AttributeError, ValidationError, DatabaseError, OverflowError, MultipleObjectsReturned, ObjectDoesNotExist):
            raise CommandError("Invalid snapshot or database conflict. No rows committed.") from None
        self.stdout.write(json.dumps({
            "mode": "apply" if options["apply"] else "dry-run", "batch": options["batch"],
            "source": {m._meta.label_lower: len(rows) for m, rows in grouped.items()},
            "ephemeral": connection.vendor == "sqlite", **counts,
        }, sort_keys=True))
