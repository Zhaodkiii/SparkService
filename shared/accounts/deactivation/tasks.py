import logging
from datetime import timedelta

from celery import shared_task
from django.core.files.storage import default_storage
from django.utils import timezone

from accounts.models import AccountDeactivation, BackupCleanup
from infrastructure.storage.cleanup import drain
from django.db.models import Count
from accounts.services.deactivation_service import DeactivationService

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=5,
)
def process_deactivation_task(self, deactivation_id: int, request_id: str):
    logger.info(
        "process_deactivation_task start deactivation_id=%s request_id=%s task_id=%s",
        deactivation_id,
        request_id,
        self.request.id,
    )
    try:
        result = DeactivationService.process_deactivation(
            deactivation_id=deactivation_id,
            request_id=request_id or "",
            task_id=self.request.id,
        )
        logger.info(
            "process_deactivation_task done deactivation_id=%s state=%s",
            result.get("deactivation_id"),
            result.get("state"),
        )
        return result
    except Exception as exc:
        retries = int(getattr(self.request, "retries", 0))
        max_retries = int(getattr(self, "max_retries", 0))
        logger.exception(
            "process_deactivation_task failed deactivation_id=%s request_id=%s task_id=%s retries=%s max_retries=%s",
            deactivation_id,
            request_id,
            self.request.id,
            retries,
            max_retries,
        )
        # Mark as failed only when this is the final retry attempt.
        if retries >= max_retries:
            DeactivationService.mark_failed(
                deactivation_id=deactivation_id,
                request_id=request_id or "",
                error_message=type(exc).__name__,
            )
        raise


@shared_task(bind=True, max_retries=2, default_retry_delay=60)
def schedule_deactivation_processing_task(self, limit: int = 50):
    now = timezone.now()
    rows = list(
        AccountDeactivation.objects.filter(
            state=AccountDeactivation.DeactivationState.SCHEDULED,
            scheduled_at__lte=now,
        )
        .order_by("scheduled_at", "id")
        .values_list("id", "request_id")[:limit]
    )
    task_ids = []
    for deactivation_id, request_id in rows:
        result = process_deactivation_task.delay(deactivation_id, request_id or "")
        task_ids.append(result.id)
    return {"status": "success", "scheduled_count": len(rows), "task_ids": task_ids}


def _expired_backups():
    return AccountDeactivation.objects.filter(
        state=AccountDeactivation.DeactivationState.COMPLETED,
        backup_expires_at__lte=timezone.now(),
    ).exclude(backup_uri="")


def _delete_backup(row):
    import re

    if not re.fullmatch(
        r"account_deactivation_backups/(?:[a-f0-9]{32}|user_[0-9]+/deactivation_[0-9]+(?:_[a-zA-Z0-9]+)?)\.json",
        row.key,
    ):
        raise ValueError("Unexpected backup key")
    if (
        AccountDeactivation.objects.filter(backup_uri=row.key)
        .exclude(pk__in=_expired_backups())
        .exists()
    ):
        raise ValueError("Backup still retained")
    # A retry after deletion but before SQL acknowledgement is safe.
    try:
        default_storage.delete(row.key)
    except FileNotFoundError:
        pass


def _clear_backup_pointer(row):
    _expired_backups().filter(backup_uri=row.key).update(
        backup_uri="", backup_checksum=""
    )


@shared_task(bind=True, max_retries=2, default_retry_delay=300)
def cleanup_deactivation_backups_task(self, limit: int = 100):
    expired = _expired_backups().exclude(
        backup_uri__in=BackupCleanup.objects.values("key")
    )
    for key in expired.order_by("backup_expires_at", "id").values_list(
        "backup_uri", flat=True
    )[:limit]:
        BackupCleanup.objects.get_or_create(key=key)
    done, failed = drain(
        BackupCleanup, _delete_backup, limit=limit, finish=_clear_backup_pointer
    )
    return {
        "status": "warning" if failed else "success",
        "cleaned_count": done,
        "failed_count": failed,
    }


@shared_task
def deactivation_health_check_task():
    cutoff = timezone.now() - timedelta(hours=24)
    stuck_count = AccountDeactivation.objects.filter(
        state__in=[
            AccountDeactivation.DeactivationState.DATA_BACKED_UP,
            AccountDeactivation.DeactivationState.ANONYMIZED,
            AccountDeactivation.DeactivationState.RELATED_DATA_DELETED,
            AccountDeactivation.DeactivationState.ACCOUNT_DISABLED,
        ],
        processed_at__lt=cutoff,
    ).count()
    stats = dict.fromkeys(AccountDeactivation.DeactivationState.values, 0)
    stats.update(
        dict(
            AccountDeactivation.objects.order_by()
            .values_list("state")
            .annotate(total=Count("pk"))
        )
    )
    return {
        "status": "healthy" if stuck_count == 0 else "warning",
        "stuck_count": stuck_count,
        "stats": stats,
        "timestamp": timezone.now().isoformat(),
    }
