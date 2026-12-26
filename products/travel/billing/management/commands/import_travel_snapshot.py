"""Immutable local rehearsal of travel-only business objects after account mapping.

Preserve externally visible PKs. Never infer a relation from a coincident Health
ID. No signals, dispatch, ledger replay, account merges or overwrite operations.
"""
import json
import re
from collections import Counter
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core import serializers
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction, DatabaseError

from accounts.management.commands.import_travel_accounts import check_target, digest, target_digest
from accounts.models import TravelImportMap
from accounts.services.identity_scope_service import IdentityScopeService as Scope

APPS = frozenset(('billing','print_orders','diary_customizations','diary_presets','material_library',
                  'font_library','ai_runtime','ai_production','support_center','regions','public_experience'))
# Do not import temporary credentials, external delivery queues, test payments or keys.
EXCLUDED = frozenset(('billing.walletsession','billing.webhookdelivery','print_orders.paymentconfig',
                      'print_orders.paymentprobe','ai_runtime.credentialversion','public_experience.invitationotp'))


def target_for(label, source):
    return TravelImportMap.objects.filter(model_label=label, source_pk=str(source),
                                          identity_scope=Scope.TRAVEL).first()


def stage(rows):
    if not isinstance(rows, list) or not rows:
        raise CommandError('Expected a non-empty dumpdata list.')
    objects = {}
    for row in rows:
        label = str(row['model']).lower()
        if label.split('.')[0] not in APPS or label in EXCLUDED or not row.get('pk'):
            raise CommandError('Unsupported model or absent primary key.')
        model = apps.get_model(label)
        fields = {f.name for f in model._meta.concrete_fields if not f.primary_key}
        if fields != set(row['fields']):
            raise CommandError(f'{label}: schema differs from the target, explicit conversion required.')
        obj = next(serializers.deserialize('python', [row])).object
        key = (model._meta.label_lower, str(obj.pk))
        if key in objects:
            raise CommandError(f'{label}: repeated source primary key.')
        if hasattr(obj, 'rc_project_id') and obj.rc_project_id != settings.TRAVEL_REVENUECAT_PROJECT_ID:
            raise CommandError('Wrong travel RevenueCat project.')
        objects[key] = (obj, digest(row))
    return objects


def load(rows, batch, apply):
    check_target()
    staged = stage(rows)
    pending = {}
    counts = Counter()
    with transaction.atomic():
        for key, (obj, fingerprint) in staged.items():
            label, pk = key
            mapping = target_for(label, pk)
            found = type(obj).objects.select_for_update().filter(pk=obj.pk).first()
            if mapping:
                if (mapping.target_pk != pk or mapping.source_digest != fingerprint or
                        found is None or target_digest(found) != mapping.target_digest):
                    raise CommandError(f'{label}: snapshot or destination changed.')
                counts['unchanged'] += 1
                continue
            if found:
                raise CommandError(f'{label}: destination primary key occupied. No records overwritten.')
            pending[key] = (obj, fingerprint)

        # Resolve non-null parents first. Nullable cycles are linked in a second pass.
        links = []
        created = []
        while pending:
            ready = []
            for key, (obj, fingerprint) in pending.items():
                dependencies = []
                replacements = {}
                for field in obj._meta.concrete_fields:
                    if not field.is_relation:
                        continue
                    value = getattr(obj, field.attname)
                    if value is None:
                        continue
                    parent_label = field.related_model._meta.label_lower
                    target = (parent_label, str(value))
                    if target in pending:
                        if field.null:
                            links.append((obj, field.attname, value))
                            setattr(obj, field.attname, None)
                        else:
                            dependencies.append(target)
                        continue
                    mapping = target_for(*target)
                    if mapping is None:
                        raise CommandError(f'{key[0]}.{field.name}: unverified parent.')
                    parent = field.related_model.objects.filter(pk=mapping.target_pk).first()
                    if parent is None:
                        raise CommandError(f'{key[0]}.{field.name}: mapped parent missing.')
                    if parent_label == 'auth.user' and Scope.scope_for_user(parent) != Scope.TRAVEL:
                        raise CommandError('Travel identity required.')
                    if parent_label == "auth.user":
                        # Revisit blocked rows using their original source IDs.
                        replacements[field.attname] = parent.pk
                    elif str(parent.pk) != str(value):
                        raise CommandError("Unexpected remapped business key.")
                if not dependencies:
                    for name, value in replacements.items():
                        setattr(obj, name, value)
                    ready.append((key, obj, fingerprint))
            if not ready:
                raise CommandError('Unresolved required dependency cycle.')
            for key, obj, fingerprint in ready:
                # raw insert preserves historical timestamps. Do not invoke domain hooks.
                fields = list(obj._meta.local_concrete_fields)
                obj.__class__._base_manager._insert([obj], fields=fields, raw=True)
                obj.refresh_from_db()
                mapping = TravelImportMap.objects.create(
                    batch_id=batch, model_label=key[0], source_pk=key[1], target_pk=key[1],
                    identity_scope=Scope.TRAVEL, source_digest=fingerprint, target_digest=target_digest(obj))
                created.append((obj, mapping))
                counts[key[0]] += 1
                del pending[key]
        for obj, field_name, value in links:
            type(obj).objects.filter(pk=obj.pk).update(**{field_name: value})
        for obj, mapping in created:
            obj.refresh_from_db()
            mapping.target_digest = target_digest(obj)
            mapping.save(update_fields=['target_digest'])
        if not apply:
            transaction.set_rollback(True)
    return dict(counts)


class Command(BaseCommand):
    help = 'Local-only travel business snapshot rehearsal. Default rolls back every row.'

    def add_arguments(self, parser):
        parser.add_argument('snapshot', type=Path)
        parser.add_argument('--batch', required=True)
        parser.add_argument('--apply', action='store_true')

    def handle(self, **options):
        check_target()
        batch = options['batch']
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', batch):
            raise CommandError('Invalid batch.')
        try:
            counts = load(json.loads(options['snapshot'].read_text()), batch, options['apply'])
        except (OSError, ValueError, LookupError, TypeError, AttributeError, DatabaseError, serializers.base.DeserializationError) as exc:
            raise CommandError(f'Rehearsal rolled back: {type(exc).__name__}. Check input schema and conflicts.') from None
        self.stdout.write(json.dumps({'batch':batch, 'mode':'apply' if options['apply'] else 'dry-run',
                                      'counts':counts}, sort_keys=True))
