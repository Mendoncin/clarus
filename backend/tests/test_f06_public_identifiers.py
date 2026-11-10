"""F06 adversarial IDs retained for independent review. No provider calls."""

from uuid import UUID

import pytest
from apps.conversations.models import Conversation, Message

from .test_feedback import env as feedback_fixture

feedback_env = feedback_fixture


@pytest.fixture
def env(feedback_env):
    e = feedback_env
    c = e.channels["integration"]
    c.history = (
        f"/api/v2/integration/conversations/{c.conversation.public_id}/messages/"
    )
    c.url = f"{c.history}{c.message.public_id}/feedback/"
    return e


pytestmark = pytest.mark.django_db


def assert_public_message(data, row):
    assert UUID(data["id"]).version == 4
    assert data["id"] == str(row.public_id)
    assert set(data) == {"id", "role", "content", "created_at", "sources", "feedback"}


def test_A01_D02_conversation_gap(env):
    first = env.chat
    Conversation.objects.create(
        institution=env.foreign_institution,
        assistant=env.foreign_assistant,
        user=env.foreign_user,
    )
    second = Conversation.objects.create(
        institution=first.institution, assistant=first.assistant, user=first.user
    )
    assert second.pk - first.pk > 1  # Actual global sequence remains internal.
    data = env.client.get("/api/conversations/").json()["results"]
    assert {item["id"] for item in data} == {
        str(first.public_id),
        str(second.public_id),
    }
    assert all(UUID(item["id"]).version == 4 for item in data)
    assert all(
        set(item) == {"id", "assistant", "created_at", "updated_at"} for item in data
    )


@pytest.mark.parametrize("channel", ["widget", "integration"])
@pytest.mark.django_db(transaction=True)
def test_A02_A03_intra_turn_interleaving(env, channel):
    c = env.channels[channel]
    response_value = env.rag.return_value
    interleaved = []

    def during_generation(**kwargs):
        # The real lifecycle has already persisted USER before this callback.
        assert c.conversation.messages.order_by("pk").last().role == "user"
        from concurrent.futures import ThreadPoolExecutor

        from django.db import close_old_connections

        def foreign_writer():
            close_old_connections()
            try:
                return Message.objects.bulk_create(
                    [
                        Message(
                            conversation_id=env.foreign_conversation.pk,
                            role="user",
                            content="x",
                        )
                        for _ in range(5)
                    ]
                )
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=1) as pool:
            interleaved.extend(pool.submit(foreign_writer).result(timeout=10))
        return response_value

    env.rag.side_effect = during_generation
    response = c.client.post(c.history, {"content": "Q"}, format="json")
    assert response.status_code == 201, response.data
    assert set(response.data.keys()) == {
        "status",
        "user_message",
        "assistant_message",
    }
    user, assistant = list(c.conversation.messages.order_by("-pk")[:2])[::-1]
    assert user.pk < interleaved[0].pk < interleaved[-1].pk < assistant.pk
    assert assistant.pk - user.pk == 6
    assert_public_message(response.json()["user_message"], user)
    assert_public_message(response.json()["assistant_message"], assistant)


def test_B07_C06_report_has_no_message_locator(env):
    c = env.channels["chat"]
    assert c.client.put(c.url, {"rating": "positive"}, format="json").status_code == 201
    data = env.client.get("/api/feedback/").json()["results"][0]
    assert set(data) == {
        "id",
        "rating",
        "comment",
        "created_at",
        "updated_at",
        "assistant",
        "channel",
    }


@pytest.mark.parametrize("channel", ["chat", "widget", "integration"])
def test_A07_A08_B01_secure_history_feedback(env, channel):
    from .test_feedback import test_replacement_idempotency_history_and_no_generation

    test_replacement_idempotency_history_and_no_generation(env, channel)
    c = env.channels[channel]
    rows = c.client.get(c.history).json()["results"]
    for data, row in zip(rows, c.conversation.messages.order_by("pk"), strict=True):
        assert_public_message(data, row)


@pytest.mark.parametrize("channel", ["chat", "widget", "integration"])
def test_A04_A05_A06_B02_E01_E06_uniform_message_unavailability(env, channel):
    from uuid import uuid4

    c = env.channels[channel]
    ids = [
        str(uuid4()),
        str(c.message.pk),
        "bad",
        "123",
        str(c.message.public_id).upper(),
        "00000000-0000-1000-8000-000000000001",
        str(env.foreign_message.public_id),
        str(env.other_message.public_id),
        str(c.conversation.messages.get(role="user").public_id),
    ]
    deleted = Message.objects.create(
        conversation=c.conversation, role="assistant", content="deleted"
    )
    ids.append(str(deleted.public_id))
    deleted.delete()
    bodies = []
    for value in ids:
        response = c.client.put(
            c.url.replace(str(c.message.public_id), value),
            {"rating": "positive"},
            format="json",
        )
        assert response.status_code == 404, response.content
        bodies.append(response.json())
    assert all(body == {"detail": "Not found."} for body in bodies)


