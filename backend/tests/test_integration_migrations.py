"""Preserve both approved BK-015 owner modes and block destructive downgrade."""

import pytest
from django.db import connection
from django.db.migrations.exceptions import IrreversibleError
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone


@pytest.mark.django_db(transaction=True)
def test_populated_forward_migration_and_guarded_reverse():
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    before = [
        ("conversations", "0002_alter_conversation_user_widgetsession_and_more"),
        ("integrations", None),
    ]
    external_pk = None
    try:
        executor.migrate(before)
        old = executor.loader.project_state(
            [item for item in before if item[1] is not None]
        ).apps
        institution = old.get_model("institutions", "Institution").objects.create(
            name="Existing", slug="existing"
        )
        assistant = old.get_model("assistants", "Assistant").objects.create(
            institution=institution, name="Existing", widget_enabled=True
        )
        user = old.get_model("accounts", "User").objects.create(
            institution=institution,
            email="migration-integration@example.com",
            password="!",
            role="member",
        )
        widget = old.get_model("conversations", "WidgetSession").objects.create(
            institution=institution,
            assistant=assistant,
            token_hash="a" * 64,
            expires_at=timezone.now(),
        )
        Conversation = old.get_model("conversations", "Conversation")
        conversations = [
            Conversation.objects.create(
                institution=institution, assistant=assistant, **owner
            )
            for owner in ({"user": user}, {"widget_session": widget})
        ]
        sources = [
            {
                "document_id": 42,
                "document_name": "Preserved Manual",
                "chunk_ids": [7, 8],
            }
        ]
        Message = old.get_model("conversations", "Message")
        snapshots = []
        for conversation in conversations:
            for role, content, source in (
                ("user", "Literal old question", []),
                ("assistant", "Old answer", sources),
            ):
                msg = Message.objects.create(
                    conversation=conversation,
                    role=role,
                    content=content,
                    sources=source,
                )
                snapshots.append(
                    (msg.pk, conversation.pk, role, content, source, msg.created_at)
                )
        timestamps = [(c.pk, c.created_at, c.updated_at) for c in conversations]
        executor = MigrationExecutor(connection)
        executor.migrate(latest)
        apps = executor.loader.project_state(latest).apps
        Conversation = apps.get_model("conversations", "Conversation")
        rows = list(
            Conversation.objects.filter(pk__in=[c.pk for c in conversations]).order_by(
                "pk"
            )
        )
        assert rows[0].user_id == user.pk and rows[0].widget_session_id is None
        assert rows[1].user_id is None and rows[1].widget_session_id == widget.pk
        assert all(c.integration_id is None and c.external_user_id == "" for c in rows)
        assert [(c.pk, c.created_at, c.updated_at) for c in rows] == timestamps
        assert (
            list(
                apps.get_model("conversations", "Message")
                .objects.order_by("pk")
                .values_list(
                    "pk", "conversation_id", "role", "content", "sources", "created_at"
                )
            )
            == snapshots
        )
        Integration = apps.get_model("integrations", "Integration")
        integration = Integration.objects.create(
            institution_id=institution.pk, assistant_id=assistant.pk, name="New"
        )
        external = Conversation.objects.create(
            institution_id=institution.pk,
            assistant_id=assistant.pk,
            integration_id=integration.pk,
            external_user_id="employee",
        )
        external_pk = external.pk
        with pytest.raises(IrreversibleError, match="external Conversations"):
            MigrationExecutor(connection).migrate(
                [
                    (
                        "conversations",
                        "0002_alter_conversation_user_widgetsession_and_more",
                    )
                ]
            )
        assert Conversation.objects.filter(
            pk=external.pk, external_user_id="employee"
        ).exists()
        assert apps.get_model("conversations", "Message").objects.count() == 4
        # The guard must run before any schema change.
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'conversations_single_owner'"
            )
            assert "integration_id" in cursor.fetchone()[0]
    finally:
        # A guarded downgrade can already have removed later dependent tables.
        # Restore them before using the current ORM's cascading delete collector.
        MigrationExecutor(connection).migrate(latest)
        if external_pk:
            from apps.conversations.models import Conversation

            Conversation.objects.filter(pk=external_pk).delete()
