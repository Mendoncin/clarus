from unittest.mock import Mock

import pytest
from apps.conversations import turns
from apps.conversations.models import Message
from apps.widget.throttling import (
    WidgetMessageAssistantThrottle,
    WidgetMessageIPThrottle,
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
    ]:
        assert cls().get_rate() == expected
