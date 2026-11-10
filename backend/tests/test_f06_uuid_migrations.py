"""A09/A10: PostgreSQL expand/backfill/contract and actual DB invariants."""

import importlib
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid1, uuid4

import pytest
from apps.conversations.models import Conversation, Message
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.db.migrations.exceptions import IrreversibleError
from django.db.migrations.executor import MigrationExecutor

pytestmark = pytest.mark.django_db(transaction=True)
OLD = [("conversations", "0014_immutable_mark_category")]
EXPAND = [("conversations", "0015_public_uuid_expand")]


def migrate(target):
    executor = MigrationExecutor(connection)
    executor.migrate(target)
    return executor.loader.project_state(target).apps


@pytest.mark.parametrize("size", [0, 3, 2105])
def test_A09_populated_empty_batched_interrupted_and_concurrent_backfill(size):
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    try:
        apps = migrate(
            OLD
        )  # Empty disposable DB can reverse; never a production rollback.
        institution = apps.get_model("institutions", "Institution").objects.create(
            name="Migration", slug="f06-migration"
        )
        assistant = apps.get_model("assistants", "Assistant").objects.create(
            institution=institution, name="A"
        )
        user = apps.get_model("accounts", "User").objects.create(
            institution=institution,
            email="f06@example.com",
            password="!",
            role="member",
        )
        C = apps.get_model("conversations", "Conversation")
        M = apps.get_model("conversations", "Message")
        rows = C.objects.bulk_create(
            [
                C(institution=institution, assistant=assistant, user=user)
                for _ in range(size)
            ]
        )
        messages = M.objects.bulk_create(
            [M(conversation=row, role="assistant", content="preserved") for row in rows]
        )
        F = apps.get_model("conversations", "Feedback")
        if messages:
            feedback = F.objects.create(
                message=messages[0],
                institution=institution,
                rating="positive",
                comment="kept",
            )
            feedback_pk = feedback.pk
        old_conversations = list(
            C.objects.order_by("pk").values(
                "id",
                "institution_id",
                "assistant_id",
                "user_id",
                "widget_session_id",
                "integration_id",
            )
        )
        old_messages = list(
            M.objects.order_by("pk").values("id", "conversation_id", "content")
        )
        apps = migrate(EXPAND)
        C = apps.get_model("conversations", "Conversation")
        assert C.objects.filter(public_id__isnull=True).count() == size
        backfill = importlib.import_module(
            "apps.conversations.migrations.0016_public_uuid_backfill"
        ).backfill
        if size > 1000:
            # Abort after a committed batch; no migration record falsely certifies completion.
            calls = 0

            def interrupt(execute, sql, params, many, context):
                nonlocal calls
                if sql.lstrip().startswith('UPDATE "conversations_conversation"'):
                    calls += 1
                    if calls == 2:
                        raise RuntimeError("synthetic interrupted rollout")
                return execute(sql, params, many, context)

            with pytest.raises(RuntimeError, match="interrupted rollout"):
                with (
                    connection.execute_wrapper(interrupt),
                    connection.schema_editor(atomic=False) as editor,
                ):
                    backfill(apps, editor)
            assert C.objects.filter(public_id__isnull=False).count() == 1000
        assigned = dict(
            C.objects.exclude(public_id=None).values_list("pk", "public_id")
        )
        # Pause the backfill immediately before its first UPDATE. A separate DB
        # connection inserts as old code (omitting the new column entirely).
        ready = Event()
        inserted = Event()

        def old_writer():
            close_old_connections()
            try:
                assert ready.wait(10)
                with connection.cursor() as cursor:
                    for _ in range(12):
                        cursor.execute(
                            """INSERT INTO conversations_conversation
                            (institution_id, assistant_id, user_id, external_user_id, created_at, updated_at)
                            VALUES (%s, %s, %s, '', now(), now()) RETURNING id, public_id""",
                            [institution.pk, assistant.pk, user.pk],
                        )
                        pk, public_id = cursor.fetchone()
                        assert public_id.version == 4
                        cursor.execute(
                            """INSERT INTO conversations_message
                            (conversation_id, role, content, sources, created_at)
                            VALUES (%s, 'user', 'old writer', '[]', now()) RETURNING public_id""",
                            [pk],
                        )
                        assert cursor.fetchone()[0].version == 4
                inserted.set()
            finally:
                close_old_connections()

        def pause(execute, sql, params, many, context):
            if (
                sql.lstrip().startswith('UPDATE "conversations_conversation"')
                and not ready.is_set()
            ):
                ready.set()
                assert inserted.wait(10)
            return execute(sql, params, many, context)

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(old_writer)
            with (
                connection.execute_wrapper(pause),
                connection.schema_editor(atomic=False) as editor,
            ):
                backfill(apps, editor)
            future.result(timeout=15)
        migrate(latest)
        for Model in (Conversation, Message):
            values = list(Model.objects.values_list("public_id", flat=True))
            assert values and len(set(values)) == len(values)
            assert all(value.version == 4 for value in values)
            assert not Model.objects.filter(public_id=None).exists()
        assert (
            dict(
                Conversation.objects.filter(pk__in=assigned).values_list(
                    "pk", "public_id"
                )
            )
            == assigned
        )
        assert (
            list(
                Conversation.objects.filter(pk__in=[r.pk for r in rows])
                .order_by("pk")
                .values(
                    "id",
                    "institution_id",
                    "assistant_id",
                    "user_id",
                    "widget_session_id",
                    "integration_id",
                )
            )
            == old_conversations
        )
        assert (
            list(
                Message.objects.filter(pk__in=[r.pk for r in messages])
                .order_by("pk")
                .values("id", "conversation_id", "content")
            )
            == old_messages
        )
        if messages:
            from apps.conversations.models import Feedback

            assert Feedback.objects.get(pk=feedback_pk).message_id == messages[0].pk
            assert Feedback.objects.get(pk=feedback_pk).comment == "kept"
        # Re-running the backfill is idempotent; assigned public contracts survive.
        before = list(
            Conversation.objects.order_by("pk").values_list("public_id", flat=True)
        )
        with connection.schema_editor(atomic=False) as editor:
            backfill(apps, editor)
        assert (
            list(
                Conversation.objects.order_by("pk").values_list("public_id", flat=True)
            )
            == before
        )
    finally:
        migrate(latest)


