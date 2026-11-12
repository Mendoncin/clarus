"""F07 actual URLconf regression: shared credentials, sessions and history survive."""

from contextlib import contextmanager
from uuid import UUID

import pytest
from apps.conversations.models import Conversation, Feedback, Message
from apps.integrations.models import IntegrationCredential, IntegrationSession
from django.test import Client, override_settings
from django.urls import resolve
from drf_spectacular.generators import SchemaGenerator
from rest_framework.test import APIClient

from .test_feedback import env as feedback_fixture

env = feedback_fixture
pytestmark = pytest.mark.django_db
LEGACY = "/api/integration/"
V2 = "/api/v2/integration/"


@contextmanager
def retired_routes():
    """Exercise the actual F07 URLconf, with deployment-style 404 bodies."""
    with override_settings(DEBUG=False):
        yield


def test_actual_retirement_uniform_404_without_object_or_auth_lookups(
    env, django_assert_num_queries
):
    # Known, foreign, missing and malformed identifiers all address retired routes.
    paths = [f"{LEGACY}sessions/", f"{LEGACY}conversations/"]
    for conv, message in (
        (env.external.pk, env.channels["integration"].message.pk),
        (env.foreign_conversation.pk, env.foreign_message.pk),
        (999999999, 999999999),
        ("malformed", "malformed"),
    ):
        base = f"{LEGACY}conversations/{conv}/"
        paths.extend([base, f"{base}messages/", f"{base}messages/{message}/feedback/"])
    bodies = []
    with retired_routes():
        for authorization in (None, "IntegrationSession invalid"):
            client = Client()
            headers = {"HTTP_AUTHORIZATION": authorization} if authorization else {}
            for url in paths:
                for method in ("GET", "POST", "PUT", "OPTIONS", "HEAD"):
                    with django_assert_num_queries(0):
                        response = client.generic(method, url, **headers)
                    assert response.status_code == 404
                    assert "Location" not in response
                    if method == "HEAD":
                        assert response.content == b""
                    else:
                        bodies.append(response.content)
        assert len(set(bodies)) == 1
        schema = SchemaGenerator().get_schema(request=None, public=True)
        assert not any(path.startswith(LEGACY) for path in schema["paths"])
        assert f"{V2}sessions/" in schema["paths"]
        assert f"{V2}conversations/{{id}}/messages/" in schema["paths"]
    from django.urls import Resolver404

    with pytest.raises(Resolver404):
        resolve(f"{LEGACY}conversations/")


def test_actual_retirement_existing_credentials_sessions_history_and_feedback(env):
    credential_client = APIClient()
    credential_client.credentials(HTTP_AUTHORIZATION=f"Integration {env.secret}")
    exchange = credential_client.post(
        f"{V2}sessions/", {"external_user_id": "employee"}, format="json"
    )
    assert exchange.status_code == 201
    client = APIClient()
    client.credentials(
        HTTP_AUTHORIZATION=f"IntegrationSession {exchange.data['token']}"
    )
    created = client.post(f"{V2}conversations/", {}, format="json")
    assert created.status_code == 201 and UUID(created.data["id"]).version == 4
    conversation = Conversation.objects.get(public_id=created.data["id"])
    legacy_id = conversation.pk
    legacy_messages = f"{LEGACY}conversations/{legacy_id}/messages/"
    assert (
        client.post(
            f"{V2}conversations/{conversation.public_id}/messages/",
            {"content": "before"},
            format="json",
        ).status_code
        == 201
    )
    conversation = Conversation.objects.get(pk=legacy_id)  # Trusted test setup only.
    before_ids = list(conversation.messages.order_by("pk").values_list("pk", flat=True))
    credential_state = list(IntegrationCredential.objects.order_by("pk").values())
    session_state = list(IntegrationSession.objects.order_by("pk").values())
    before_rag_calls = env.rag.call_count
    with retired_routes():
        # Same session discovers its old Conversations through scoped UUID listing.
        listing = client.get(f"{V2}conversations/")
        assert listing.status_code == 200
        assert str(conversation.public_id) in {
            row["id"] for row in listing.data["results"]
        }
        assert all(UUID(row["id"]).version == 4 for row in listing.data["results"])
        messages_url = f"{V2}conversations/{conversation.public_id}/messages/"
        history = client.get(messages_url)
        assert history.status_code == 200
        assert {row["id"] for row in history.data["results"]} == {
            str(value)
            for value in conversation.messages.values_list("public_id", flat=True)
        }
        assert client.head(messages_url).status_code == 200
        assert env.rag.call_count == before_rag_calls
        assert (
            list(IntegrationCredential.objects.order_by("pk").values())
            == credential_state
        )
        assert list(IntegrationSession.objects.order_by("pk").values()) == session_state
        answer = client.post(messages_url, {"content": "after"}, format="json")
        assert answer.status_code == 201
        feedback_url = (
            f"{messages_url}{answer.data['assistant_message']['id']}/feedback/"
        )
        assert (
            client.put(feedback_url, {"rating": "positive"}, format="json").status_code
            == 201
        )
        assert (
            client.put(feedback_url, {"rating": "negative"}, format="json").status_code
            == 200
        )
        assert (
            Feedback.objects.get(
                message__public_id=answer.data["assistant_message"]["id"]
            ).rating
            == "negative"
        )
        assert client.get(f"{V2}conversations/{legacy_id}/messages/").status_code == 404
        assert client.get(legacy_messages).status_code == 404
        # The same permanent credential can renew through v2 without changing identity.
        renewed = credential_client.post(
            f"{V2}sessions/", {"external_user_id": "employee"}, format="json"
        )
        assert renewed.status_code == 201
        client.credentials(
            HTTP_AUTHORIZATION=f"IntegrationSession {renewed.data['token']}"
        )
        assert client.get(messages_url).status_code == 200
        assert client.get(messages_url).data["count"] == 4
    assert (
        Message.objects.filter(pk__in=before_ids, conversation_id=legacy_id).count()
        == 2
    )
    assert Conversation.objects.get(pk=legacy_id).public_id == conversation.public_id
    assert (
        list(IntegrationCredential.objects.order_by("pk").values()) == credential_state
    )
