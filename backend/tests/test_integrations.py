"""Institutional protocol, isolation and persistence against real PostgreSQL."""

import hashlib
import re
import secrets
from datetime import timedelta
from itertools import product
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from apps.assistants.generation import GenerationError, TransientGenerationError
from apps.assistants.models import Assistant
from apps.conversations import turns
from apps.conversations.models import Conversation, Message, WidgetSession
from apps.documents.embeddings import EmbeddingError
from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER
from apps.institutions.models import Institution
from apps.integrations import credentials
from apps.integrations.authentication import IntegrationSessionAuthentication
from apps.integrations.models import (
    Integration,
    IntegrationCredential,
    IntegrationSession,
)
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient, APIRequestFactory

pytestmark = pytest.mark.django_db
EXCHANGE = "/api/v2/integration/sessions/"
CONVERSATIONS = "/api/v2/integration/conversations/"
ADMIN = "/api/integrations/"


@pytest.fixture
def env(setup_widget):
    env = setup_widget
    env.integration = Integration.objects.create(
        name="HR Portal",
        institution=env.institution,
        assistant=env.assistant,
        is_active=True,
    )
    # Institutional integration must work without public publication.
    env.assistant.widget_enabled = False
    env.assistant.save()
    env.credential, env.secret = credentials.create_credential(env.integration)
    env.admin = APIClient()
    env.admin.credentials(
        HTTP_AUTHORIZATION=f"Token {Token.objects.create(user=env.user).key}"
    )
    return env


def exchange(env, identity="employee-123", **extra):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Integration {env.secret}")
    return client.post(EXCHANGE, {"external_user_id": identity, **extra}, format="json")


def session_client(env, identity="employee-123", **extra):
    response = exchange(env, identity, **extra)
    assert response.status_code == 201, response.data
    client = APIClient()
    client.credentials(
        HTTP_AUTHORIZATION=f"IntegrationSession {response.data['token']}"
    )
    return client, response.data["token"]


def create_conversation(client):
    response = client.post(CONVERSATIONS, {}, format="json")
    assert response.status_code == 201, response.data
    return response.data["id"]


def messages(pk):
    return f"{CONVERSATIONS}{pk}/messages/"


def other_integration(env, *, foreign=False):
    institution = env.institution
    assistant = env.assistant
    if foreign:
        institution = Institution.objects.create(name="Foreign", slug="foreign")
        assistant = Assistant.objects.create(name="Foreign", institution=institution)
    return Integration.objects.create(
        name="Other", institution=institution, assistant=assistant, is_active=True
    )


def test_admin_contract_scope_configuration_and_no_secret_disclosure(env):
    foreign = other_integration(env, foreign=True)
    assert env.admin.get(ADMIN).data["count"] == 1
    for method in ("get", "patch"):
        response = getattr(env.admin, method)(
            f"{ADMIN}{foreign.pk}/", {}, format="json"
        )
        assert response.status_code == 404
    assert (
        env.admin.post(
            ADMIN, {"assistant": foreign.assistant_id, "name": "Bad"}, format="json"
        ).status_code
        == 400
    )
    assert (
        env.admin.post(
            ADMIN,
            {
                "assistant": env.assistant.pk,
                "institution": foreign.institution_id,
                "name": "Bad",
            },
            format="json",
        ).status_code
        == 400
    )
    response = env.admin.post(
        ADMIN, {"assistant": env.assistant.pk, "name": "New"}, format="json"
    )
    assert response.status_code == 201 and response.data["is_active"] is False
    pk = response.data["id"]
    for field, value in (
        ("assistant", foreign.assistant_id),
        ("institution", foreign.institution_id),
        ("public_id", str(foreign.public_id)),
    ):
        assert (
            env.admin.patch(f"{ADMIN}{pk}/", {field: value}, format="json").status_code
            == 400
        )
    response = env.admin.patch(
        f"{ADMIN}{pk}/",
        {
            "name": "Updated",
            "is_active": True,
            "allowed_origins": ["https://EXAMPLE.com:443/"],
        },
        format="json",
    )
    assert response.status_code == 200 and response.data["allowed_origins"] == [
        "https://example.com"
    ]
    assert (
        env.admin.patch(
            f"{ADMIN}{pk}/",
            {"allowed_origins": ["https://*.example.com"]},
            format="json",
        ).status_code
        == 400
    )
    assert env.admin.delete(f"{ADMIN}{pk}/").status_code == 405
    assert set(response.data) == {
        "id",
        "public_id",
        "assistant",
        "name",
        "is_active",
        "allowed_origins",
        "created_at",
        "updated_at",
    }
    env.user.role = "member"
    env.user.save()
    assert env.admin.get(ADMIN).status_code == 403
    assert env.admin.post(ADMIN, {}, format="json").status_code == 403
    assert env.admin.patch(f"{ADMIN}{pk}/", {}, format="json").status_code == 403
    assert (
        env.admin.post(f"{ADMIN}{pk}/credentials/", {}, format="json").status_code
        == 403
    )


