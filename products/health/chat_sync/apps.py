from django.apps import AppConfig


class ChatSyncConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "chat_sync"

    def ready(self):
        from chat_sync import signals  # noqa: F401

        from accounts.events import session_invalidated

        session_invalidated.connect(
            _invalidate, dispatch_uid="chat_sync.session_invalidated"
        )


def _invalidate(sender, kind, session_id, reason, **kwargs):
    from .events import ChatSyncNotifier

    if kind == "device":
        ChatSyncNotifier.notify_device_session_invalidated(session_id, reason=reason)
    elif kind == "web":
        ChatSyncNotifier.notify_web_session_invalidated(session_id, reason=reason)
