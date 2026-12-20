from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0019_travelimportmap")]
    operations = [
        migrations.AddField(
            model_name="emailotp",
            name="legacy_session_binding",
            field=models.CharField(blank=True, default="", max_length=96),
        ),
    ]