@pytest.mark.parametrize("field", ["institution_id", "assistant_id", "public_id"])
def test_integration_model_clean_and_save_immutability(env, field):
    import uuid

    foreign = other_integration(env, foreign=True)
    setattr(
        env.integration,
        field,
        uuid.uuid4() if field == "public_id" else getattr(foreign, field),
    )
    for operation in (env.integration.clean, env.integration.save):
        with pytest.raises(ValidationError):
            operation()


def test_integration_and_session_model_scope(env):
    foreign = other_integration(env, foreign=True)
    invalid = Integration(
        name="Bad", institution=foreign.institution, assistant=env.assistant
    )
    with pytest.raises(ValidationError):
        invalid.clean()
    client, _ = session_client(env)
    create_conversation(client)
    session = IntegrationSession.objects.get()
    session.clean()
    session.credential = credentials.create_credential(foreign)[0]
    with pytest.raises(ValidationError):
        session.clean()
    conversation = Conversation.objects.get(integration=env.integration)
    conversation.clean()
    conversation.integration = foreign
    with pytest.raises(ValidationError):
        conversation.clean()
    conversation.integration = env.integration
    conversation.assistant = foreign.assistant
    with pytest.raises(ValidationError):
        conversation.clean()
    conversation.assistant = env.assistant
    conversation.institution = foreign.institution
    with pytest.raises(ValidationError):
        conversation.clean()


def test_credential_one_time_disclosure_capacity_and_rotation(env):
    url = f"{ADMIN}{env.integration.pk}/credentials/"
    response = env.admin.post(url, {}, format="json")
    assert response.status_code == 201 and response["Cache-Control"] == "no-store"
    key, secret = response.data["credential"].split(".")
    assert re.fullmatch(r"[A-Za-z0-9_-]{12}", key)
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", secret)
    assert secret != env.secret.split(".")[1]
    persisted = IntegrationCredential.objects.get(key_id=key)
    assert persisted.secret_hash == hashlib.sha256(secret.encode()).hexdigest()
    assert secret not in repr(
        IntegrationCredential.objects.values().get(pk=persisted.pk)
    )
    assert env.admin.post(url, {}, format="json").status_code == 409
    listing = env.admin.get(url)
    assert listing.data["count"] == 2
    assert all(
        set(row) == {"key_id", "created_at", "revoked_at"}
        for row in listing.data["results"]
    )
    assert secret not in str(listing.data) and "secret_hash" not in str(listing.data)
    assert (
        env.admin.post(
            f"{url}{env.credential.key_id}/revoke/", {}, format="json"
        ).status_code
        == 200
    )
    assert env.admin.post(url, {}, format="json").status_code == 201
    assert env.admin.get(f"{url}{key}/").status_code == 404


@pytest.mark.parametrize(
    "header",
    [
        None,
        "",
        "Integration",
        "Integration abc",
        "Integration a.b.c",
        "Integration  a.b",
        "Token abc",
        "Widget abc",
        "IntegrationSession abc",
        "integration abc.def",
        "Integration " + "x" * 12 + "." + "x" * 43,
    ],
)
def test_invalid_credential_header_equivalent_safe_401(env, header):
    client = APIClient()
    if header is not None:
        client.credentials(HTTP_AUTHORIZATION=header)
    response = client.post(EXCHANGE, {"external_user_id": "employee"}, format="json")
    assert response.status_code == 401
    assert response.data == {
        "detail": "Invalid integration credential.",
        "code": "integration_credential_invalid",
    }
    assert response["WWW-Authenticate"] == "Integration"
    assert not IntegrationSession.objects.exists()


