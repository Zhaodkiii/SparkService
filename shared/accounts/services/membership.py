"""Product binding for login and deactivation. Providers resolve lazily."""

from django.conf import settings
from django.utils.module_loading import import_string


def membership():
    return import_string(settings.HEALTH_MEMBERSHIP_SERVICE)()
