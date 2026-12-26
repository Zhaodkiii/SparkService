from __future__ import annotations

import logging

from django.conf import settings
from django.utils.module_loading import import_string
from celery import shared_task
from django.db import models, transaction
from django.utils import timezone

from notification_center.models import NotificationOutbox
from notification_center.services import NotificationCenterService

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=5,
)
def execute_notification_campaign_task(self, campaign_id: int, request_id: str = ""):
    logger.info(
        "execute_notification_campaign_task start campaign_id=%s request_id=%s task_id=%s",
        campaign_id,
        request_id,
        self.request.id,
    )
    result = NotificationCenterService.execute_campaign(
        campaign_id=campaign_id,
        request_id=request_id or "",
        task_id=self.request.id,
    )
    logger.info(
        "execute_notification_campaign_task done campaign_id=%s status=%s success=%s failure=%s",
        campaign_id,
        result.get("status"),
        result.get("success_count"),
        result.get("failure_count"),
    )
    return result


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=5,
)
def execute_sms_otp_intent_task(self, intent_id: int, message_id: int):
    return NotificationCenterService.execute_phone_otp_intent(
        intent_id=intent_id,
        message_id=message_id,
        task_id=self.request.id,
    )


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=5,
)
def execute_email_otp_intent_task(self, intent_id: int, message_id: int):
    return NotificationCenterService.execute_email_otp_intent(
        intent_id=intent_id,
        message_id=message_id,
        task_id=self.request.id,
    )


def _dispatch(row):
    data = row.payload
    if row.event_type in settings.NOTIFICATION_DISPATCHERS:
        task = import_string(settings.NOTIFICATION_DISPATCHERS[row.event_type])
        return task.delay(data["intent_id"], data["event_id"])
    if (
        row.aggregate_type == "notification_campaign"
        and row.event_type == "notification.campaign.dispatch"
    ):
        return execute_notification_campaign_task.delay(
            data["campaign_id"], data.get("request_id", "")
        )
    if row.aggregate_type == "notification_intent":
        tasks = {
            "notification.sms_otp.dispatch": execute_sms_otp_intent_task,
            "notification.email_otp.dispatch": execute_email_otp_intent_task,
        }
        if row.event_type in tasks:
            return tasks[row.event_type].delay(data["intent_id"], data["message_id"])
    raise ValueError("unsupported_notification_outbox_event")


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=10,
)
def relay_notification_outbox_task(self):
    from datetime import timedelta

    now = timezone.now()
    status = NotificationOutbox.Status
    with transaction.atomic():
        rows = list(
            NotificationOutbox.objects.select_for_update(skip_locked=True)
            .filter(status__in=[status.PENDING, status.FAILED])
            .filter(
                models.Q(available_at__isnull=True) | models.Q(available_at__lte=now)
            )
            .order_by("created_at", "id")[:100]
        )
        NotificationOutbox.objects.filter(pk__in=[row.pk for row in rows]).update(
            status=status.PROCESSING, attempts=models.F("attempts") + 1, updated_at=now
        )

    processed = failed = 0
    for row in rows:
        # An eager worker may already have completed this row or a recovery
        # worker may have handed it off again. Only update our own attempt.
        claim = NotificationOutbox.objects.filter(
            pk=row.pk, attempts=row.attempts + 1, status=status.PROCESSING
        )
        try:
            task = _dispatch(row)
        except Exception as exc:
            # Beat polls due rows every minute. Do not abandon the rest of this batch.
            delay = min(3600, 60 * 2 ** min(row.attempts, 6))
            failed += claim.update(
                status=status.FAILED,
                last_error=type(exc).__name__,
                available_at=timezone.now() + timedelta(seconds=delay),
                updated_at=timezone.now(),
            )
            logger.error(
                "Outbox dispatch failed id=%s type=%s", row.pk, type(exc).__name__
            )
            continue
        claim.update(
            payload={**row.payload, "downstream_task_id": getattr(task, "id", "")},
            last_error="",
            updated_at=timezone.now(),
        )
        processed += 1
    return {"processed": processed, **({"failed": failed} if failed else {})}


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=5,
)
def reconcile_notification_outbox_task(self):
    requeued = NotificationCenterService.requeue_stuck_outbox()
    if requeued:
        relay_notification_outbox_task.delay()
    return {"requeued": requeued}


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=5,
)
def poll_sms_delivery_receipts_task(self):
    return NotificationCenterService.poll_pending_sms_deliveries()