def test_incorrect_modified_and_revoked_credentials_equivalent(env):
    for value in (
        env.secret.split(".")[0] + "." + secrets.token_urlsafe(32),
        env.secret[:-1] + ("a" if env.secret[-1] != "a" else "b"),
    ):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Integration {value}")
        response = client.post(
            EXCHANGE, {"external_user_id": "employee"}, format="json"
        )
        assert (
            response.status_code == 401
            and response.data["code"] == "integration_credential_invalid"
        )
    credentials.revoke_credential(env.credential)
    response = exchange(env)
    assert (
        response.status_code == 401
        and response.data["code"] == "integration_credential_invalid"
    )


def test_exchange_hash_ttl_distinct_sessions_and_no_store(env, monkeypatch, settings):
    now = timezone.now()
    monkeypatch.setattr(credentials.timezone, "now", lambda: now)
    settings.CLARUS_INTEGRATION_SESSION_TTL = timedelta(seconds=3600)
    responses = [
        exchange(
            env,
            "Employee.A-1",
            metadata={"unit": "Regional", "department": "Atendimento"},
        )
        for _ in range(2)
    ]
    assert all(
        response.status_code == 201 and response["Cache-Control"] == "no-store"
        for response in responses
    )
    assert responses[0].data["token"] != responses[1].data["token"]
    for response in responses:
        assert set(response.data) == {"token", "expires_at"}
        session = IntegrationSession.objects.get(
            token_hash=credentials.digest(response.data["token"])
        )
        assert session.expires_at == now + timedelta(seconds=3600)
        assert (
            session.integration_id,
            session.institution_id,
            session.assistant_id,
            session.credential_id,
        ) == (
            env.integration.pk,
            env.institution.pk,
            env.assistant.pk,
            env.credential.pk,
        )
        assert session.external_user_id == "Employee.A-1"
        assert session.metadata == {"unit": "Regional", "department": "Atendimento"}
        assert response.data["token"] not in repr(
            IntegrationSession.objects.values().get(pk=session.pk)
        )
    settings.CLARUS_INTEGRATION_SESSION_TTL = timedelta(seconds=15)
    exchange(env)
    assert IntegrationSession.objects.latest("id").expires_at == now + timedelta(
        seconds=15
    )


@pytest.mark.parametrize(
    "field",
    [
        "assistant_id",
        "institution_id",
        "role",
        "user",
        "conversation_id",
        "integration_id",
        "external_user",
        "token",
    ],
)
def test_authority_field_injection_rejected(env, field):
    response = exchange(env, **{field: "admin"})
    assert response.status_code == 400 and not IntegrationSession.objects.exists()


@pytest.mark.parametrize(
    "value",
    ["", " a", "a ", "a b", "x\n", "x\x00", "ç", "x" * 129, 12, True, {}, [], None],
)
def test_invalid_external_identity(env, value):
    assert exchange(env, value).status_code == 400
    assert not IntegrationSession.objects.exists()


@pytest.mark.parametrize("value", ["A", "a.B_1-2:3@4", "a" * 128])
def test_valid_literal_identity(env, value):
    assert exchange(env, value).status_code == 201
    assert IntegrationSession.objects.get().external_user_id == value


@pytest.mark.parametrize(
    "metadata",
    [
        {"role": "admin"},
        {"permissions": "all"},
        {"admin": "yes"},
        {"extra": "x"},
        {"unit": {}},
        {"unit": []},
        {"unit": 1},
        {"unit": True},
        {"unit": None},
        {"unit": ""},
        {"unit": " "},
        {"department": "x" * 65},
        {"unit": "x\n"},
        {"unit": "x\x7f"},
        {"unit": "x\x85"},
        [],
        "text",
        None,
    ],
)
def test_metadata_rejects_unknown_nested_nonstring_blank_control_and_oversize(
    env, metadata
):
    assert exchange(env, metadata=metadata).status_code == 400
    assert not IntegrationSession.objects.exists()


