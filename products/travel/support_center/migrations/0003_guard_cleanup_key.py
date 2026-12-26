"""Both generated object-key formats fit 255 characters. Never truncate legacy keys."""

from django.db import migrations, models
from django.db.models.functions import Length


def check_existing_keys(apps, schema_editor):
    rows = apps.get_model("support_center", "GarbageObject").objects.using(
        schema_editor.connection.alias
    )
    if rows.annotate(size=Length("key")).filter(size__gt=255).exists():
        raise RuntimeError(
            "存在超过 255 字符的待清理 OSS 对象键，需先核对清理记录，禁止截断"
        )


class Migration(migrations.Migration):
    dependencies = [("support_center", "0002_garbageobject_helpimage")]
    operations = [
        migrations.RunPython(check_existing_keys, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="garbageobject",
            name="key",
            field=models.CharField(max_length=255, unique=True),
        ),
    ]
