"""Shared FIFO task state. Public and private workers claim in creation order."""

from django.db.models import Q
from django.utils import timezone
from django.db import transaction
from .models import ResourceTask


@transaction.atomic
def enqueue(source):
    Upload = ResourceTask.upload.field.related_model
    Job = ResourceTask.delivery_job.field.related_model
    if not isinstance(source, (Upload, Job)) or source._state.adding:
        raise ValueError("Expected a saved upload or delivery job")
    field = "upload" if isinstance(source, Upload) else "delivery_job"
    if field == "delivery_job" and source.kind != "delivery":
        raise ValueError("Photos must never enter the resource queue")
    task, created = ResourceTask.objects.select_for_update().get_or_create(
        **{field: source}
    )
    if not created and task.status in ("queued", "processing"):
        # Duplicate completion must not reorder FIFO or revoke a live lease.
        return task
    if not created:
        task.status = "queued"
        task.lease = task.lease_until = None
        task.created_at = timezone.now()
        task.save()
    return task


def eligible():
    return Q(upload__status__in=["queued", "processing"]) | Q(
        delivery_job__kind="delivery",
        delivery_job__status__in=["queued", "processing"],
        delivery_job__request__deleted_at__isnull=True,
    ) & ~Q(delivery_job__request__status__in=["cancelled", "rejected"])
