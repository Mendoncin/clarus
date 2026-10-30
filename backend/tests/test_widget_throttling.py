from unittest.mock import Mock

import pytest
from apps.conversations import turns
from apps.conversations.models import Message
from apps.widget.throttling import (
    WidgetMessageAssistantThrottle,
    WidgetMessageIPThrottle,
    WidgetMessageReadThrottle,
    WidgetMessageSessionThrottle,
    WidgetSessionCreationThrottle,
)
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from .test_widget import authorize, create_session, url

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setattr(SimpleRateThrottle, "timer", staticmethod(lambda: 10000))


def test_session_creation_twenty_per_ip_and_untrusted_forwarding(
    setup_widget, monkeypatch
):
    env = setup_widget
    monkeypatch.setattr(
        turns, "start_visitor_session", Mock(wraps=turns.start_visitor_session)
    )
    for index in range(20):
        response = env.client.post(
            url(env.assistant, "sessions"),
            {},
            format="json",
            HTTP_X_FORWARDED_FOR=f"198.51.100.{index}",
        )
        assert response.status_code == 201
    response = env.client.post(
        url(env.assistant, "sessions"),
        {},
        format="json",
        HTTP_X_FORWARDED_FOR="203.0.113.99",
    )
    assert response.status_code == 429 and response["Retry-After"] == "3600"
    assert turns.start_visitor_session.call_count == 20


def test_seventh_message_per_session_rejected_before_persistence(setup_widget):
    env = setup_widget
    authorize(env, create_session(env))
    for _ in range(6):
        assert (
            env.client.post(
                url(env.assistant), {"content": "Q"}, format="json"
            ).status_code
            == 201
        )
    response = env.client.post(url(env.assistant), {"content": "Q"}, format="json")
    assert response.status_code == 429 and response["Retry-After"] == "60"
    assert Message.objects.count() == 12 and env.rag.call_count == 6
    authorize(env, create_session(env))
    assert (
        env.client.post(
            url(env.assistant), {"content": "new visitor"}, format="json"
        ).status_code
        == 201
    )


def test_ip_limit_across_sessions_and_forwarding_does_not_bypass(setup_widget):
    env = setup_widget
    for session in range(6):
        authorize(env, create_session(env))
        for turn in range(5):
            response = env.client.post(
                url(env.assistant),
                {"content": "Q"},
                format="json",
                HTTP_X_FORWARDED_FOR=f"198.51.100.{session * 5 + turn}",
            )
            assert response.status_code == 201
    authorize(env, create_session(env))
    assert (
        env.client.post(
            url(env.assistant),
            {"content": "Q"},
            format="json",
            HTTP_X_FORWARDED_FOR="203.0.113.2",
        ).status_code
        == 429
    )
    assert Message.objects.count() == 60 and env.rag.call_count == 30


def test_assistant_limit_across_ips_and_independent_assistants(setup_widget):
    from apps.assistants.models import Assistant

    env = setup_widget
    for index in range(50):
        env.client = APIClient(REMOTE_ADDR=f"198.51.100.{index}")
        authorize(env, create_session(env))
        for _ in range(6):
            assert (
                env.client.post(
                    url(env.assistant), {"content": "Q"}, format="json"
                ).status_code
                == 201
            )
    env.client = APIClient(REMOTE_ADDR="203.0.113.20")
    authorize(env, create_session(env))
    rejected = env.client.post(url(env.assistant), {"content": "Q"}, format="json")
    assert rejected.status_code == 429 and rejected["Retry-After"] == "3600"
    assert Message.objects.count() == 600 and env.rag.call_count == 300
    env.assistant = Assistant.objects.create(
        name="Independent", institution=env.institution, widget_enabled=True
    )
    authorize(env, create_session(env))
    assert (
        env.client.post(url(env.assistant), {"content": "Q"}, format="json").status_code
        == 201
    )


def test_rates_are_configurable_and_initial_values():
    for cls, expected in [
        (WidgetSessionCreationThrottle, "20/hour"),
        (WidgetMessageSessionThrottle, "6/minute"),
        (WidgetMessageIPThrottle, "30/minute"),
        (WidgetMessageAssistantThrottle, "300/hour"),
        (WidgetMessageReadThrottle, "120/minute"),
    ]:
        assert cls().get_rate() == expected


def message_buckets(session, ip):
    from django.core.cache import cache

    identities = {
        "widget_messages_session": session.pk,
        "widget_messages_ip": ip,
        "widget_messages_assistant": session.assistant_id,
    }
    return {
        scope: cache.get(f"throttle_{scope}_{identity}", [])
        for scope, identity in identities.items()
    }