@pytest.mark.parametrize("part", ["integration", "assistant", "institution"])
def test_availability_checked_on_exchange_and_every_session_request(env, part):
    client, _ = session_client(env)
    pk = create_conversation(client)
    obj = getattr(env, part)
    obj.is_active = False
    obj.save()
    for response in (
        exchange(env),
        client.get(CONVERSATIONS),
        client.get(messages(pk)),
        client.post(messages(pk), {"content": "Q"}, format="json"),
    ):
        assert response.status_code == 404
        assert response.data == {
            "detail": "Integration unavailable.",
            "code": "integration_unavailable",
        }
    assert not Message.objects.exists()
    env.rag.assert_not_called()


def test_history_persists_across_sessions_without_metadata_authority(env):
    client, _ = session_client(env, metadata={"unit": "First"})
    pk = create_conversation(client)
    response = client.post(
        messages(pk), {"content": "  Literal question?  "}, format="json"
    )
    assert response.status_code == 201
    assert response.data["user_message"]["content"] == "  Literal question?  "
    assert response.data["assistant_message"]["sources"] == [
        {"document_name": "<b>Manual</b>"}
    ]
    assert "document_id" not in str(response.data) and "chunk_ids" not in str(
        response.data
    )
    env.rag.assert_called_once_with(
        assistant=env.assistant, question="  Literal question?  "
    )
    other, _ = session_client(env, metadata={"department": "Changed"})
    assert [row["id"] for row in other.get(CONVERSATIONS).data["results"]] == [pk]
    history = other.get(messages(pk))
    assert history.status_code == 200
    assert [row["role"] for row in history.data["results"]] == ["user", "assistant"]
    assert IntegrationSession.objects.first().metadata == {"unit": "First"}
    conversation = Conversation.objects.get(public_id=pk)
    assert (
        conversation.user_id,
        conversation.widget_session_id,
        conversation.integration_id,
        conversation.external_user_id,
    ) == (None, None, env.integration.pk, "employee-123")


@pytest.mark.parametrize("boundary", ["user", "case", "integration", "institution"])
def test_identity_scoped_before_lookup_for_reads_and_writes(env, boundary):
    client, _ = session_client(env)
    pk = create_conversation(client)
    if boundary in ("user", "case"):
        other, _ = session_client(
            env, "other-user" if boundary == "user" else "Employee-123"
        )
    else:
        env.integration = other_integration(env, foreign=boundary == "institution")
        env.credential, env.secret = credentials.create_credential(env.integration)
        other, _ = session_client(env)
    assert other.get(CONVERSATIONS).data["count"] == 0
    assert other.get(messages(pk)).status_code == 404
    assert other.post(messages(pk), {"content": "Q"}, format="json").status_code == 404
    assert not Message.objects.exists()
    env.rag.assert_not_called()


def test_cross_channel_credentials_and_conversations(env):
    client, token = session_client(env)
    pk = create_conversation(client)
    internal = Conversation.objects.create(
        institution=env.institution, assistant=env.assistant, user=env.user
    )
    env.assistant.widget_enabled = True
    env.assistant.save()
    widget_session, widget_token = turns.start_visitor_session(assistant=env.assistant)
    widget_url = f"/api/widget/{env.assistant.public_id}/messages/"
    for conversation in (internal, widget_session.conversation):
        assert client.get(messages(conversation.public_id)).status_code == 404
        assert (
            client.post(
                messages(conversation.public_id), {"content": "Q"}, format="json"
            ).status_code
            == 404
        )
    assert env.admin.get("/api/conversations/").data["count"] == 1
    assert env.admin.get(f"/api/conversations/{pk}/").status_code == 404
    for header in (
        f"Widget {widget_token}",
        f"Token {Token.objects.get(user=env.user).key}",
        f"Integration {env.secret}",
    ):
        wrong = APIClient()
        wrong.credentials(HTTP_AUTHORIZATION=header)
        assert wrong.get(CONVERSATIONS).status_code == 401
    assert client.get("/api/conversations/").status_code == 401
    assert client.get(widget_url).status_code == 401
    assert client.get(ADMIN).status_code == 401
    assert (
        client.post(EXCHANGE, {"external_user_id": "x"}, format="json").status_code
        == 401
    )
    cookie = APIClient()
    cookie.force_login(env.user)
    assert cookie.get(CONVERSATIONS).status_code == 401
    assert (
        cookie.post(EXCHANGE, {"external_user_id": "x"}, format="json").status_code
        == 401
    )
    request = APIRequestFactory().get(
        CONVERSATIONS, HTTP_AUTHORIZATION=f"IntegrationSession {token}"
    )
    user, auth = IntegrationSessionAuthentication().authenticate(request)
    assert user.is_anonymous and isinstance(auth, IntegrationSession)


