from django.apps import AppConfig


class AiConfigConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "ai_config"

    def ready(self):
        from accounts.events import device_verified

        device_verified.connect(_grant_trial, dispatch_uid="ai_config.device_verified")


def _grant_trial(sender, user, bundle_id, device_id, request_id, **kwargs):
    from .services import TrialService

    TrialService.try_grant_auto_trial_for_login_device(
        user=user, bundle_id=bundle_id, device_id=device_id, request_id=request_id
    )
