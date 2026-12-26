from .models import ChatMessage, ChatThread


def deactivate(*, user, now):
    return {
        "chat_sync.ChatMessage": ChatMessage.objects.filter(user=user).update(
            tombstone=True
        ),
        "chat_sync.ChatThread": ChatThread.objects.filter(user=user).update(
            is_deleted=True, deleted_at=now
        ),
    }