def test_rejected_session_attack_cannot_exhaust_shared_assistant(setup_widget):
    """Review reproduction: 305 POSTs must debit the three budgets only six times."""
    from apps.conversations.models import WidgetSession

    env = setup_widget
    ip_a = "198.51.100.10"
    env.client = APIClient(REMOTE_ADDR=ip_a)
    authorize(env, create_session(env))
    session = WidgetSession.objects.get()
    statuses = [
        env.client.post(url(env.assistant), {"content": "Q"}, format="json").status_code
        for _ in range(305)
    ]
    assert statuses.count(201) == 6 and statuses.count(429) == 299
    assert env.rag.call_count == 6 and Message.objects.count() == 12
    assert {
        scope: len(hits) for scope, hits in message_buckets(session, ip_a).items()
    } == {
        "widget_messages_session": 6,
        "widget_messages_ip": 6,
        "widget_messages_assistant": 6,
    }
    env.client = APIClient(REMOTE_ADDR="203.0.113.20")
    authorize(env, create_session(env))
    assert (
        env.client.post(
            url(env.assistant), {"content": "Independent visitor"}, format="json"
        ).status_code
        == 201
    )
    assert env.rag.call_count == 7 and Message.objects.count() == 14


def test_assistant_rejection_preserves_session_and_ip_capacity(
    setup_widget, monkeypatch
):
    from apps.assistants.models import Assistant
    from apps.conversations.models import WidgetSession
    from django.core.cache import cache

    env = setup_widget
    monkeypatch.setattr(WidgetMessageIPThrottle, "rate", "1/min", raising=False)
    monkeypatch.setattr(WidgetMessageAssistantThrottle, "rate", "1/hour", raising=False)
    ip = "198.51.100.1"
    env.client = APIClient(REMOTE_ADDR=ip)
    authorize(env, create_session(env))
    session = WidgetSession.objects.get()
    cache.set(f"throttle_widget_messages_assistant_{env.assistant.pk}", [10000], 3600)
    before = message_buckets(session, ip)
    rejected = env.client.post(url(env.assistant), {"content": "Q"}, format="json")
    assert rejected.status_code == 429 and rejected["Retry-After"] == "3600"
    assert message_buckets(session, ip) == before
    assert not Message.objects.exists()
    env.rag.assert_not_called()
    env.assistant = Assistant.objects.create(
        name="Other", institution=env.institution, widget_enabled=True
    )
    authorize(env, create_session(env))
    assert (
        env.client.post(
            url(env.assistant), {"content": "Other Assistant"}, format="json"
        ).status_code
        == 201
    )


def test_ip_rejection_preserves_session_and_assistant_capacity(
    setup_widget, monkeypatch
):
    from apps.conversations.models import WidgetSession
    from django.core.cache import cache

    env = setup_widget
    monkeypatch.setattr(WidgetMessageIPThrottle, "rate", "1/min", raising=False)
    monkeypatch.setattr(WidgetMessageAssistantThrottle, "rate", "1/hour", raising=False)
    ip = "198.51.100.1"
    env.client = APIClient(REMOTE_ADDR=ip)
    authorize(env, create_session(env))
    session = WidgetSession.objects.get()
    cache.set(f"throttle_widget_messages_ip_{ip}", [10000], 60)
    before = message_buckets(session, ip)
    for _ in range(5):
        rejected = env.client.post(url(env.assistant), {"content": "Q"}, format="json")
        assert rejected.status_code == 429 and rejected["Retry-After"] == "60"
        assert message_buckets(session, ip) == before
    assert not Message.objects.exists()
    env.rag.assert_not_called()
    env.client = APIClient(REMOTE_ADDR="203.0.113.2")
    authorize(env, create_session(env))
    assert (
        env.client.post(
            url(env.assistant), {"content": "Other IP"}, format="json"
        ).status_code
        == 201
    )


def test_each_admission_records_exactly_one_hit_in_all_scopes(setup_widget):
    from apps.conversations.models import WidgetSession

    env = setup_widget
    ip = "198.51.100.1"
    env.client = APIClient(REMOTE_ADDR=ip)
    authorize(env, create_session(env))
    session = WidgetSession.objects.get()
    for count in (1, 2):
        assert (
            env.client.post(
                url(env.assistant), {"content": "Q"}, format="json"
            ).status_code
            == 201
        )
        assert all(
            hits == [10000] * count for hits in message_buckets(session, ip).values()
        )
        assert Message.objects.filter(role="user").count() == count
        assert Message.objects.filter(role="assistant").count() == count
        assert env.rag.call_count == count


