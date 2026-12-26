"""Only move ORM state. The shared FIFO, its rows and constraints stay in place."""
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("diary_presets", "0011_template_recycle_bin")]
    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[migrations.DeleteModel(name="ResourceTask")]
        )
    ]
