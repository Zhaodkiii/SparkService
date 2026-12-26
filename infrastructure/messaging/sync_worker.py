"""Lease, retry and recovery policy shared by all resource transfer jobs."""

from datetime import timedelta
from django.db.models import Q
from django.dispatch import Signal
from django.utils import timezone
from .sync_protocol import SyncError

source_finished = Signal()
ACTIVE = {
    "preflighting",
    "queued",
    "checking",
    "outcome_unknown",
    "committed",
    "committed_verification_pending",
    "verifying",
}


def execute(pk, *, model, kind, engine, source_step, enqueue):
    token = engine.claim(pk)
    if not token:
        return
    repeat = False
    try:
        t = model.objects.get(pk=pk)
        if t.state not in ACTIVE:
            return
        engine.heartbeat(pk, token, attempts=t.attempts + 1)
        t.refresh_from_db()
        if t.side == "source":
            repeat = source_step(t, token)
        else:
            from django.conf import settings

            if (
                not settings.MATERIAL_SYNC_RECEIVER_ENABLED
                or settings.MATERIAL_SYNC_ENVIRONMENT_ID != "production"
            ):
                raise SyncError("RECEIVER_DISABLED", "生产接收已停用，请检查配置")
            if t.state == "preflighting":
                engine.receiver_preflight(t, token)
            else:
                engine.receiver_import(t, token)
    except SyncError as error:
        t = model.objects.get(pk=pk)
        if t.side == "source" and error.retryable:
            t.state = (
                "preflighting"
                if not t.remote_preflight_id or t.state == "preflighting"
                else "outcome_unknown"
            )
            failures = t.result.get("network_failures", 0) + 1
            t.result = {
                **t.result,
                "error_code": error.code,
                "message": error.message,
                "retryable": True,
                "network_failures": failures,
                "manual_retry": failures >= 3,
            }
            if failures >= 3 and t.state == "preflighting":
                t.state = "failed"
            t.save()
            repeat = failures < 3
        else:
            engine.fail(t, error)
    except Exception:
        t = model.objects.get(pk=pk)
        engine.fail(
            t, SyncError("TASK_ERROR", "任务执行失败，请检查服务日志或重新预检", True)
        )
    finally:
        model.objects.filter(pk=pk, lease_token=token).update(
            lease_until=None, lease_token=""
        )
        current = model.objects.get(pk=pk)
        if current.side == "source" and (
            current.state in ("ready", "succeeded", "failed", "conflict", "expired")
            or current.result.get("manual_retry")
        ):
            source_finished.send_robust(sender=model, kind=kind, task_id=pk)
        if repeat:
            # Fast normal polling, bounded backoff; retain slower network retries.
            delay = (
                10
                if current.result.get("network_failures")
                else min(5, 1 + current.attempts // 3)
            )
            enqueue(pk, delay)


def recover(model, enqueue):
    now = timezone.now()
    model.objects.filter(state="ready", expires_at__lt=now).update(state="expired")
    due = (
        model.objects.filter(
            state__in=ACTIVE, updated_at__lt=now - timedelta(seconds=30)
        )
        .filter(Q(lease_until__isnull=True) | Q(lease_until__lt=now))
        .filter(Q(result__manual_retry__isnull=True) | Q(result__manual_retry=False))
    )
    for pk in due.order_by("updated_at", "pk").values_list("pk", flat=True)[:50]:
        enqueue(pk)
