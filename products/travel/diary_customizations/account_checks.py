from .models import Request, Delivery


def pending_requests(user):
    pending = Request.objects.filter(owner=user, deleted_at__isnull=True).exclude(
        status__in=("draft", "completed", "cancelled", "rejected")
    )
    return ["customization"] if pending.exists() else []


def deactivate(*, user, now):
    return {
        "customizations.revoked": Delivery.objects.filter(request__owner=user).update(status="withdrawn"),
        "customizations.deleted": Request.objects.filter(owner=user, deleted_at__isnull=True).update(deleted_at=now),
    }