@pytest.mark.parametrize(
    "blocked",
    ["widget_messages_session", "widget_messages_ip", "widget_messages_assistant"],
)
def test_any_throttle_rejection_performs_no_cache_writes_or_turn_side_effects(
    setup_widget, monkeypatch, blocked
):
    from apps.conversations.models import WidgetSession
    from django.core.cache import cache

    env = setup_widget
    ip = "198.51.100.1"
    env.client = APIClient(REMOTE_ADDR=ip)
    authorize(env, create_session(env))
    session = WidgetSession.objects.get()
    identities = {
        "widget_messages_session": session.pk,
        "widget_messages_ip": ip,
        "widget_messages_assistant": session.assistant_id,
    }
    for scope, identity in identities.items():
        limit = {
            "widget_messages_session": 6,
            "widget_messages_ip": 30,
            "widget_messages_assistant": 300,
        }[scope]
        cache.set(
            f"throttle_{scope}_{identity}",
            [9999] * (limit if scope == blocked else 1),
            3600,
        )
    before = message_buckets(session, ip)
    writes = Mock(wraps=cache.set)
    monkeypatch.setattr(cache, "set", writes)
    result = env.client.post(url(env.assistant), {"content": "Q"}, format="json")
    assert result.status_code == 429
    assert result["Retry-After"] == (
        "3599" if blocked == "widget_messages_assistant" else "59"
    )
    assert message_buckets(session, ip) == before
    writes.assert_not_called()
    assert not Message.objects.filter(role="user").exists()
    assert not Message.objects.filter(role="assistant").exists()
    env.rag.assert_not_called()


def test_retry_after_accounts_for_all_blocking_windows(setup_widget):
    from apps.conversations.models import WidgetSession
    from django.core.cache import cache

    env = setup_widget
    ip = "198.51.100.1"
    env.client = APIClient(REMOTE_ADDR=ip)
    authorize(env, create_session(env))
    session = WidgetSession.objects.get()
    cache.set(f"throttle_widget_messages_session_{session.pk}", [9950] * 6, 60)
    cache.set(f"throttle_widget_messages_ip_{ip}", [9970] * 30, 60)
    cache.set(
        f"throttle_widget_messages_assistant_{session.assistant_id}", [9990] * 300, 3600
    )
    before = message_buckets(session, ip)
    response = env.client.post(url(env.assistant), {"content": "Q"}, format="json")
    assert response.status_code == 429 and response["Retry-After"] == "3590"
    assert message_buckets(session, ip) == before
    assert not Message.objects.exists()
    env.rag.assert_not_called()


def test_windows_expire_at_boundaries_without_sleep_or_rejected_writes(
    setup_widget, monkeypatch
):
    from apps.conversations.models import WidgetSession
    from django.core.cache import cache

    env = setup_widget
    clock = [10000]
    monkeypatch.setattr(SimpleRateThrottle, "timer", staticmethod(lambda: clock[0]))
    monkeypatch.setattr(WidgetMessageSessionThrottle, "rate", "1/min", raising=False)
    monkeypatch.setattr(WidgetMessageIPThrottle, "rate", "1/min", raising=False)
    monkeypatch.setattr(WidgetMessageAssistantThrottle, "rate", "2/hour", raising=False)
    ip = "198.51.100.1"
    env.client = APIClient(REMOTE_ADDR=ip)
    authorize(env, create_session(env))
    session = WidgetSession.objects.get()
    writes = Mock(wraps=cache.set)
    monkeypatch.setattr(cache, "set", writes)

    def send():
        return env.client.post(url(env.assistant), {"content": "Q"}, format="json")

    assert send().status_code == 201
    assert sorted(call.args[2] for call in writes.call_args_list) == [60, 60, 3600]
    before = message_buckets(session, ip)
    clock[0] = 10059
    writes.reset_mock()
    result = send()
    assert result.status_code == 429 and result["Retry-After"] == "1"
    writes.assert_not_called()
    assert message_buckets(session, ip) == before
    clock[0] = 10060
    assert send().status_code == 201
    assert message_buckets(session, ip)["widget_messages_assistant"] == [10060, 10000]
    before = message_buckets(session, ip)
    clock[0] = 10120
    writes.reset_mock()
    result = send()
    assert result.status_code == 429 and result["Retry-After"] == "3480"
    assert (
        message_buckets(session, ip) == before
    )  # Even locally expired histories remain untouched on rejection.
    writes.assert_not_called()
    clock[0] = 13600
    assert send().status_code == 201
    assert message_buckets(session, ip) == {
        "widget_messages_session": [13600],
        "widget_messages_ip": [13600],
        "widget_messages_assistant": [13600, 10060],
    }
    assert env.rag.call_count == 3 and Message.objects.count() == 6


