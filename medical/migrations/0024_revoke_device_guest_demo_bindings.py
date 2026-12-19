from django.db import migrations


def revoke_demo_bindings(apps, schema_editor):
    Binding = apps.get_model("medical", "UserMemberBinding")
    Identity = apps.get_model("accounts", "SocialIdentity")
    device_users = Identity.objects.filter(provider="device").values("user_id")
    Binding.objects.filter(
        member_id=10,
        user_id__in=device_users,
        relationship="demo",
        role="viewer",
        status="active",
    ).update(status="revoked")


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0016_account_web_session"),
        ("medical", "0023_chatguidegeneratedquestionrecord_and_more"),
    ]

    operations = [migrations.RunPython(revoke_demo_bindings, migrations.RunPython.noop)]
