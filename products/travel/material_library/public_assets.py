from django.db.models import Q
from .models import MaterialLibrary
from infrastructure.storage.diary import sign as preset_sign, prefix as preset_prefix
from infrastructure.storage import oss
from rest_framework.exceptions import PermissionDenied


def sign(key):
    if not key.startswith(preset_prefix() + "blobs/"):
        raise PermissionDenied("私人资源不能通过公共素材库访问")
    return preset_sign(key, oss.bucket)


def visible():
    return MaterialLibrary.objects.filter(
        Q(template__isnull=True) | Q(template__audience="public"),
        active=True,
        current__isnull=False,
        deleted_at__isnull=True,
    )
