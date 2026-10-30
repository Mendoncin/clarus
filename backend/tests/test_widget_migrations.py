import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


@pytest.mark.django_db(transaction=True)
def test_forward_migration_backfills_unique_ids_preserves_authenticated_history():
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    old = [("assistants", "0001_initial"), ("conversations", "0001_initial")]
    try:
        executor.migrate(old)
        apps = executor.loader.project_state(old).apps
        institution = apps.get_model("institutions", "Institution").objects.create(
            name="Before Widget", slug="before-widget"
        )
        Assistant = apps.get_model("assistants", "Assistant")
        assistants = [
            Assistant.objects.create(
                institution=institution, name=f"Existing {i}", system_prompt="preserved"
            )
            for i in range(3)
        ]
        user = apps.get_model("accounts", "User").objects.create(
            email="migration@example.com",
            institution=institution,
            role="member",
            password="!",
        )
        conversation = apps.get_model("conversations", "Conversation").objects.create(
            institution=institution, assistant=assistants[0], user=user
        )
        message = apps.get_model("conversations", "Message").objects.create(
            conversation=conversation, role="user", content="Existing history"
        )
        executor = MigrationExecutor(connection)
        executor.migrate(latest)
        apps = executor.loader.project_state(latest).apps
        Assistant = apps.get_model("assistants", "Assistant")
        migrated = list(
            Assistant.objects.filter(pk__in=[a.pk for a in assistants]).order_by("pk")
        )
        assert len({a.public_id for a in migrated}) == 3
        assert all(
            a.public_id
            and not a.widget_enabled
            and a.widget_allowed_origins == []
            and a.system_prompt == "preserved"
            for a in migrated
        )
        preserved = apps.get_model("conversations", "Conversation").objects.get(
            pk=conversation.pk
        )
        assert preserved.user_id == user.pk and preserved.widget_session_id is None
        assert (
            preserved.assistant_id == assistants[0].pk
            and preserved.institution_id == institution.pk
        )
        assert (
            apps.get_model("conversations", "Message")
            .objects.get(pk=message.pk)
            .content
            == "Existing history"
        )
        new = Assistant.objects.create(name="New", institution_id=institution.pk)
        assert new.public_id and new.public_id not in {a.public_id for a in migrated}
    finally:
        MigrationExecutor(connection).migrate(latest)