def test_rotation_normal_then_emergency_revocation_and_unrelated_session(env):
    first, _ = session_client(env)
    pk = create_conversation(first)
    old = env.credential
    second_credential, second_secret = credentials.create_credential(env.integration)
    response = env.admin.post(
        f"{ADMIN}{env.integration.pk}/credentials/{old.key_id}/revoke/",
        {},
        format="json",
    )
    assert response.status_code == 200
    assert exchange(env).status_code == 401
    assert first.get(messages(pk)).status_code == 200
    env.credential, env.secret = second_credential, second_secret
    second, _ = session_client(env)
    assert second.get(messages(pk)).status_code == 200
    old.refresh_from_db()
    timestamp = old.revoked_at
    assert (
        env.admin.post(
            f"{ADMIN}{env.integration.pk}/credentials/{old.key_id}/revoke/",
            {"revoke_sessions": True},
            format="json",
        ).status_code
        == 200
    )
    old.refresh_from_db()
    assert old.revoked_at == timestamp
    assert first.get(CONVERSATIONS).status_code == 401
    assert second.get(messages(pk)).status_code == 200
    assert exchange(env).status_code == 201
    env.integration.is_active = False
    env.integration.save()
    assert second.get(CONVERSATIONS).status_code == 404
    assert Conversation.objects.filter(public_id=pk).exists()


@pytest.mark.parametrize(
    "payload",
    [
        {"revoke_sessions": "true"},
        {"revoke_sessions": 1},
        {"revoke_sessions": None},
        {"reactivate": True},
    ],
)
def test_revoke_exact_boolean_contract(env, payload):
    assert (
        env.admin.post(
            f"{ADMIN}{env.integration.pk}/credentials/{env.credential.key_id}/revoke/",
            payload,
            format="json",
        ).status_code
        == 400
    )
    env.credential.refresh_from_db()
    assert env.credential.revoked_at is None


@pytest.mark.parametrize(
    "mode",
    [
        "expired",
        "revoked",
        "unknown",
        "malformed",
        "wrong_institution",
        "wrong_assistant",
        "wrong_credential",
        "wrong_integration",
    ],
)
def test_invalid_session_state_rechecked_from_db(env, mode):
    client, _ = session_client(env)
    session = IntegrationSession.objects.get()
    if mode == "expired":
        IntegrationSession.objects.filter(pk=session.pk).update(
            expires_at=timezone.now()
        )
    elif mode == "revoked":
        IntegrationSession.objects.filter(pk=session.pk).update(
            revoked_at=timezone.now()
        )
    elif mode == "unknown":
        client.credentials(
            HTTP_AUTHORIZATION=f"IntegrationSession {secrets.token_urlsafe(32)}"
        )
    elif mode == "malformed":
        client.credentials(HTTP_AUTHORIZATION="IntegrationSession x.y")
    else:
        other = other_integration(env, foreign=True)
        values = {
            "wrong_institution": {"institution_id": other.institution_id},
            "wrong_assistant": {"assistant_id": other.assistant_id},
            "wrong_credential": {
                "credential_id": credentials.create_credential(other)[0].pk
            },
            "wrong_integration": {"integration_id": other.pk},
        }
        IntegrationSession.objects.filter(pk=session.pk).update(**values[mode])
    response = client.get(CONVERSATIONS)
    assert (
        response.status_code == 401
        and response.data["code"] == "integration_session_invalid"
    )


