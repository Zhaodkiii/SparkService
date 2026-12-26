from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0016_account_web_session")]
    operations = [
        migrations.AddField(
            model_name="trusteddevice",
            name="push_environment",
            field=models.CharField(max_length=16, blank=True, default="",
                                   choices=[("production", "production"), ("sandbox", "sandbox")]),
        ),
        migrations.AddField(
            model_name="emailotp",
            name="scene",
            # Pre-merge challenges do not prove a specific purpose.
            field=models.CharField(max_length=64, default=""),
            preserve_default=False,
        ),
        migrations.AlterField(
            model_name="emailotp",
            name="scene",
            field=models.CharField(max_length=64, default="login"),
        ),
        migrations.AddField(
            model_name="accountdeactivation",
            name="identity_scope",
            field=models.CharField(max_length=128, default="", blank=True),
        ),
    ]