def test_A09_A10_database_uniqueness_null_version_immutability_and_rollback(
    setup_widget,
):
    from apps.conversations import turns

    session, _ = turns.start_visitor_session(assistant=setup_widget.assistant)
    conv = session.conversation
    message = Message.objects.create(
        conversation=conv, role="assistant", content="answer"
    )
    for row in (conv, message):
        for value in (None, uuid1(), uuid4()):
            with pytest.raises(IntegrityError), transaction.atomic():
                type(row).objects.filter(pk=row.pk).update(public_id=value)
        row.refresh_from_db()
        assert row.public_id.version == 4
        type(row).objects.filter(pk=row.pk).update(public_id=row.public_id)
    with pytest.raises(IntegrityError), transaction.atomic():
        Message.objects.create(
            conversation=conv,
            public_id=message.public_id,
            role="user",
            content="collision",
        )
    with pytest.raises(IntegrityError), transaction.atomic():
        Conversation.objects.create(
            institution=conv.institution,
            assistant=conv.assistant,
            user=setup_widget.user,
            public_id=conv.public_id,
        )
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    with pytest.raises(IrreversibleError, match="operational review"):
        migrate(EXPAND)
    assert Conversation.objects.get(pk=conv.pk).public_id == conv.public_id
    assert Message.objects.get(pk=message.pk).public_id == message.public_id
    migrate(latest)


def test_A09_incomplete_rollout_blocks_final_contract_without_rewriting_rows():
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    stage = [("conversations", "0016_public_uuid_backfill")]
    try:
        apps = migrate(stage)
        institution = apps.get_model("institutions", "Institution").objects.create(
            name="Interrupted", slug="f06-incomplete"
        )
        assistant = apps.get_model("assistants", "Assistant").objects.create(
            institution=institution, name="A"
        )
        user = apps.get_model("accounts", "User").objects.create(
            institution=institution,
            email="f06-incomplete@example.com",
            role="member",
            password="!",
        )
        C = apps.get_model("conversations", "Conversation")
        row = C.objects.create(
            institution=institution, assistant=assistant, user=user, public_id=None
        )
        with pytest.raises(RuntimeError, match="backfill incomplete"):
            migrate(latest)
        assert C.objects.get(pk=row.pk).public_id is None
        # Explicit forward recovery reruns only the idempotent backfill.
        backfill = importlib.import_module(
            "apps.conversations.migrations.0016_public_uuid_backfill"
        ).backfill
        with connection.schema_editor(atomic=False) as editor:
            backfill(apps, editor)
        migrate(latest)
        assert Conversation.objects.get(pk=row.pk).public_id.version == 4
    finally:
        migrate(latest)


