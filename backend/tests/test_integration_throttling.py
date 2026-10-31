from unittest.mock import Mock

import pytest
from apps.conversations.models import Conversation, Message
from apps.integrations import credentials
from apps.integrations.models import IntegrationSession
from apps.integrations.throttling import (
    ConversationIdentityBucket,
    ConversationSessionBucket,
    ExchangeCredentialBucket,
    ExchangeIPBucket,
    MessageAssistantBucket,
    MessageAttemptIPBucket,
    MessageAttemptSessionBucket,
    MessageIdentityBucket,
    MessageReadThrottle,
    MessageSessionBucket,
)
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from .test_integrations import (
    CONVERSATIONS,
    EXCHANGE,
    create_conversation,
    exchange,
    messages,
    other_integration,
    session_client,
)
from .test_integrations import (
    env as integration_fixture,
)

env = integration_fixture
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(SimpleRateThrottle, "timer", staticmethod(lambda: 10000))


def post(client, pk):
    return client.post(messages(pk), {"content": "Q"}, format="json")


def identities(session):
    return {
        "integration_messages_session": session.pk,
        "integration_messages_identity": f"{session.integration_id}:{credentials.digest(session.external_user_id)}",
        "integration_messages_assistant": session.assistant_id,
    }


def snapshots(session):
    return {
        scope: cache.get(f"throttle_{scope}_{ident}", [])
        for scope, ident in identities(session).items()
    }


def test_default_configurable_rates():
    for cls, rate in (
        (ExchangeCredentialBucket, "60/hour"),
        (ExchangeIPBucket, "120/hour"),
        (MessageSessionBucket, "10/min"),
        (MessageIdentityBucket, "20/min"),
        (MessageAssistantBucket, "300/hour"),
        (MessageReadThrottle, "120/min"),
        (ConversationSessionBucket, "10/hour"),
        (ConversationIdentityBucket, "30/day"),
        (MessageAttemptSessionBucket, "60/min"),
        (MessageAttemptIPBucket, "180/min"),
    ):
        assert cls().get_rate() == rate


def test_exchange_credential_budget_and_no_debit_on_rejection(env):
    for _ in range(60):
        assert exchange(env).status_code == 201
    before = cache.get("throttle_integration_exchange_ip_127.0.0.1")
    response = exchange(env)
    assert response.status_code == 429 and response["Retry-After"] == "3600"
    assert IntegrationSession.objects.count() == 60
    assert cache.get("throttle_integration_exchange_ip_127.0.0.1") == before
    env.credential, env.secret = credentials.create_credential(env.integration)
    assert exchange(env).status_code == 201
    assert not Conversation.objects.exists() and not Message.objects.exists()
    env.rag.assert_not_called()


def test_exchange_ip_budget_trusted_proxy_policy_and_independent_credentials(env):
    clients = []
    for index in range(3):
        integration = env.integration if index == 0 else other_integration(env)
        credential, secret = (
            (env.credential, env.secret)
            if index == 0
            else credentials.create_credential(integration)
        )
        client = APIClient(REMOTE_ADDR="198.51.100.1")
        client.credentials(HTTP_AUTHORIZATION=f"Integration {secret}")
        clients.append((client, credential))
    for index in range(120):
        response = clients[index % 2][0].post(
            EXCHANGE,
            {"external_user_id": "employee"},
            format="json",
            HTTP_X_FORWARDED_FOR=f"203.0.113.{index}",
        )
        assert response.status_code == 201
    client, credential = clients[2]
    response = client.post(
        EXCHANGE,
        {"external_user_id": "employee"},
        format="json",
        HTTP_X_FORWARDED_FOR="203.0.113.200",
    )
    assert response.status_code == 429 and response["Retry-After"] == "3600"
    assert (
        cache.get(f"throttle_integration_exchange_credential_{credential.pk}") is None
    )
    client.defaults["REMOTE_ADDR"] = "198.51.100.2"
    assert (
        client.post(
            EXCHANGE, {"external_user_id": "employee"}, format="json"
        ).status_code
        == 201
    )
    assert IntegrationSession.objects.count() == 121


def test_session_post_limit_does_not_exhaust_identity_or_assistant(env):
    client, _ = session_client(env)
    pk = create_conversation(client)
    session = IntegrationSession.objects.get()
    for _ in range(10):
        assert post(client, pk).status_code == 201
    for _ in range(25):
        response = post(client, pk)
        assert response.status_code == 429 and response["Retry-After"] == "60"
    assert all(len(hits) == 10 for hits in snapshots(session).values())
    assert env.rag.call_count == 10 and Message.objects.count() == 20
    another, _ = session_client(env)
    assert post(another, pk).status_code == 201
    assert len(snapshots(session)["integration_messages_identity"]) == 11


