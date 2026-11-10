"""Feedback quotas never debit generation buckets; Widget admission is two-phase."""

import pytest
from apps.conversations import turns
from apps.integrations import credentials
from django.core.cache import cache
from rest_framework.throttling import SimpleRateThrottle

from .test_feedback import authenticated, target
from .test_feedback import env as feedback_fixture

env = feedback_fixture

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("channel", ["chat", "widget", "integration"])
def test_default_threshold_retry_after_and_no_write_after_rejection(
    env, channel, monkeypatch
):
    monkeypatch.setattr(SimpleRateThrottle, "timer", staticmethod(lambda: 1000))
    c = env.channels[channel]
    budgets = [
        "conversation_messages",
        "widget_messages_session",
        "widget_messages_ip",
        "widget_messages_assistant",
        "integration_messages_session",
        "integration_messages_identity",
        "integration_messages_assistant",
    ]
    keys = [
        f"throttle_{scope}_{value}"
        for scope in budgets
        for value in (
            env.user.pk,
            env.widget_session.pk,
            env.assistant.pk,
            env.session.pk,
            "127.0.0.1",
        )
    ]
    for key in keys:
        cache.set(key, [999], 120)
    before = {key: cache.get(key) for key in keys}
    for i in range(30):
        response = c.client.put(
            c.url, {"rating": "positive", "comment": str(i)}, format="json"
        )
        assert response.status_code == (201 if i == 0 else 200), response.data
    response = c.client.put(
        c.url, {"rating": "negative", "comment": "rejected"}, format="json"
    )
    assert response.status_code == 429 and response["Retry-After"] == "60"
    c.message.refresh_from_db()
    assert (
        c.message.feedback.rating == "positive" and c.message.feedback.comment == "29"
    )
    assert {key: cache.get(key) for key in keys} == before
    env.rag.assert_not_called()


def test_widget_two_phase_independent_sessions_and_no_cross_scope_debits(
    env, monkeypatch
):
    rates = {
        **SimpleRateThrottle.THROTTLE_RATES,
        "widget_feedback_session": "2/min",
        "widget_feedback_ip": "3/min",
    }
    monkeypatch.setattr(SimpleRateThrottle, "THROTTLE_RATES", rates)
    monkeypatch.setattr(SimpleRateThrottle, "timer", staticmethod(lambda: 1000))
    c = env.channels["widget"]
    for _ in range(2):
        assert c.client.put(
            c.url, {"rating": "positive"}, format="json"
        ).status_code in (200, 201)
    ip_key = "throttle_widget_feedback_ip_127.0.0.1"
    before = cache.get(ip_key)
    assert c.client.put(c.url, {"rating": "negative"}, format="json").status_code == 429
    assert cache.get(ip_key) == before
    session, token = turns.start_visitor_session(assistant=env.assistant)
    message = target(session.conversation)
    url = (
        f"/api/widget/{env.assistant.public_id}/messages/{message.public_id}/feedback/"
    )
    client = authenticated("Widget", token)
    assert client.put(url, {"rating": "positive"}, format="json").status_code == 201
    session_key = f"throttle_widget_feedback_session_{session.pk}"
    before = cache.get(session_key)
    assert client.put(url, {"rating": "negative"}, format="json").status_code == 429
    assert cache.get(session_key) == before
    assert (
        client.put(
            url, {"rating": "negative"}, format="json", REMOTE_ADDR="192.0.2.2"
        ).status_code
        == 200
    )


def test_integration_independent_sessions_and_identities(env, monkeypatch):
    monkeypatch.setattr(
        SimpleRateThrottle,
        "THROTTLE_RATES",
        {**SimpleRateThrottle.THROTTLE_RATES, "integration_feedback_session": "1/min"},
    )
    c = env.channels["integration"]
    assert c.client.put(c.url, {"rating": "positive"}, format="json").status_code == 201
    assert c.client.put(c.url, {"rating": "negative"}, format="json").status_code == 429
    for identity in ("employee", "another-employee"):
        session, token = credentials.issue_session(
            credential=env.credential, external_user_id=identity, metadata={}
        )
        client = authenticated("IntegrationSession", token)
        if identity == "employee":
            url = c.url
        else:
            conv = turns.start_as_external(session=session)
            message = target(conv)
            url = f"/api/integration/conversations/{conv.pk}/messages/{message.pk}/feedback/"
        assert client.put(url, {"rating": "negative"}, format="json").status_code in (
            200,
            201,
        )
        assert client.put(url, {"rating": "positive"}, format="json").status_code == 429


@pytest.mark.parametrize("channel", ["chat", "widget", "integration"])
def test_invalid_target_and_body_do_not_debit_feedback_quota(env, channel, monkeypatch):
    scope = {
        "chat": "conversation_feedback",
        "widget": "widget_feedback_session",
        "integration": "integration_feedback_session",
    }[channel]
    monkeypatch.setattr(
        SimpleRateThrottle,
        "THROTTLE_RATES",
        {**SimpleRateThrottle.THROTTLE_RATES, scope: "1/min"},
    )
    c = env.channels[channel]
    assert c.client.put(c.url, {"rating": "invalid"}, format="json").status_code == 400
    missing = c.url.replace(
        f"/{c.message.pk if channel == 'integration' else c.message.public_id}/feedback/",
        "/00000000-0000-4000-8000-000000999999/feedback/"
        if channel == "widget"
        else "/999999/feedback/",
    )
    assert (
        c.client.put(missing, {"rating": "positive"}, format="json").status_code == 404
    )
    assert c.client.put(c.url, {"rating": "positive"}, format="json").status_code == 201
    assert c.client.put(c.url, {"rating": "negative"}, format="json").status_code == 429


