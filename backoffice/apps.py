from django.apps import AppConfig


class BackofficeConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "backoffice"

    def ready(self):
        from django.db.models.signals import pre_save
        from django_celery_results.models import TaskResult

        pre_save.connect(
            _omit_arguments, sender=TaskResult, dispatch_uid="backoffice.task.metadata"
        )
        from infrastructure.messaging.sync_worker import source_finished

        source_finished.connect(_wake_batch, dispatch_uid="backoffice.sync.wake_batch")


def _wake_batch(sender, kind, task_id, **kwargs):
    from .content_sync import notify_source_task

    notify_source_task(kind, task_id)


def _omit_arguments(sender, instance, **kwargs):
    # Extended metadata supplies the task name. Never persist raw call arguments.
    instance.task_args = instance.task_kwargs = None
