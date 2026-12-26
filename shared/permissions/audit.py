from django.conf import settings
from django.utils.module_loading import import_string


def write_audit_log(request, **event):
    return import_string(settings.ADMIN_AUDIT_WRITER)(request, **event)


def audit_records():
    from django.apps import apps
    return apps.get_model(settings.ADMIN_AUDIT_MODEL).objects
