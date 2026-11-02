from uuid import uuid4

from django.db import migrations, models


def revoke_already_inactive_users(apps, schema_editor):
    users = apps.get_model("accounts", "User").objects.using(
        schema_editor.connection.alias
    )
    # Accounts deactivated before this upgrade must not revive legacy sessions.
    for pk in users.filter(is_active=False).values_list("pk", flat=True).iterator():
        users.filter(pk=pk).update(session_revocation_id=uuid4())


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="user",
            name="session_revocation_id",
            field=models.UUIDField(editable=False, null=True),
        ),
        migrations.RunPython(revoke_already_inactive_users, migrations.RunPython.noop),
    ]
