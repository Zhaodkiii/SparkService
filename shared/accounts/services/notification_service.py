"""Resolve the configured delivery service at the point of use."""

from django.conf import settings
from django.utils.module_loading import import_string


def _service():
    return import_string(settings.ACCOUNT_NOTIFICATION_SERVICE)


class NotificationService:
    @staticmethod
    def normalize_scene_key(scene):
        return _service().normalize_scene_key(scene)

    @staticmethod
    def send_phone_otp(**payload):
        return _service().send_phone_otp(**payload)

    @staticmethod
    def send_email_otp(**payload):
        return _service().send_email_otp(**payload)

    @staticmethod
    def send_account_banned_sms(**payload):
        return _service().send_account_banned_sms(**payload)