def test_A08_A09_existing_chat_widget_and_integration_sessions_survive(monkeypatch):
    import hashlib
    from datetime import timedelta
    from types import SimpleNamespace

    from apps.accounts.models import User
    from apps.conversations import turns
    from django.utils import timezone
    from rest_framework.test import APIClient

    latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
    try:
        apps = migrate(OLD)
        institution = apps.get_model("institutions", "Institution").objects.create(
            name="Sessions", slug="f06-sessions"
        )
        assistant = apps.get_model("assistants", "Assistant").objects.create(
            institution=institution, name="A", widget_enabled=True
        )
        user = apps.get_model("accounts", "User").objects.create(
            institution=institution,
            email="f06-sessions@example.com",
            role="member",
            password="!",
        )
        widget_token, integration_token = "w" * 43, "i" * 43
        widget = apps.get_model("conversations", "WidgetSession").objects.create(
            institution=institution,
            assistant=assistant,
            token_hash=hashlib.sha256(widget_token.encode()).hexdigest(),
            expires_at=timezone.now() + timedelta(hours=1),
        )
        integration = apps.get_model("integrations", "Integration").objects.create(
            institution=institution,
            assistant=assistant,
            name="Synthetic migration fixture",
            is_active=True,
        )
        credential = apps.get_model(
            "integrations", "IntegrationCredential"
        ).objects.create(
            integration=integration, key_id="synthetic001", secret_hash="0" * 64
        )
        session = apps.get_model("integrations", "IntegrationSession").objects.create(
            institution=institution,
            assistant=assistant,
            integration=integration,
            credential=credential,
            external_user_id="synthetic",
            metadata={},
            token_hash=hashlib.sha256(integration_token.encode()).hexdigest(),
            expires_at=timezone.now() + timedelta(hours=1),
        )
        C, M = (
            apps.get_model("conversations", name)
            for name in ("Conversation", "Message")
        )
        conversations = [
            C.objects.create(institution=institution, assistant=assistant, user=user),
            C.objects.create(
                institution=institution, assistant=assistant, widget_session=widget
            ),
            C.objects.create(
                institution=institution,
                assistant=assistant,
                integration=integration,
                external_user_id="synthetic",
            ),
        ]
        messages = [
            M.objects.create(conversation=c, role="assistant", content="old history")
            for c in conversations
        ]
        migrate(latest)
        monkeypatch.setattr(
            turns,
            "answer_question",
            lambda **kwargs: SimpleNamespace(answer="post migration", sources=[]),
        )
        for channel, conv, old_message in zip(
            ("chat", "widget", "integration"), conversations, messages, strict=True
        ):
            current = Conversation.objects.get(pk=conv.pk)
            target = Message.objects.get(pk=old_message.pk)
            client = APIClient()
            if channel == "chat":
                client.force_authenticate(User.objects.get(pk=user.pk))
                url = f"/api/conversations/{current.public_id}/messages/"
            elif channel == "widget":
                client.credentials(HTTP_AUTHORIZATION=f"Widget {widget_token}")
                url = f"/api/widget/{assistant.public_id}/messages/"
                assert current.widget_session_id == widget.pk
            else:
                client.credentials(
                    HTTP_AUTHORIZATION=f"IntegrationSession {integration_token}"
                )
                url = f"/api/v2/integration/conversations/{current.public_id}/messages/"
                assert current.integration_id == integration.pk
                from apps.integrations.models import IntegrationSession

                assert (
                    IntegrationSession.objects.get(pk=session.pk).credential_id
                    == credential.pk
                )
            history = client.get(url)
            assert history.status_code == 200
            assert history.json()["results"][0]["id"] == str(target.public_id)
            assert history.json()["results"][0]["content"] == "old history"
            turn = client.post(
                url, {"content": "continue migrated history"}, format="json"
            )
            assert turn.status_code == 201, turn.content
            answer = turn.json()["assistant_message"]
            assert (
                client.put(
                    f"{url}{answer['id']}/feedback/",
                    {"rating": "positive"},
                    format="json",
                ).status_code
                == 201
            )
            assert client.get(url).json()["count"] == 3
    finally:
        migrate(latest)
