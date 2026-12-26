"""Shared OSS connection factory. Object access rules remain in each domain."""

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


def bucket():
    import oss2

    if not settings.ALIYUN_ACCESS_KEY_ID or not settings.ALIYUN_ACCESS_KEY_SECRET:
        raise ImproperlyConfigured("OSS credentials not configured")
    return oss2.Bucket(
        oss2.Auth(settings.ALIYUN_ACCESS_KEY_ID, settings.ALIYUN_ACCESS_KEY_SECRET),
        settings.ALIYUN_OSS_ENDPOINT,
        settings.ALIYUN_OSS_BUCKET,
    )