def test_ttl_exact_boundary_and_absolute_not_sliding(env, monkeypatch):
    now = timezone.now()
    monkeypatch.setattr(credentials.timezone, "now", lambda: now)
    client, _ = session_client(env)
    session = IntegrationSession.objects.get()
    monkeypatch.setattr(
        credentials.timezone,
        "now",
        lambda: session.expires_at - timedelta(microseconds=1),
    )
    assert client.get(CONVERSATIONS).status_code == 200
    session.refresh_from_db()
    assert session.expires_at == now + timedelta(hours=1)
    monkeypatch.setattr(credentials.timezone, "now", lambda: session.expires_at)
    assert client.get(CONVERSATIONS).status_code == 401


@pytest.mark.parametrize(
    "payload",
    [
        {"integration": 1},
        {"external_user_id": "other"},
        {"assistant_id": 1},
        {"institution_id": 1},
        [],
        None,
    ],
)
def test_create_conversation_accepts_only_empty_object(env, payload):
    client, _ = session_client(env)
    response = client.post(CONVERSATIONS, payload, format="json")
    assert response.status_code == 400 and not Conversation.objects.exists()


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"content": ""},
        {"content": " "},
        {"content": "x" * 4001},
        {"content": 1},
        {"content": []},
        {"content": "Q", "role": "admin"},
    ],
)
def test_question_validation_before_side_effects(env, payload):
    client, _ = session_client(env)
    pk = create_conversation(client)
    assert client.post(messages(pk), payload, format="json").status_code == 400
    assert not Message.objects.exists()
    env.rag.assert_not_called()


def test_pagination_order_activity_and_restricted_methods(env, settings):
    client, _ = session_client(env)
    first, second = create_conversation(client), create_conversation(client)
    assert [row["id"] for row in client.get(CONVERSATIONS).data["results"]] == [
        second,
        first,
    ]
    previous = Conversation.objects.get(public_id=first).updated_at
    assert (
        client.post(messages(first), {"content": "Q"}, format="json").status_code == 201
    )
    assert Conversation.objects.get(public_id=first).updated_at > previous
    assert [row["id"] for row in client.get(CONVERSATIONS).data["results"]] == [
        first,
        second,
    ]
    response = client.get(messages(first), {"page_size": 1})
    assert response.data["count"] == 2
    assert len(response.data["results"]) == 1 and response.data["next"]
    next_page = client.get(response.data["next"])
    assert next_page.data["results"][0]["role"] == "assistant"
    assert client.patch(f"{CONVERSATIONS}{first}/", {}, format="json").status_code in (
        404,
        405,
    )
    assert client.delete(messages(first)).status_code == 405


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "outcome",
    ["answered", "insufficient_context", "generation", "transient", "retrieval"],
)
def test_shared_turn_transactions_persistence_errors_and_logs(
    env, monkeypatch, caplog, outcome
):
    client, token = session_client(
        env,
        "private-identity",
        metadata={"unit": "PRIVATE UNIT", "department": "PRIVATE DEPARTMENT"},
    )
    pk = create_conversation(client)
    real_run = turns._run_turn
    run = Mock(wraps=real_run)
    monkeypatch.setattr(turns, "_run_turn", run)

    def rag(**kwargs):
        assert not connection.in_atomic_block
        assert set(kwargs) == {"assistant", "question"}
        assert list(
            Message.objects.filter(conversation__public_id=pk).values_list(
                "role", "content"
            )
        ) == [("user", "Q")]
        if outcome == "generation":
            raise GenerationError("provider SECRET")
        if outcome == "transient":
            raise TransientGenerationError("provider SECRET")
        if outcome == "retrieval":
            raise EmbeddingError("provider SECRET")
        if outcome == "insufficient_context":
            return SimpleNamespace(answer=INSUFFICIENT_CONTEXT_ANSWER, sources=[])
        return env.rag.return_value

    monkeypatch.setattr(turns, "answer_question", rag)
    response = client.post(messages(pk), {"content": "Q"}, format="json")
    run.assert_called_once()
    if outcome in ("answered", "insufficient_context"):
        assert response.status_code == 201 and response.data["status"] == outcome
        assert list(
            Message.objects.filter(conversation__public_id=pk).values_list(
                "role", flat=True
            )
        ) == ["user", "assistant"]
        snapshot = Message.objects.get(
            conversation__public_id=pk, role="assistant"
        ).sources
        assert snapshot == (
            []
            if outcome == "insufficient_context"
            else [
                {"document_id": 9, "document_name": "<b>Manual</b>", "chunk_ids": [10]}
            ]
        )
    else:
        assert response.status_code == (502 if outcome == "generation" else 503)
        assert Message.objects.filter(conversation__public_id=pk).count() == 1
        assert (
            response.data["code"]
            == {
                "generation": "generation_failed",
                "transient": "generation_unavailable",
                "retrieval": "retrieval_unavailable",
            }[outcome]
        )
        assert "provider SECRET" not in str(response.data)
    for private in (
        env.secret,
        env.secret.split(".")[1],
        token,
        "private-identity",
        "PRIVATE UNIT",
        "PRIVATE DEPARTMENT",
        "provider SECRET",
    ):
        assert private not in caplog.text


