from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0017_merge_account_context")]
    operations = [
        migrations.AddField(
            model_name="accessdenyentry",
            name="identity_scope",
            field=models.CharField(max_length=128, default="cn.Zhaodk.Health", db_index=True),
        ),
    ]
