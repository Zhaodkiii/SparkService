from django.apps import apps


def deactivate(*, user, now):
    stats = {}
    for model in apps.get_app_config("medical").get_models():
        fields = {field.name for field in model._meta.fields}
        if {"user", "is_deleted", "deleted_at"} <= fields:
            manager = getattr(model, "all_objects", model.objects)
            stats[model._meta.label] = manager.filter(
                user=user, is_deleted=False
            ).update(is_deleted=True, deleted_at=now)
    return stats