@pytest.mark.parametrize(
    "user,widget,integration,external", list(product([False, True], repeat=4))
)
def test_three_owner_database_check_bypassing_clean(
    env, user, widget, integration, external
):
    session = WidgetSession.objects.create(
        institution=env.institution,
        assistant=env.assistant,
        token_hash=credentials.digest(secrets.token_urlsafe(32)),
        expires_at=timezone.now() + timedelta(hours=1),
    )
    values = dict(
        institution=env.institution,
        assistant=env.assistant,
        user=env.user if user else None,
        widget_session=session if widget else None,
        integration=env.integration if integration else None,
        external_user_id="employee" if external else "",
    )
    valid = (user, widget, integration, external) in (
        (True, False, False, False),
        (False, True, False, False),
        (False, False, True, True),
    )
    if valid:
        conversation = Conversation.objects.create(**values)
        conversation.clean()
    else:
        with pytest.raises(IntegrityError), transaction.atomic():
            Conversation.objects.create(**values)
        with pytest.raises(ValidationError):
            Conversation(**values).clean()


@pytest.mark.parametrize(
    "payload",
    [
        {},
        [],
        ["employee"],
        None,
        {"external_user_id": "employee", "metadata": {}, "assistant": 1},
    ],
)
def test_exchange_exact_top_level_object(env, payload):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Integration {env.secret}")
    if payload is None:
        response = client.generic(
            "POST", EXCHANGE, "null", content_type="application/json"
        )
    else:
        response = client.post(EXCHANGE, payload, format="json")
    assert response.status_code == 400 and not IntegrationSession.objects.exists()


def test_no_metadata_and_literal_json_null_conversation_body(env):
    client, _ = session_client(env)
    assert IntegrationSession.objects.get().metadata == {}
    assert (
        client.generic(
            "POST", CONVERSATIONS, "null", content_type="application/json"
        ).status_code
        == 400
    )
    assert not Conversation.objects.exists()


@pytest.mark.parametrize(
    "header",
    [
        None,
        "IntegrationSession",
        "IntegrationSession a.b",
        "IntegrationSession " + "x" * 42,
        "IntegrationSession " + "x" * 44,
        "IntegrationSession  " + "x" * 43,
        "integrationsession " + "x" * 43,
    ],
)
def test_session_missing_or_ambiguous_format_fails_closed(env, header):
    client = APIClient()
    if header:
        client.credentials(HTTP_AUTHORIZATION=header)
    response = client.get(CONVERSATIONS)
    assert response.status_code == 401
    assert response.data == {
        "detail": "Invalid or ended integration session.",
        "code": "integration_session_invalid",
    }
    assert response["WWW-Authenticate"] == "IntegrationSession"


def test_credential_management_scoped_parent_before_key_lookup(env):
    foreign = other_integration(env, foreign=True)
    foreign_credential, _ = credentials.create_credential(foreign)
    other = other_integration(env)
    other_credential, _ = credentials.create_credential(other)
    for parent, key in (
        (foreign.pk, foreign_credential.key_id),
        (env.integration.pk, other_credential.key_id),
        (env.integration.pk, foreign_credential.key_id),
    ):
        assert (
            env.admin.post(
                f"{ADMIN}{parent}/credentials/{key}/revoke/",
                {"revoke_sessions": True},
                format="json",
            ).status_code
            == 404
        )
    assert env.admin.get(f"{ADMIN}{foreign.pk}/credentials/").status_code == 404
    assert (
        env.admin.post(
            f"{ADMIN}{foreign.pk}/credentials/", {}, format="json"
        ).status_code
        == 404
    )
    assert not IntegrationCredential.objects.exclude(revoked_at=None).exists()