@pytest.mark.parametrize("channel", ["chat", "integration"])
def test_A04_A05_E01_E06_uniform_conversation_unavailability(env, channel):
    from uuid import uuid4

    c = env.channels[channel]
    base = (
        "/api/conversations/"
        if channel == "chat"
        else "/api/v2/integration/conversations/"
    )
    ids = [
        str(uuid4()),
        str(c.conversation.pk),
        "bad",
        "123",
        str(env.other_conversation.public_id),
        str(env.foreign_conversation.public_id),
    ]
    deleted = Conversation.objects.create(
        institution=env.institution, assistant=env.assistant, user=env.user
    )
    ids.append(str(deleted.public_id))
    deleted.delete()
    for value in ids:
        for suffix in ("", "messages/"):
            response = c.client.get(f"{base}{value}/{suffix}")
            assert response.status_code == 404
            assert response.json() == {"detail": "Not found."}


def test_G01_G05_v2_identity_integration_tenant_and_renewal(env):
    from .test_feedback import (
        test_integration_renewal_identity_integration_and_tenant_scope,
    )

    test_integration_renewal_identity_integration_and_tenant_scope(env)


def test_G06_legacy_is_still_an_open_D10_channel(env):
    response = env.integration_client.get("/api/integration/conversations/")
    assert response.status_code == 200
    assert response.json()["results"][0]["id"] == env.external.pk
    response = env.integration_client.get(
        f"/api/integration/conversations/{env.external.pk}/messages/"
    )
    assert (
        response.json()["results"][0]["id"]
        == env.external.messages.order_by("pk").first().pk
    )


def test_A07_G_secure_v2_creation_retrieval_and_schema(env):
    from drf_spectacular.generators import SchemaGenerator
    from drf_spectacular.validation import validate_schema

    base = "/api/v2/integration/conversations/"
    created = env.integration_client.post(base, {}, format="json")
    assert created.status_code == 201
    assert UUID(created.json()["id"]).version == 4
    assert set(created.json()) == {"id", "created_at", "updated_at"}
    assert (
        env.integration_client.get(f"{base}{created.json()['id']}/").json()
        == created.json()
    )
    schema = SchemaGenerator().get_schema(request=None, public=True)
    validate_schema(schema)
    assert (
        "OPEN D10 channel"
        in schema["paths"]["/api/integration/conversations/"]["get"]["description"]
    )
    assert not schema["paths"]["/api/v2/integration/conversations/"]["get"].get(
        "deprecated", False
    )
    for name in (
        "Conversation",
        "Message",
        "WidgetMessage",
        "UUIDIntegrationConversation",
        "UUIDIntegrationMessage",
    ):
        field = schema["components"]["schemas"][name]["properties"]["id"]
        assert field["type"] == "string" and field["format"] == "uuid"
    for path, methods in schema["paths"].items():
        if path.startswith(
            (
                "/api/conversations/{",
                "/api/v2/integration/conversations/{",
                "/api/widget/",
            )
        ):
            for operation in methods.values():
                for parameter in operation.get("parameters", []):
                    if parameter["in"] == "path":
                        assert parameter["schema"]["type"] == "string", (
                            path,
                            parameter,
                        )
                        assert parameter["schema"]["format"] == "uuid"


def test_H01_H05_D07_privacy_communication(env):
    from pathlib import Path

    from drf_spectacular.generators import SchemaGenerator

    panel = (Path(__file__).parents[1] / "apps/web/templates/web/panel.html").read_text(
        encoding="utf8"
    )
    for text in (
        "uma conversa completa, não uma pessoa",
        "várias conversas",
        "Feedback apresenta dados exatos",
        "não está coberto",
        "last_login",
        "conversas privadas",
    ):
        assert text in panel
    assert "ou de atividade dos usuários" not in panel
    schema = SchemaGenerator().get_schema(request=None, public=True)
    for path in ("/api/institution/analytics/", "/api/institution/analytics/cohorts/"):
        description = schema["paths"][path]["get"]["description"]
        for text in (
            "k Conversations",
            "not an individual person",
            "Feedback is exact",
            "outside differential privacy",
        ):
            assert text in description


@pytest.mark.parametrize(
    "change,status",
    [
        ("expired", 401),
        ("revoked", 401),
        ("credential", 401),
        ("integration", 404),
        ("assistant", 404),
        ("institution", 404),
    ],
)
def test_G01_G05_secure_v2_availability_and_tokens(env, change, status):
    from .test_feedback import test_integration_unavailable

    if change == "credential":
        from apps.integrations.credentials import revoke_credential

        revoke_credential(env.credential, revoke_sessions=True)
        c = env.channels["integration"]
        assert (
            c.client.put(c.url, {"rating": "positive"}, format="json").status_code
            == status
        )
    else:
        test_integration_unavailable(env, change, status)


def test_G01_G05_secure_v2_invalid_token_schemes(env):
    from .test_feedback import test_integration_wrong_authentication

    test_integration_wrong_authentication(env)