@pytest.mark.parametrize("channel,limit", [("widget", 60), ("integration", 60)])
def test_invalid_feedback_attempts_are_bounded_before_target_lookup(
    env, channel, limit, monkeypatch
):
    from apps.conversations import feedback_views
    from apps.conversations.models import Feedback

    monkeypatch.setattr(SimpleRateThrottle, "timer", staticmethod(lambda: 1000))
    c = env.channels[channel]
    original = feedback_views.feedback_target
    calls = []

    def lookup(*args, **kwargs):
        calls.append(args)
        return original(*args, **kwargs)

    monkeypatch.setattr(feedback_views, "feedback_target", lookup)
    foreign = c.url.replace(
        f"/{c.message.pk if channel == 'integration' else c.message.public_id}/feedback/",
        f"/{env.foreign_message.pk if channel == 'integration' else env.foreign_message.public_id}/feedback/",
    )
    missing = c.url.replace(
        f"/{c.message.pk if channel == 'integration' else c.message.public_id}/feedback/",
        "/00000000-0000-4000-8000-000000999999/feedback/"
        if channel == "widget"
        else "/999999/feedback/",
    )
    for i in range(limit):
        response = c.client.put(
            foreign if i % 2 else missing, {"rating": "positive"}, format="json"
        )
        assert response.status_code == 404
        if i == 0:
            body = response.data
        else:
            assert response.data == body
    assert len(calls) == limit
    response = c.client.put(c.url, {"rating": "negative"}, format="json")
    assert response.status_code == 429 and response["Retry-After"] == "60"
    assert len(calls) == limit and not Feedback.objects.exists()
    assert (
        cache.get(
            f"throttle_{'widget' if channel == 'widget' else 'integration'}_feedback_session_{env.widget_session.pk if channel == 'widget' else env.session.pk}"
        )
        is None
    )
    env.rag.assert_not_called()


@pytest.mark.parametrize("channel", ["widget", "integration"])
def test_invalid_attempts_do_not_poison_other_sessions_or_admitted_quotas(
    env, channel, monkeypatch
):
    attempt_scope = f"{channel}_feedback_attempts_session"
    monkeypatch.setattr(
        SimpleRateThrottle,
        "THROTTLE_RATES",
        {**SimpleRateThrottle.THROTTLE_RATES, attempt_scope: "2/min"},
    )
    c = env.channels[channel]
    missing = c.url.replace(
        f"/{c.message.pk if channel == 'integration' else c.message.public_id}/feedback/",
        "/00000000-0000-4000-8000-000000999999/feedback/"
        if channel == "widget"
        else "/999999/feedback/",
    )
    assert (
        c.client.put(missing, {"rating": "positive"}, format="json").status_code == 404
    )
    assert c.client.put(c.url, {"rating": "positive"}, format="json").status_code == 201
    assert c.client.put(c.url, {"rating": "negative"}, format="json").status_code == 429
    if channel == "widget":
        session, token = turns.start_visitor_session(assistant=env.assistant)
        conv = session.conversation
        client = authenticated("Widget", token)
        message = target(conv)
        url = f"/api/widget/{env.assistant.public_id}/messages/{message.public_id}/feedback/"
        admitted_id = session.pk
    else:
        session, token = credentials.issue_session(
            credential=env.credential, external_user_id="employee", metadata={}
        )
        client = authenticated("IntegrationSession", token)
        url = c.url
        admitted_id = session.pk
    response = client.put(url, {"rating": "negative"}, format="json")
    assert response.status_code in (200, 201)
    assert len(cache.get(f"throttle_{channel}_feedback_session_{admitted_id}")) == 1
    env.rag.assert_not_called()


def test_widget_attempt_buckets_reject_without_cross_bucket_accounting(
    env, monkeypatch
):
    monkeypatch.setattr(
        SimpleRateThrottle,
        "THROTTLE_RATES",
        {
            **SimpleRateThrottle.THROTTLE_RATES,
            "widget_feedback_attempts_session": "1/min",
            "widget_feedback_attempts_ip": "2/min",
        },
    )
    c = env.channels["widget"]
    missing = c.url.replace(
        f"/{c.message.public_id}/feedback/",
        "/00000000-0000-4000-8000-000000999999/feedback/",
    )
    assert c.client.put(missing, {}, format="json").status_code == 404
    ip_key = "throttle_widget_feedback_attempts_ip_127.0.0.1"
    before = cache.get(ip_key)
    assert c.client.put(missing, {}, format="json").status_code == 429
    assert cache.get(ip_key) == before
    for i in range(2):
        session, token = turns.start_visitor_session(assistant=env.assistant)
        client = authenticated("Widget", token)
        response = client.put(missing, {}, format="json")
        assert response.status_code == (404 if i == 0 else 429)
        if i == 1:
            assert (
                cache.get(f"throttle_widget_feedback_attempts_session_{session.pk}")
                is None
            )
    env.rag.assert_not_called()
