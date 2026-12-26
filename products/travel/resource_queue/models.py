import uuid
from django.db import models
from django.utils import timezone


class ResourceTask(models.Model):
    """Single FIFO queue; Upload/Job retain their business-specific records."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    upload = models.OneToOneField(
        "diary_presets.Upload",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="resource_task",
    )
    delivery_job = models.OneToOneField(
        "diary_customizations.Job",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="resource_task",
    )
    status = models.CharField(max_length=16, default="queued", db_index=True)
    lease = models.UUIDField(null=True)
    lease_until = models.DateTimeField(null=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "diary_presets_resourcetask"
        ordering = ["created_at", "id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(upload__isnull=False, delivery_job__isnull=True)
                    | models.Q(upload__isnull=True, delivery_job__isnull=False)
                ),
                name="resource_task_one_source",
            )
        ]
