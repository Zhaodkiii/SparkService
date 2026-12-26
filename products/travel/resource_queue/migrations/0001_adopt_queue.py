"""Reuse the existing queue table and retain permission/content-type IDs."""

import django.db.models.deletion
import django.utils.timezone
import uuid
from django.db import migrations, models


def move_type(apps, schema_editor, source, target):
    types = apps.get_model("contenttypes", "ContentType").objects.using(
        schema_editor.connection.alias
    )
    types.filter(app_label=source, model="resourcetask").update(app_label=target)


def forwards(apps, schema_editor):
    move_type(apps, schema_editor, "diary_presets", "resource_queue")


def backwards(apps, schema_editor):
    move_type(apps, schema_editor, "resource_queue", "diary_presets")


class Migration(migrations.Migration):
    dependencies = [
        ("diary_presets", "0012_transfer_queue_state"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]
    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.CreateModel(
                    name="ResourceTask",
                    fields=[
                        (
                            "id",
                            models.UUIDField(
                                default=uuid.uuid4,
                                editable=False,
                                primary_key=True,
                                serialize=False,
                            ),
                        ),
                        (
                            "status",
                            models.CharField(
                                db_index=True, default="queued", max_length=16
                            ),
                        ),
                        ("lease", models.UUIDField(null=True)),
                        ("lease_until", models.DateTimeField(null=True)),
                        (
                            "created_at",
                            models.DateTimeField(default=django.utils.timezone.now),
                        ),
                        (
                            "delivery_job",
                            models.OneToOneField(
                                blank=True,
                                null=True,
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="resource_task",
                                to="diary_customizations.job",
                            ),
                        ),
                        (
                            "upload",
                            models.OneToOneField(
                                blank=True,
                                null=True,
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="resource_task",
                                to="diary_presets.upload",
                            ),
                        ),
                    ],
                    options={
                        "db_table": "diary_presets_resourcetask",
                        "ordering": ["created_at", "id"],
                        "constraints": [
                            models.CheckConstraint(
                                condition=models.Q(
                                    models.Q(
                                        ("delivery_job__isnull", True),
                                        ("upload__isnull", False),
                                    ),
                                    models.Q(
                                        ("delivery_job__isnull", False),
                                        ("upload__isnull", True),
                                    ),
                                    _connector="OR",
                                ),
                                name="resource_task_one_source",
                            )
                        ],
                    },
                ),
            ]
        ),
        migrations.RunPython(forwards, backwards),
    ]