def test_emergency_revocation_is_atomic_on_session_update_failure(env, monkeypatch):
    session_client(env)
    from django.db.models.query import QuerySet

    original_update = QuerySet.update

    def fail_session_update(queryset, **kwargs):
        if queryset.model is IntegrationSession:
            raise RuntimeError("simulated database failure")
        return original_update(queryset, **kwargs)

    monkeypatch.setattr(QuerySet, "update", fail_session_update)
    with pytest.raises(RuntimeError, match="simulated database failure"):
        credentials.revoke_credential(env.credential, revoke_sessions=True)
    env.credential.refresh_from_db()
    assert env.credential.revoked_at is None
    assert IntegrationSession.objects.get().revoked_at is None


def test_sensitive_values_absent_from_authentication_and_validation_logs(env, caplog):
    identity = "pseudonym-sensitive-unique"
    client, token = session_client(
        env, identity, metadata={"unit": "sensitive unit unique"}
    )
    client.post(CONVERSATIONS, {"external_user_id": identity}, format="json")
    wrong = APIClient()
    wrong.credentials(HTTP_AUTHORIZATION=f"Integration {env.secret[:-1]}!")
    assert (
        wrong.post(
            EXCHANGE,
            {
                "external_user_id": identity,
                "metadata": {"role": "sensitive metadata unique"},
            },
            format="json",
        ).status_code
        == 401
    )
    assert (
        exchange(
            env, identity, metadata={"role": "sensitive metadata unique"}
        ).status_code
        == 400
    )
    for value in (
        env.secret,
        env.secret.split(".")[1],
        token,
        identity,
        "sensitive unit unique",
        "sensitive metadata unique",
    ):
        assert value not in caplog.text


def test_model_protection_and_index(env):
    from django.db.models.deletion import ProtectedError

    client, _ = session_client(env)
    create_conversation(client)
    for obj in (env.integration, env.assistant, env.institution, env.credential):
        with pytest.raises(ProtectedError):
            obj.delete()
    with connection.cursor() as cursor:
        constraints = connection.introspection.get_constraints(
            cursor, Conversation._meta.db_table
        )
        assert constraints["conv_integration_user_recent"]["columns"] == [
            "integration_id",
            "external_user_id",
            "updated_at",
            "id",
        ]
        assert constraints["conv_integration_user_recent"]["orders"] == [
            "ASC",
            "ASC",
            "DESC",
            "DESC",
        ]


def test_assistant_disabled_between_authorization_checks_is_unavailable(
    env, monkeypatch
):
    client, _ = session_client(env)
    pk = create_conversation(client)
    original_load = credentials.load_session

    def deactivate_after_check(**kwargs):
        session = original_load(**kwargs)
        Assistant.objects.filter(pk=env.assistant.pk).update(is_active=False)
        return session

    # Authentication already imports its verifier; simulate the concurrent change
    # at the service's additional check, before the fresh Conversation lookup.
    monkeypatch.setattr(credentials, "load_session", deactivate_after_check)
    response = client.post(messages(pk), {"content": "Q"}, format="json")
    assert (
        response.status_code == 404
        and response.data["code"] == "integration_unavailable"
    )
    assert not Message.objects.exists()
    env.rag.assert_not_called()


def test_reserved_origins_neither_authorize_nor_restrict_api_calls(env):
    env.integration.allowed_origins = ["https://reserved.example"]
    env.integration.save()
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Integration {env.secret}")
    response = client.post(
        EXCHANGE,
        {"external_user_id": "employee"},
        format="json",
        HTTP_ORIGIN="https://different.example",
        HTTP_REFERER="https://different.example/portal",
    )
    assert response.status_code == 201
    assert "Access-Control-Allow-Origin" not in response
    anonymous = APIClient()
    response = anonymous.post(
        EXCHANGE,
        {"external_user_id": "employee"},
        format="json",
        HTTP_ORIGIN="https://reserved.example",
    )
    assert response.status_code == 401 and "Access-Control-Allow-Origin" not in response
