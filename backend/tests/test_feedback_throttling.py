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
    url = f"/api/widget/{env.assistant.public_id}/messages/{message.pk}/feedback/"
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
    missing = c.url.replace(f"/{c.message.pk}/feedback/", "/999999/feedback/")
    assert (
        c.client.put(missing, {"rating": "positive"}, format="json").status_code == 404
    )
    assert c.client.put(c.url, {"rating": "positive"}, format="json").status_code == 201
    assert c.client.put(c.url, {"rating": "negative"}, format="json").status_code == 429
