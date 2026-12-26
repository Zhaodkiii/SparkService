"""Durable deletion claims. Network calls never run under a row lock."""

import logging
import uuid
from datetime import timedelta

from django.db import models, transaction
from django.utils import timezone

logger = logging.getLogger(__name__)


class CleanupClaim(models.Model):
    lease = models.UUIDField(null=True, editable=False)
    available_at = models.DateTimeField(null=True, db_index=True)
    attempts = models.PositiveIntegerField(default=0)
    last_error = models.CharField(max_length=120, blank=True, default="")

    class Meta:
        abstract = True


def drain(model, remove, *, limit=100, finish=None):
    done = failed = 0
    now = timezone.now()
    due = model.objects.filter(
        models.Q(available_at=None) | models.Q(available_at__lte=now)
    )
    ids = list(due.order_by("pk").values_list("pk", flat=True)[:limit])
    for pk in ids:
        token = uuid.uuid4()
        if not due.filter(pk=pk).update(
            lease=token,
            available_at=timezone.now() + timedelta(minutes=10),
            attempts=models.F("attempts") + 1,
        ):
            continue
        claim = model.objects.filter(pk=pk, lease=token)
        row = claim.first()
        if not row:
            continue
        try:
            remove(row)
            with transaction.atomic():
                if not claim.select_for_update().first():
                    continue
                if finish:
                    finish(row)
                claim.delete()
                done += 1
        except Exception as exc:
            seconds = min(86400, 60 * 2 ** min(11, row.attempts - 1))
            failed += claim.update(
                lease=None,
                available_at=timezone.now() + timedelta(seconds=seconds),
                last_error=type(exc).__name__[:120],
            )
            logger.error(
                "Cleanup failed model=%s id=%s reason=%s",
                model._meta.label,
                pk,
                type(exc).__name__,
            )
    return done, failed
