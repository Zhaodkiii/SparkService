"""Per-kind catalogue adapters. Price, grants and ownership stay in billing."""
from django.conf import settings
from django.utils.module_loading import import_string


def provider(kind):
    return import_string(settings.BILLING_CONTENT_PROVIDERS[kind])
