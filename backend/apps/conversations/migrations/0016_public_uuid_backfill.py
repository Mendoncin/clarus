"""Resumable committed batches. Never rewrite a UUID assigned by another writer."""

from django.db import migrations, transaction


def backfill(apps, schema_editor):
    alias = schema_editor.connection.alias
    for name in ("Conversation", "Message"):
        table = schema_editor.quote_name(
            apps.get_model("conversations", name)._meta.db_table
        )
        while True:
            with (
                transaction.atomic(using=alias),
                schema_editor.connection.cursor() as cursor,
            ):
                cursor.execute(f"""
                    UPDATE {table} SET public_id = gen_random_uuid()
                    WHERE public_id IS NULL AND id IN (
                        SELECT id FROM {table} WHERE public_id IS NULL
                        ORDER BY id LIMIT 1000 FOR UPDATE
                    )
                """)
                changed = cursor.rowcount
            if not changed:
                break


class Migration(migrations.Migration):
    atomic = False
    dependencies = [("conversations", "0015_public_uuid_expand")]
    operations = [
        migrations.RunPython(backfill, reverse_code=migrations.RunPython.noop)
    ]