def test_identity_limit_across_sessions_and_integration_scope(env):
    for _ in range(2):
        client, _ = session_client(env)
        pk = create_conversation(client)
        for _ in range(10):
            assert post(client, pk).status_code == 201
    third, _ = session_client(env)
    third_session = IntegrationSession.objects.latest("id")
    response = post(third, pk)
    assert response.status_code == 429
    assert len(snapshots(third_session)["integration_messages_assistant"]) == 20
    assert snapshots(third_session)["integration_messages_session"] == []
    other, _ = session_client(env, "different")
    assert post(other, create_conversation(other)).status_code == 201
    env.integration = other_integration(env)
    env.credential, env.secret = credentials.create_credential(env.integration)
    another_integration, _ = session_client(env)
    assert (
        post(another_integration, create_conversation(another_integration)).status_code
        == 201
    )


def test_shared_assistant_limit_and_independent_assistants(env):
    # Distinct identities and credentials cannot bypass the shared Assistant budget.
    for index in range(30):
        client, _ = session_client(env, f"employee-{index}")
        # Keep the shared Assistant test independent of the new IP attempt guard.
        client.defaults["REMOTE_ADDR"] = f"198.51.100.{index + 1}"
        pk = create_conversation(client)
        for _ in range(10):
            assert post(client, pk).status_code == 201
    client, _ = session_client(env, "employee-new")
    session = IntegrationSession.objects.latest("id")
    pk = create_conversation(client)
    response = post(client, pk)
    assert response.status_code == 429 and response["Retry-After"] == "3600"
    assert snapshots(session)["integration_messages_session"] == []
    assert snapshots(session)["integration_messages_identity"] == []
    assert Message.objects.count() == 600 and env.rag.call_count == 300
    env.integration = other_integration(env, foreign=True)
    env.credential, env.secret = credentials.create_credential(env.integration)
    other, _ = session_client(env)
    assert post(other, create_conversation(other)).status_code == 201


@pytest.mark.parametrize(
    "blocked",
    [
        "integration_messages_session",
        "integration_messages_identity",
        "integration_messages_assistant",
    ],
)
def test_admitted_rejection_only_writes_attempt_counters_without_turn_side_effects(
    env, monkeypatch, blocked
):
    client, _ = session_client(env)
    pk = create_conversation(client)
    session = IntegrationSession.objects.get()
    for scope, ident in identities(session).items():
        limits = {
            "integration_messages_session": 10,
            "integration_messages_identity": 20,
            "integration_messages_assistant": 300,
        }
        cache.set(
            f"throttle_{scope}_{ident}",
            [9999] * (limits[scope] if scope == blocked else 1),
            3600,
        )
    before = snapshots(session)
    writes = Mock(wraps=cache.set)
    monkeypatch.setattr(cache, "set", writes)
    for _ in range(3):
        result = post(client, pk)
        assert result.status_code == 429
        assert result["Retry-After"] == (
            "3599" if blocked.endswith("assistant") else "59"
        )
    assert writes.call_count == 6  # Two attempt buckets for each of three requests.
    assert all(
        "integration_message_attempts_" in call.args[0]
        for call in writes.call_args_list
    )
    assert snapshots(session) == before and not Message.objects.exists()
    assert Conversation.objects.count() == 1
    env.rag.assert_not_called()


def test_admitted_hit_counts_and_expiration_boundary(env, monkeypatch):
    client, _ = session_client(env)
    pk = create_conversation(client)
    session = IntegrationSession.objects.get()
    monkeypatch.setattr(MessageSessionBucket, "rate", "1/min", raising=False)
    assert post(client, pk).status_code == 201
    assert all(hits == [10000] for hits in snapshots(session).values())
    monkeypatch.setattr(SimpleRateThrottle, "timer", staticmethod(lambda: 10059))
    assert post(client, pk).status_code == 429
    monkeypatch.setattr(SimpleRateThrottle, "timer", staticmethod(lambda: 10060))
    assert post(client, pk).status_code == 201
    assert snapshots(session) == {
        "integration_messages_session": [10060],
        "integration_messages_identity": [10060],
        "integration_messages_assistant": [10060, 10000],
    }


def test_history_get_limit_session_isolation_and_no_post_accounting(env):
    client, _ = session_client(env)
    pk = create_conversation(client)
    session = IntegrationSession.objects.get()
    for _ in range(120):
        assert client.get(messages(pk)).status_code == 200
    response = client.get(messages(pk))
    assert response.status_code == 429 and response["Retry-After"] == "60"
    assert all(not hits for hits in snapshots(session).values())
    assert not Message.objects.exists()
    env.rag.assert_not_called()
    other, _ = session_client(env)
    assert other.get(messages(pk)).status_code == 200
    assert post(client, pk).status_code == 201


def test_authentication_precedes_throttle_and_reads_use_no_generic_anon_budget(env):
    client, _ = session_client(env)
    pk = create_conversation(client)
    session = IntegrationSession.objects.get()
    cache.set(f"throttle_integration_messages_read_{session.pk}", [10000] * 120, 60)
    IntegrationSession.objects.filter(pk=session.pk).update(revoked_at=timezone.now())
    assert client.get(messages(pk)).status_code == 401
    cache.set("throttle_user_127.0.0.1", [10000] * 1000, 3600)
    other, _ = session_client(env)
    assert other.get(CONVERSATIONS).status_code == 200
    assert other.get(messages(pk)).status_code == 200
