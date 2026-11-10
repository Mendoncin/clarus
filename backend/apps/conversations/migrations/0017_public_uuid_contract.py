"""Finalize without changing any PK/FK or Analytics record.

Intentionally irreversible: returning public contracts to sequences reopens D10.
F07 requires a reviewed forward recovery plan, never an automatic downgrade.
"""

import uuid

from django.contrib.postgres.functions import RandomUUID
from django.db import migrations, models
from django.db.migrations.exceptions import IrreversibleError


def reverse_guard(apps, schema_editor):
    for name in ("Conversation", "Message"):
        if (
            apps.get_model("conversations", name)
            .objects.using(schema_editor.connection.alias)
            .exists()
        ):
            raise IrreversibleError(
                "F06 public UUID downgrade requires explicit operational review; persisted identifiers must survive."
            )


def validate_backfill(apps, schema_editor):
    # Fence writers during final validation/contract, including old binaries.
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(
            "LOCK TABLE conversations_conversation, conversations_message IN SHARE ROW EXCLUSIVE MODE"
        )
    for name in ("Conversation", "Message"):
        if (
            apps.get_model("conversations", name)
            .objects.using(schema_editor.connection.alias)
            .filter(public_id=None)
            .exists()
        ):
            raise RuntimeError(
                "F06 UUID backfill incomplete; application cutover blocked"
            )


class Migration(migrations.Migration):
    dependencies = [("conversations", "0016_public_uuid_backfill")]
    operations = (
        [migrations.RunPython(validate_backfill, migrations.RunPython.noop)]
        + [
            migrations.AlterField(
                model_name=name,
                name="public_id",
                field=models.UUIDField(
                    unique=True,
                    editable=False,
                    default=uuid.uuid4,
                    db_default=RandomUUID(),
                ),
            )
            for name in ("conversation", "message")
        ]
        + [
            migrations.RunSQL(
                """
        ALTER TABLE conversations_conversation ADD CONSTRAINT conversation_public_uuid_v4
          CHECK (public_id::text ~ '^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$');
        ALTER TABLE conversations_message ADD CONSTRAINT message_public_uuid_v4
          CHECK (public_id::text ~ '^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$');
        CREATE FUNCTION conversation_message_uuid_guard() RETURNS trigger AS $$
        BEGIN
          IF TG_OP = 'UPDATE' AND NEW.public_id IS DISTINCT FROM OLD.public_id THEN
            RAISE EXCEPTION 'Public identifier is immutable' USING ERRCODE='23514';
          END IF;
          IF NEW.public_id::text !~ '^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$' THEN
            RAISE EXCEPTION 'Public identifier must be UUIDv4' USING ERRCODE='23514';
          END IF;
          RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        CREATE TRIGGER conversation_public_uuid_guard
          BEFORE INSERT OR UPDATE OF public_id ON conversations_conversation
          FOR EACH ROW EXECUTE FUNCTION conversation_message_uuid_guard();
        CREATE TRIGGER message_public_uuid_guard
          BEFORE INSERT OR UPDATE OF public_id ON conversations_message
          FOR EACH ROW EXECUTE FUNCTION conversation_message_uuid_guard();
    """,
                reverse_sql="""
        DROP TRIGGER conversation_public_uuid_guard ON conversations_conversation;
        DROP TRIGGER message_public_uuid_guard ON conversations_message;
        DROP FUNCTION conversation_message_uuid_guard();
        ALTER TABLE conversations_conversation DROP CONSTRAINT conversation_public_uuid_v4;
        ALTER TABLE conversations_message DROP CONSTRAINT message_public_uuid_v4;
    """,
            ),
            migrations.RunPython(migrations.RunPython.noop, reverse_code=reverse_guard),
        ]
    )
