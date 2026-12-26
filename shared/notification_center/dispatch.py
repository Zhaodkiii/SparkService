"""Durable reservations for irreversible provider calls."""

from datetime import timedelta
from django.utils import timezone
from rest_framework.exceptions import APIException
from .models import DispatchClaim


class CampaignConflict(APIException):
    status_code = 409
    default_detail = "该请求编号已用于其他发送内容，请确认后重新提交"


def submit_once(*, intent_id, recipient_key, channel, sender, **kwargs):
    claim, created = DispatchClaim.objects.get_or_create(
        intent_id=intent_id, recipient_key=recipient_key, channel=channel
    )
    if not created:
        if claim.message_id:
            return claim.message
        DispatchClaim.objects.filter(
            pk=claim.pk,
            outcome="sending",
            started_at__lte=timezone.now() - timedelta(minutes=5),
        ).update(outcome="unknown")
        return None
    try:
        message = sender(**kwargs)
        if message.intent_id not in (None, intent_id):
            raise ValueError("message_intent_conflict")
        DispatchClaim.objects.filter(pk=claim.pk).update(
            message=message, outcome="recorded"
        )
        return message
    except Exception:
        DispatchClaim.objects.filter(pk=claim.pk).update(outcome="unknown")
        raise
