from .models import ManagedFile


def deactivate(*, user, now):
    return {
        "file_manager.ManagedFile": ManagedFile.objects.filter(user=user).update(
            is_deleted=True, deleted_at=now
        )
    }
