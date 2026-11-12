"""F1/F3: bounded attempts and authorized-operation accounting on PostgreSQL."""

import secrets
from datetime import timedelta
from unittest.mock import Mock
from uuid import uuid4

import pytest
from apps.conversations import turns
from apps.conversations.models import Conversation, Message, WidgetSession
from apps.integrations import credentials
from apps.integrations.models import IntegrationSession
from apps.integrations.throttling import (
    ConversationIdentityBucket,
    ConversationSessionBucket,
    MessageAssistantBucket,
    MessageAttemptIPBucket,
    MessageAttemptSessionBucket,
)
from apps.integrations.views import UUIDIntegrationConversationViewSet
from django.core.cache import cache
from django.utils import timezone
from rest_framework.throttling import SimpleRateThrottle

from .test_integration_throttling import post, snapshots
from .test_integrations import (
    CONVERSATIONS,
    create_conversation,
    messages,
    other_integration,
    session_client,
)
from .test_integrations import env as integration_fixture

env = integration_fixture
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    now = [10000]
    monkeypatch.setattr(SimpleRateThrottle, "timer", staticmethod(lambda: now[0]))
    return now


def latest_session():
    return IntegrationSession.objects.latest("id")


def creation_keys(session):
    return (
        f"throttle_integration_conversations_session_{session.pk}",
        f"throttle_integration_conversations_identity_{session.integration_id}:{credentials.digest(session.external_user_id)}",
    )


def attempt_keys(session, ip="127.0.0.1"):
    return (
        f"throttle_integration_message_attempts_session_{session.pk}",
        f"throttle_integration_message_attempts_ip_{ip}",
    )


def hits(keys):
    return [cache.get(key, []) for key in keys]


def assert_no_turn(env):
    assert not Message.objects.exists()
    env.rag.assert_not_called()


def test_first_ten_creations_then_429_without_other_quota_or_turn_side_effects(
    env, monkeypatch
):
    client, _ = session_client(env)
    session = latest_session()
    start = Mock(wraps=turns.start_as_external)
    monkeypatch.setattr(turns, "start_as_external", start)
    for _ in range(10):
        create_conversation(client)
    before = hits(creation_keys(session))
    writes = Mock(wraps=cache.set)
    monkeypatch.setattr(cache, "set", writes)
    for _ in range(3):
        response = client.post(CONVERSATIONS, {}, format="json")
        assert response.status_code == 429 and response["Retry-After"] == "3600"
    writes.assert_not_called()
    assert hits(creation_keys(session)) == before == [[10000] * 10, [10000] * 10]
    assert Conversation.objects.count() == start.call_count == 10
    assert all(not history for history in snapshots(session).values())
    assert_no_turn(env)


def test_daily_identity_quota_survives_new_sessions_and_separates_identities_and_integrations(
    env,
):
    for _ in range(3):
        client, _ = session_client(env)
        for _ in range(10):
            create_conversation(client)
    fourth, _ = session_client(env)
    session = latest_session()
    response = fourth.post(CONVERSATIONS, {}, format="json")
    assert response.status_code == 429 and response["Retry-After"] == "86400"
    assert hits(creation_keys(session)) == [[], [10000] * 30]
    assert Conversation.objects.count() == 30
    different, _ = session_client(env, "different")
    create_conversation(different)
    env.integration = other_integration(env)
    env.credential, env.secret = credentials.create_credential(env.integration)
    other, _ = session_client(env)  # Same literal identity, different Integration.
    create_conversation(other)
    assert Conversation.objects.count() == 32
    assert_no_turn(env)


@pytest.mark.parametrize("blocked", ["session", "identity"])
def test_creation_two_phase_rejection_never_writes_either_counter(
    env, monkeypatch, blocked
):
    client, _ = session_client(env)
    session = latest_session()
    keys = creation_keys(session)
    for key, limit, name in zip(keys, (10, 30), ("session", "identity")):
        cache.set(key, [9999] * (limit if name == blocked else 1), 86400)
    before = hits(keys)
    writes = Mock(wraps=cache.set)
    monkeypatch.setattr(cache, "set", writes)
    response = client.post(CONVERSATIONS, {}, format="json")
    assert response.status_code == 429
    assert response["Retry-After"] == ("3599" if blocked == "session" else "86399")
    assert hits(keys) == before
    writes.assert_not_called()
    assert not Conversation.objects.exists()
    assert_no_turn(env)


