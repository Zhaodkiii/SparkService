"""Retire metadata and enqueue private OSS cleanup in the same transaction."""

from datetime import timedelta
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from diary_customizations.models import Request, Job, CustomizationCleanup
from diary_customizations.storage import scope
from infrastructure.storage.cleanup import drain
from infrastructure.storage.oss import bucket


def retire_request(targets, pk, now):
    from diary_presets.models import Template

    with transaction.atomic():
        # Processor claims lock jobs before their parent.
        jobs = list(
            Job.objects.select_for_update().filter(request_id=pk).order_by("pk")
        )
        obj = targets.select_for_update().filter(pk=pk).first()
        if not obj or any(
            j.status == "processing" and j.lease_until and j.lease_until >= now
            for j in jobs
        ):
            return
        full = bool(obj.deleted_at or obj.status == "draft")
        if full:
            obj.deleted_at = obj.deleted_at or now
            obj.retired_at = now
            obj.deliveries.update(status="withdrawn")
            obj.events.update(message="", details={})
            obj.submissions.update(snapshot={})
            obj.brief = {}
            obj.title = "已删除定制"
            obj.internal_note = ""
            for delivery in obj.deliveries.select_related("version"):
                delivery.version.snapshot = {}
                delivery.version.save(update_fields=["snapshot"])
            Template.objects.filter(customization_id=obj.pk).update(
                title="已删除定制", draft={}, description="", active=False
            )
            obj.jobs.update(result={}, error="")
            obj.jobs.exclude(status="ready").update(
                status="abandoned", lease=None, lease_until=None
            )
            obj.assets.update(
                note="", object_key="", thumbnail_key="", status="deleted"
            )
        else:
            obj.assets.update(object_key="", thumbnail_key="", status="expired")
        obj.inputs_retired_at = now
        obj.save(
            update_fields=[
                "inputs_retired_at",
                "retired_at",
                "deleted_at",
                "brief",
                "title",
                "internal_note",
            ]
        )
        kind = "full" if full else "inputs"
        CustomizationCleanup.objects.create(operation=f"{kind}:{obj.pk}")


def retire_staging(candidates, pk, now):
    with transaction.atomic():
        job = candidates.select_for_update().filter(pk=pk).first()
        if not job:
            return
        if job.status != "ready":
            job.status = "abandoned"
            job.lease = job.lease_until = None
        job.staging_retired_at = now
        job.save(update_fields=["status", "lease", "lease_until", "staging_retired_at"])
        CustomizationCleanup.objects.create(operation=f"staging:{job.pk}")


def remove_private(row):
    import oss2

    kind, pk = row.operation.split(":", 1)
    if kind == "staging":
        job = Job.objects.select_related("request").get(
            pk=pk, staging_retired_at__isnull=False
        )
        base = scope(job.request)
        valid = (
            job.kind == "delivery"
            and job.status in ("ready", "abandoned")
            and job.object_key == f"{base}delivery-staging/{job.pk}/source.zip"
        ) or (
            job.kind == "asset"
            and job.status == "abandoned"
            and job.object_key
            in {f"{base}inputs/{job.pk}/photo.{ext}" for ext in ("png", "jpg")}
        )
        if not valid:
            raise ValueError("Unexpected staging key or state")
        bucket().delete_object(job.object_key)
        return
    obj = Request.objects.get(pk=pk, inputs_retired_at__isnull=False)
    base = scope(obj)
    if kind == "full" and obj.deleted_at and obj.retired_at:
        prefixes = [base]
    elif kind == "inputs" and (
        obj.deleted_at or obj.status in ("completed", "cancelled", "rejected")
    ):
        prefixes = [base + part for part in ("inputs/", "thumbnails/", "staging/")]
    else:
        raise ValueError("Unexpected retirement state")
    client = bucket()
    for prefix in prefixes:
        for item in oss2.ObjectIterator(client, prefix=prefix):
            if not item.key.startswith(prefix):
                raise ValueError("Unexpected private key")
            client.delete_object(item.key)


class Command(BaseCommand):
    help = "清理私人定制资料，默认预览，执行需 --execute（在 OSS 同地域运行）"

    def add_arguments(self, parser):
        parser.add_argument("--execute", action="store_true")

    def handle(self, *args, **opts):
        now = timezone.now()
        targets = Request.objects.filter(retired_at=None).filter(
            Q(deleted_at__lt=now - timedelta(days=1))
            | Q(
                deleted_at=None, status="draft", updated_at__lt=now - timedelta(days=30)
            )
            | Q(
                deleted_at=None,
                inputs_retired_at=None,
                status__in=["completed", "cancelled", "rejected"],
                updated_at__lt=now - timedelta(days=90),
            )
        )
        # A late refresh may sign a new PUT just before the one-day deadline.
        staging = (
            Job.objects.filter(
                created_at__lt=now - timedelta(hours=26), staging_retired_at=None
            )
            .filter(
                Q(status__in=["uploading", "failed", "abandoned"])
                | Q(kind="delivery", status="ready")
            )
            .exclude(lease_until__gte=now)
        )
        for candidates, retire in (
            (targets, retire_request),
            (staging, retire_staging),
        ):
            for pk in (
                candidates.order_by("created_at", "pk")
                .values_list("pk", flat=True)
                .iterator()
            ):
                self.stdout.write(f"{candidates.model.__name__} {pk}")
                if opts["execute"]:
                    retire(candidates, pk, now)
        if not opts["execute"]:
            self.stdout.write(
                f"仅预览，已登记待清理 {CustomizationCleanup.objects.count()} 项"
            )
            return
        done, failed = drain(CustomizationCleanup, remove_private, limit=1000)
        self.stdout.write(f"已清理 {done} 项")
        if failed:
            raise CommandError(f"{failed} 项清理失败，已保留重试记录")
