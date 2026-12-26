"""Offline rehearsal only. Verify backward and forward state moves with a live lease."""

import os
import uuid
from datetime import timedelta

import django


def run():
    if not os.environ.get("SPARK_TEST_MYSQL_SOCKET", "").startswith("/tmp/tdmysql."):
        raise RuntimeError("Requires the rehearsal database")
    django.setup()
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Permission
    from django.contrib.contenttypes.models import ContentType
    from django.utils import timezone
    from diary_presets.models import Series, Template, Upload
    from resource_queue.models import ResourceTask

    if connection.settings_dict["NAME"] != "merge_rehearsal":
        raise RuntimeError("Not the disposable merge database")

    actor = get_user_model().objects.create(username="queue-migration-probe")
    series = Series.objects.create(slug="migration-probe", title="probe")
    template = Template.objects.create(series=series, title="probe")
    upload = Upload.objects.create(
        template=template, actor=actor, revision=1, object_key="probe", size=42
    )
    task = ResourceTask.objects.create(
        upload=upload,
        status="processing",
        lease=uuid.uuid4(),
        lease_until=timezone.now() + timedelta(minutes=5),
    )
    ct = ContentType.objects.get(app_label="resource_queue", model="resourcetask")
    perm = Permission.objects.get(content_type=ct, codename="view_resourcetask")
    actor.user_permissions.add(perm)
    executor = MigrationExecutor(connection)
    current = executor.loader.graph.leaf_nodes()
    for targets, label in (
        ([("diary_presets", "0011_template_recycle_bin")], "diary_presets"),
        (current, "resource_queue"),
    ):
        state = MigrationExecutor(connection).migrate(targets)
        model = state.apps.get_model(label, "ResourceTask")
        row = model.objects.get(pk=task.pk)
        assert (row.upload_id, row.lease, row.lease_until, row.status) == (
            upload.pk,
            task.lease,
            task.lease_until,
            task.status,
        )
        assert actor.user_permissions.filter(
            pk=perm.pk, content_type_id=ct.pk, content_type__app_label=label
        ).exists()
    task.delete()
    upload.delete()
    template.delete()
    series.delete()
    actor.delete()
    print("FIFO rollback and forward migration retained task, lease and permission IDs")


if __name__ == "__main__":
    run()