@pytest.mark.parametrize(
    "body", [{"external_user_id": "other"}, [], {"assistant_id": 1}]
)
def test_invalid_creation_body_precedes_quota_accounting(env, body):
    client, _ = session_client(env)
    session = latest_session()
    assert client.post(CONVERSATIONS, body, format="json").status_code == 400
    assert hits(creation_keys(session)) == [[], []]
    assert not Conversation.objects.exists()
    assert_no_turn(env)


def test_creation_windows_expire_at_hour_and_day_boundaries(env, monkeypatch, clock):
    monkeypatch.setattr(ConversationSessionBucket, "rate", "1/hour", raising=False)
    monkeypatch.setattr(ConversationIdentityBucket, "rate", "2/day", raising=False)
    client, _ = session_client(env)
    session = latest_session()
    create_conversation(client)
    clock[0] = 13599
    response = client.post(CONVERSATIONS, {}, format="json")
    assert response.status_code == 429 and response["Retry-After"] == "1"
    clock[0] = 13600
    create_conversation(client)
    clock[0] = 96400 - 1
    response = client.post(CONVERSATIONS, {}, format="json")
    assert response.status_code == 429 and response["Retry-After"] == "1"
    clock[0] = 96400
    create_conversation(client)
    assert hits(creation_keys(session)) == [[96400], [96400, 13600]]
    assert Conversation.objects.count() == 3


def test_nonexistent_ids_cannot_exhaust_assistant_three_per_hour_reproduction(
    env, monkeypatch, record_property
):
    monkeypatch.setattr(MessageAssistantBucket, "rate", "3/hour", raising=False)
    client, _ = session_client(env)
    session = latest_session()
    before = snapshots(session)
    codes = [post(client, str(uuid4())).status_code for index in range(3)]
    assert codes == [404, 404, 404]
    assert snapshots(session) == before
    assert hits(attempt_keys(session)) == [[10000] * 3, [10000] * 3]
    assert not Conversation.objects.exists()
    assert_no_turn(env)
    other, _ = session_client(env, "another-employee")
    pk = create_conversation(other)
    assert post(other, pk).status_code == 201
    assert Message.objects.count() == 2 and env.rag.call_count == 1
    assert len(snapshots(session)["integration_messages_assistant"]) == 1
    record_property(
        "F3_reproduction",
        "3 invalid POSTs: 404/404/404; attempts session=3, IP=3; admitted session=0, identity=0, Assistant=0; another identity: 201, 2 Messages, 1 RAG",
    )


@pytest.mark.parametrize(
    "owner",
    ["other_user", "other_integration", "other_institution", "internal", "widget"],
)
def test_inaccessible_conversations_preserve_all_admitted_budgets_and_history(
    env, owner
):
    attacker, _ = session_client(env)
    attacker_session = latest_session()
    if owner in ("other_user", "other_integration", "other_institution"):
        if owner != "other_user":
            env.integration = other_integration(
                env, foreign=owner == "other_institution"
            )
            env.credential, env.secret = credentials.create_credential(env.integration)
        victim, _ = session_client(
            env, "victim" if owner == "other_user" else "employee-123"
        )
        pk = create_conversation(victim)
    elif owner == "internal":
        pk = Conversation.objects.create(
            institution=env.institution, assistant=env.assistant, user=env.user
        ).public_id
    else:
        widget = WidgetSession.objects.create(
            institution=env.institution,
            assistant=env.assistant,
            token_hash=credentials.digest(secrets.token_urlsafe(32)),
            expires_at=timezone.now() + timedelta(hours=1),
        )
        pk = Conversation.objects.create(
            institution=env.institution, assistant=env.assistant, widget_session=widget
        ).public_id
    conversation = Conversation.objects.get(public_id=pk)
    original_activity = conversation.updated_at
    Message.objects.create(
        conversation=conversation, role="user", content="Existing private history"
    )
    original = list(Message.objects.values_list("id", "conversation_id", "content"))
    before = snapshots(attacker_session)
    assert post(attacker, pk).status_code == 404
    assert snapshots(attacker_session) == before
    assert hits(attempt_keys(attacker_session)) == [[10000], [10000]]
    assert (
        list(Message.objects.values_list("id", "conversation_id", "content"))
        == original
    )
    conversation.refresh_from_db()
    assert conversation.updated_at == original_activity
    env.rag.assert_not_called()