def test_history_read_quota_is_per_session_and_independent_of_post(setup_widget):
    from apps.conversations.models import WidgetSession
    from apps.conversations.widget_sessions import token_hash
    from django.core.cache import cache

    env = setup_widget
    a_token = create_session(env)
    a = WidgetSession.objects.get(token_hash=token_hash(a_token))
    b_token = create_session(env)
    b = WidgetSession.objects.get(token_hash=token_hash(b_token))
    Message.objects.create(conversation=a.conversation, role="user", content="A only")
    Message.objects.create(conversation=b.conversation, role="user", content="B only")
    authorize(env, a_token)
    for _ in range(120):
        response = env.client.get(url(env.assistant))
        assert response.status_code == 200
        assert [message["content"] for message in response.data["results"]] == [
            "A only"
        ]
    rejected = env.client.get(url(env.assistant))
    assert rejected.status_code == 429 and rejected["Retry-After"] == "60"
    assert Message.objects.count() == 2
    env.rag.assert_not_called()
    assert all(not hits for hits in message_buckets(a, "127.0.0.1").values())
    assert len(cache.get(f"throttle_widget_messages_read_{a.pk}")) == 120
    authorize(env, b_token)
    response = env.client.get(url(env.assistant))
    assert response.status_code == 200
    assert [message["content"] for message in response.data["results"]] == ["B only"]
    assert cache.get(f"throttle_widget_messages_read_{b.pk}") == [10000]
    authorize(env, a_token)
    for _ in range(6):
        assert (
            env.client.post(
                url(env.assistant), {"content": "Q"}, format="json"
            ).status_code
            == 201
        )
    assert (
        env.client.post(url(env.assistant), {"content": "Q"}, format="json").status_code
        == 429
    )
    assert env.rag.call_count == 6 and Message.objects.count() == 14
    assert len(cache.get(f"throttle_widget_messages_read_{a.pk}")) == 120


@pytest.mark.parametrize("invalid", ["expired", "revoked", "unknown", "missing"])
def test_read_throttle_never_precedes_session_authentication(setup_widget, invalid):
    from datetime import timedelta

    from apps.conversations.models import WidgetSession
    from django.core.cache import cache
    from django.utils import timezone

    env = setup_widget
    token = create_session(env)
    session = WidgetSession.objects.get()
    cache.set(f"throttle_widget_messages_read_{session.pk}", [10000] * 120, 60)
    if invalid == "expired":
        session.expires_at = timezone.now() - timedelta(seconds=1)
        session.save()
    elif invalid == "revoked":
        session.revoked_at = timezone.now()
        session.save()
    elif invalid == "unknown":
        token = "a" * 43
    if invalid != "missing":
        authorize(env, token)
    response = env.client.get(url(env.assistant))
    assert response.status_code == 401 and response["WWW-Authenticate"] == "Widget"
    assert not Message.objects.exists()
    env.rag.assert_not_called()


def test_read_head_shares_read_window_and_resets_without_sleep(
    setup_widget, monkeypatch
):
    env = setup_widget
    clock = [10000]
    monkeypatch.setattr(SimpleRateThrottle, "timer", staticmethod(lambda: clock[0]))
    monkeypatch.setattr(WidgetMessageReadThrottle, "rate", "2/min", raising=False)
    authorize(env, create_session(env))
    assert env.client.get(url(env.assistant)).status_code == 200
    assert env.client.head(url(env.assistant)).status_code == 200
    rejected = env.client.get(url(env.assistant))
    assert rejected.status_code == 429 and rejected["Retry-After"] == "60"
    clock[0] = 10060
    assert env.client.get(url(env.assistant)).status_code == 200
    assert not Message.objects.exists()
    env.rag.assert_not_called()


def test_retry_after_handles_histories_over_a_lowered_rate(setup_widget, monkeypatch):
    from apps.conversations.models import WidgetSession
    from django.core.cache import cache

    env = setup_widget
    monkeypatch.setattr(WidgetMessageSessionThrottle, "rate", "2/min", raising=False)
    authorize(env, create_session(env))
    session = WidgetSession.objects.get()
    hits = [10000, 9990, 9980]
    cache.set(f"throttle_widget_messages_session_{session.pk}", hits, 60)
    response = env.client.post(url(env.assistant), {"content": "Q"}, format="json")
    assert response.status_code == 429 and response["Retry-After"] == "50"
    assert cache.get(f"throttle_widget_messages_session_{session.pk}") == hits
    assert not Message.objects.exists()
    env.rag.assert_not_called()
