from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from apps.accounts.views import TokenView
from apps.conversations import turns
from apps.conversations.views import ConversationViewSet
from config.throttling import ConversationMessageThrottle
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework.throttling import (
    ScopedRateThrottle,
    SimpleRateThrottle,
    UserRateThrottle,
)


@pytest.fixture(autouse=True)
def deterministic_clock(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(SimpleRateThrottle, "timer", lambda self: clock[0])
    return clock


def request(user_id=1, method="get", forwarded="1.1.1.1"):
    raw = getattr(APIRequestFactory(), method)(
        "/api/conversations/1/messages/",
        {"content": "question"},
        format="json",
        REMOTE_ADDR="127.0.0.1",
        HTTP_X_FORWARDED_FOR=forwarded,
    )
    user = SimpleNamespace(
        pk=user_id,
        is_authenticated=True,
        institution_id=1,
        institution=SimpleNamespace(is_active=True),
    )
    force_authenticate(raw, user=user)
    return raw, user


def test_global_user_separation_and_expiry(monkeypatch, deterministic_clock):
    monkeypatch.setattr(UserRateThrottle, "rate", "2/min", raising=False)
    raw, user = request()
    req = Request(raw)
    req.user = user
    throttle = UserRateThrottle()
    assert throttle.allow_request(req, None)
    assert throttle.allow_request(req, None)
    assert not throttle.allow_request(req, None)
    assert throttle.wait() == 60
    req.user = SimpleNamespace(pk=2, is_authenticated=True)
    assert UserRateThrottle().allow_request(req, None)
    deterministic_clock[0] += 60
    req.user = user
    assert UserRateThrottle().allow_request(req, None)


def test_message_post_throttled_before_handler(monkeypatch):
    monkeypatch.setattr(ConversationMessageThrottle, "rate", "1/min", raising=False)
    monkeypatch.setattr(UserRateThrottle, "rate", "120/min", raising=False)
    ask = Mock()
    rag = Mock()
    monkeypatch.setattr(turns, "ask", ask)
    monkeypatch.setattr(turns, "answer_question", rag)
    post = ConversationViewSet.as_view({"post": "messages"})
    raw, user = request(method="post")
    # Seed only the message scope, leaving the global counter independent.
    req = Request(raw)
    req.user = user
    assert ConversationMessageThrottle().allow_request(req, None)
    raw, _ = request(method="post")
    response = post(raw, pk="1")
    assert response.status_code == 429
    assert response["Retry-After"] == "60"
    ask.assert_not_called()
    rag.assert_not_called()
    # No DB is allowed in this test; any persistence would fail it.
    view = ConversationViewSet()
    view.action = "messages"
    view.request = SimpleNamespace(method="GET")
    assert [type(t) for t in view.get_throttles()] == [UserRateThrottle]
    view.request.method = "POST"
    assert [type(t) for t in view.get_throttles()] == [
        UserRateThrottle,
        ConversationMessageThrottle,
    ]


def test_login_ip_and_untrusted_forwarded_header(monkeypatch, settings):
    settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "NUM_PROXIES": 0}
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", {"auth": "2/min"})
    login = TokenView.as_view()
    factory = APIRequestFactory()
    for index in range(3):
        raw = factory.post(
            "/api/auth/token/",
            {},
            format="json",
            REMOTE_ADDR="192.0.2.1",
            HTTP_X_FORWARDED_FOR=f"198.51.100.{index}",
        )
        response = login(raw)
        assert response.status_code == (400 if index < 2 else 429)
    assert response["Retry-After"] == "60"
    raw = factory.post("/api/auth/token/", {}, format="json", REMOTE_ADDR="192.0.2.2")
    assert login(raw).status_code == 400


def test_global_http_limit_and_per_user_separation(monkeypatch):
    from apps.accounts.views import LogoutView

    monkeypatch.setattr(UserRateThrottle, "rate", "2/min", raising=False)
    logout = LogoutView.as_view()
    for index in range(3):
        raw, user = request(method="post")
        token = Mock()
        force_authenticate(raw, user=user, token=token)
        response = logout(raw)
        assert response.status_code == (204 if index < 2 else 429)
        assert token.delete.call_count == (1 if index < 2 else 0)
    assert response["Retry-After"] == "60"
    raw, user = request(user_id=2, method="post")
    force_authenticate(raw, user=user, token=Mock())
    assert logout(raw).status_code == 204


def test_message_scope_is_separate_per_user(monkeypatch):
    monkeypatch.setattr(ConversationMessageThrottle, "rate", "1/min", raising=False)
    for user_id in [1, 2]:
        raw, user = request(user_id=user_id)
        req = Request(raw)
        req.user = user
        assert ConversationMessageThrottle().allow_request(req, None)
        assert not ConversationMessageThrottle().allow_request(req, None)
        assert UserRateThrottle().allow_request(req, None)


def test_default_rates_and_scopes(settings):
    assert settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] == {
        "user": "120/min",
        "institution_user_creation": "20/hour",
        "institution_invitation": "30/hour",
        "institution_analytics": "30/min",
        "auth": "5/min",
        "admin_login_account": "5/min",
        "admin_login_ip": "5/min",
        "conversation_messages": "10/min",
        "conversation_feedback": "30/min",
        "widget_feedback_attempts_session": "60/min",
        "widget_feedback_attempts_ip": "120/min",
        "integration_feedback_attempts_session": "60/min",
        "widget_feedback_session": "30/min",
        "widget_feedback_ip": "60/min",
        "integration_feedback_session": "30/min",
        "integration_exchange_credential": "60/hour",
        "integration_exchange_ip": "120/hour",
        "integration_messages_session": "10/min",
        "integration_messages_identity": "20/min",
        "integration_messages_assistant": "300/hour",
        "integration_messages_read": "120/min",
        "integration_conversations_session": "10/hour",
        "integration_conversations_identity": "30/day",
        "integration_message_attempts_session": "60/min",
        "integration_message_attempts_ip": "180/min",
        "widget_sessions": "20/hour",
        "widget_sessions_assistant": "300/hour",
        "widget_messages_session": "6/minute",
        "widget_messages_ip": "30/minute",
        "widget_messages_assistant": "300/hour",
        "widget_messages_read": "120/minute",
    }
    assert UserRateThrottle.scope != ConversationMessageThrottle.scope
    assert TokenView.throttle_scope == "auth"