def test_attempt_guard_stops_lookup_after_sixty_invalid_requests(env, monkeypatch):
    client, _ = session_client(env)
    session = latest_session()
    lookup = Mock(wraps=UUIDIntegrationConversationViewSet.get_object)
    monkeypatch.setattr(
        UUIDIntegrationConversationViewSet, "get_object", lambda view: lookup(view)
    )
    for index in range(60):
        assert post(client, str(uuid4())).status_code == 404
    before = hits(attempt_keys(session))
    response = post(client, 999999)
    assert response.status_code == 429 and response["Retry-After"] == "60"
    assert lookup.call_count == 60
    assert hits(attempt_keys(session)) == before == [[10000] * 60, [10000] * 60]
    assert all(not history for history in snapshots(session).values())
    assert_no_turn(env)


def test_attempt_ip_guard_shared_across_sessions_ignores_untrusted_forwarding(
    env, monkeypatch
):
    monkeypatch.setattr(MessageAttemptIPBucket, "rate", "2/min", raising=False)
    for index in range(2):
        client, _ = session_client(env, f"employee-{index}")
        response = client.post(
            messages(999999),
            {"content": "Q"},
            format="json",
            HTTP_X_FORWARDED_FOR=f"198.51.100.{index}",
        )
        assert response.status_code == 404
    client, _ = session_client(env, "third")
    session = latest_session()
    response = post(client, 999999)
    assert response.status_code == 429
    assert hits(attempt_keys(session)) == [[], [10000, 10000]]
    client.defaults["REMOTE_ADDR"] = "198.51.100.10"
    assert post(client, 999999).status_code == 404
    assert all(not history for history in snapshots(session).values())
    assert_no_turn(env)


@pytest.mark.parametrize("blocked", ["session", "ip"])
def test_attempt_rejection_never_writes_other_attempt_or_admitted_counters(
    env, monkeypatch, blocked
):
    client, _ = session_client(env)
    session = latest_session()
    for key, limit, name in zip(attempt_keys(session), (60, 180), ("session", "ip")):
        cache.set(key, [9999] * (limit if name == blocked else 1), 60)
    before = hits(attempt_keys(session))
    writes = Mock(wraps=cache.set)
    monkeypatch.setattr(cache, "set", writes)
    assert post(client, 999999).status_code == 429
    writes.assert_not_called()
    assert hits(attempt_keys(session)) == before
    assert all(not history for history in snapshots(session).values())
    assert_no_turn(env)


@pytest.mark.parametrize(
    "body", [{}, {"content": " "}, {"content": 1}, {"content": "Q", "user": "other"}]
)
def test_invalid_message_input_only_consumes_attempts(env, body):
    client, _ = session_client(env)
    pk = create_conversation(client)
    session = latest_session()
    assert client.post(messages(pk), body, format="json").status_code == 400
    assert hits(attempt_keys(session)) == [[10000], [10000]]
    assert all(not history for history in snapshots(session).values())
    assert_no_turn(env)


def test_valid_admission_records_once_and_shared_rejection_preserves_other_budgets(
    env, monkeypatch
):
    monkeypatch.setattr(MessageAssistantBucket, "rate", "1/hour", raising=False)
    client, _ = session_client(env)
    pk = create_conversation(client)
    session = latest_session()
    assert post(client, pk).status_code == 201
    assert all(history == [10000] for history in snapshots(session).values())
    assert hits(attempt_keys(session)) == [[10000], [10000]]
    other, _ = session_client(env, "another-employee")
    other_pk = create_conversation(other)
    other_session = latest_session()
    before = snapshots(other_session)
    response = post(other, other_pk)
    assert response.status_code == 429 and response["Retry-After"] == "3600"
    assert snapshots(other_session) == before
    assert hits(attempt_keys(other_session)) == [[10000], [10000, 10000]]
    assert not Message.objects.filter(conversation__public_id=other_pk).exists()
    assert Message.objects.count() == 2 and env.rag.call_count == 1


def test_attempt_windows_expire_at_exact_boundary_without_sleep(
    env, monkeypatch, clock
):
    monkeypatch.setattr(MessageAttemptSessionBucket, "rate", "1/min", raising=False)
    client, _ = session_client(env)
    session = latest_session()
    assert post(client, 999999).status_code == 404
    clock[0] = 10059
    response = post(client, 999999)
    assert response.status_code == 429 and response["Retry-After"] == "1"
    clock[0] = 10060
    assert post(client, 999999).status_code == 404
    assert hits(attempt_keys(session)) == [[10060], [10060]]
    assert all(not history for history in snapshots(session).values())
    assert_no_turn(env)
