"""BK-021 F03: shared institutional admission and public/read abuse controls."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import Mock

import pytest
from apps.conversations import turns
from apps.conversations.models import Message, WidgetSession
from apps.integrations.throttling import MessageReadThrottle
from apps.widget.throttling import (
    WidgetSessionAssistantThrottle,
    WidgetSessionCreationThrottle,
)
from config.rates import positive_rate
from config.throttling import enforce_institution_ai_limit
from django.core.cache import cache
from django.core.cache.backends.locmem import LocMemCache
from django.core.exceptions import ImproperlyConfigured
from rest_framework.exceptions import Throttled
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from .test_documents_api import tenants as tenants_fixture
from .test_security_admin import startup
from .test_security_adversarial import channel
from .test_security_adversarial import world as world_fixture

tenants = tenants_fixture
world = world_fixture


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(SimpleRateThrottle, "timer", staticmethod(lambda: now[0]))
    return now


@pytest.mark.django_db
def test_shared_three_channels_assistants_tenants_no_provider_after_limit(
    world, settings, clock
):
    settings.CLARUS_INSTITUTION_AI_RATE = "3/hour"
    admitted = [
        channel(world, "chat"),
        channel(world, "widget", assistant_index=1),
        channel(world, "integration"),
    ]
    for api, url in admitted:
        result = api.post(url, {"content": "q"}, format="json")
        assert result.status_code == 201, result.data
    assert world.provider.responses.create.call_count == 3
    assert world.embeddings.call_count == 3
    messages = Message.objects.count()
    for api, url in [
        *admitted,
        channel(world, "widget"),
        channel(world, "widget", assistant_index=1),
    ]:
        result = api.post(url, {"content": "q"}, format="json")
        assert result.status_code == 429
        assert int(result["Retry-After"]) > 0
        assert "institution_ai" not in str(result.data)
    assert world.provider.responses.create.call_count == 3
    assert world.embeddings.call_count == 3
    assert Message.objects.count() == messages
    # Extra scope fields are ignored by Chat and rejected by the exact-field
    # public serializers. Neither behavior can select the foreign bucket.
    for index, (api, url) in enumerate(admitted):
        result = api.post(
            url, {"content": "q", "institution": world.b.institution.pk}, format="json"
        )
        assert result.status_code == (429 if index == 0 else 400)
    assert world.provider.responses.create.call_count == 3
    assert world.embeddings.call_count == 3
    # Another tenant has its own full window, including all three channels.
    for kind in ("chat", "widget", "integration"):
        api, url = channel(world, kind, tenant=world.b)
        assert api.post(url, {"content": "q"}, format="json").status_code == 201
    assert world.provider.responses.create.call_count == 6
    assert world.embeddings.call_count == 6
    clock[0] += 3600
    api, url = admitted[0]
    assert api.post(url, {"content": "q"}, format="json").status_code == 201
    assert world.provider.responses.create.call_count == 7


@pytest.mark.django_db
def test_user_and_session_multiplication_cannot_reset_quota(world, settings):
    settings.CLARUS_INSTITUTION_AI_RATE = "1/hour"
    api, url = channel(world, "chat")
    assert api.post(url, {"content": "q"}, format="json").status_code == 201
    conversation = turns.start_conversation(
        user=world.a.admin, assistant_id=world.a.assistants[1].pk
    )
    assert (
        world.a.api.post(
            f"/api/conversations/{conversation.public_id}/messages/",
            {"content": "q"},
            format="json",
        ).status_code
        == 429
    )
    for kind in ("widget", "widget", "integration", "integration"):
        other, target = channel(world, kind, identity=f"identity-{kind}")
        assert other.post(target, {"content": "q"}, format="json").status_code == 429
    assert world.provider.responses.create.call_count == 1
    assert world.embeddings.call_count == 1


@pytest.mark.parametrize(
    "value",
    [
        "",
        "0/hour",
        "-1/hour",
        "1/week",
        "1",
        "1.5/hour",
        1,
        1.0,
        True,
        " 1/hour",
        "1/hour ",
    ],
)
def test_invalid_rate_values(value, settings):
    settings.CLARUS_INSTITUTION_AI_RATE = value
    with pytest.raises(ImproperlyConfigured, match="CLARUS_INSTITUTION_AI_RATE"):
        enforce_institution_ai_limit(1)


@pytest.mark.parametrize("value", ["1/second", "2/minute", "3/hour", "4/day"])
def test_rate_units(value):
    assert positive_rate(value, name="synthetic") == value


def test_local_absence_and_production_fail_closed(settings):
    settings.CLARUS_INSTITUTION_AI_RATE = None
    settings.CLARUS_INSTITUTION_AI_REQUIRED = False
    enforce_institution_ai_limit(1)
    settings.CLARUS_INSTITUTION_AI_REQUIRED = True
    with pytest.raises(ImproperlyConfigured):
        enforce_institution_ai_limit(1)


@pytest.mark.parametrize("value", [None, "", "0/hour", "invalid"])
def test_production_requires_explicit_positive_quota(value):
    result = startup("wsgi", CLARUS_INSTITUTION_AI_RATE=value)
    assert result.returncode != 0
    assert "CLARUS_INSTITUTION_AI_RATE" in result.stderr


@pytest.mark.parametrize("value", [None, True, -1, 0, "1"])
def test_institution_bucket_identity_rejects_untrusted_types(value):
    with pytest.raises(ValueError):
        enforce_institution_ai_limit(value)


def test_concurrent_cache_history_admission_is_approximate(settings, monkeypatch):
    settings.CLARUS_INSTITUTION_AI_RATE = "1/hour"
    original = LocMemCache.get
    barrier = Barrier(2)

    def snapshot(self, key, *args, **kwargs):
        value = original(self, key, *args, **kwargs)
        if key == "throttle_institution_ai_17":
            barrier.wait(timeout=10)
        return value

    monkeypatch.setattr(LocMemCache, "get", snapshot)
    provider = Mock()

    def admitted():
        enforce_institution_ai_limit(17)
        provider()

    with ThreadPoolExecutor(max_workers=2) as executor:
        list(executor.map(lambda _: admitted(), range(2)))
    # Deliberately demonstrate the real read/modify/write race; no hard cap claim.
    assert provider.call_count == 2
    monkeypatch.setattr(LocMemCache, "get", original)
    with pytest.raises(Throttled):
        enforce_institution_ai_limit(17)


@pytest.mark.django_db
def test_cache_failure_prevents_provider(world, settings, monkeypatch):
    settings.CLARUS_INSTITUTION_AI_RATE = "1/hour"
    api, url = channel(world, "chat")
    monkeypatch.setattr(
        cache, "get", Mock(side_effect=RuntimeError("synthetic cache outage"))
    )
    with pytest.raises(RuntimeError, match="synthetic cache outage"):
        api.post(url, {"content": "q"}, format="json")
    world.embeddings.assert_not_called()
    world.provider.responses.create.assert_not_called()


@pytest.mark.django_db
def test_widget_session_assistant_bucket_survives_ip_rotation(
    world, monkeypatch, clock
):
    monkeypatch.setattr(WidgetSessionAssistantThrottle, "rate", "2/hour", raising=False)
    api = APIClient()

    def url(tenant, index=0):
        return f"/api/widget/{tenant.assistants[index].public_id}/sessions/"

    for ip in ("192.0.2.1", "192.0.2.2"):
        assert api.post(url(world.a), REMOTE_ADDR=ip).status_code == 201
    count = WidgetSession.objects.count()
    blocked = api.post(url(world.a), REMOTE_ADDR="192.0.2.3")
    assert blocked.status_code == 429 and int(blocked["Retry-After"]) > 0
    assert WidgetSession.objects.count() == count
    assert api.post(url(world.a, 1), REMOTE_ADDR="192.0.2.3").status_code == 201
    assert api.post(url(world.b), REMOTE_ADDR="192.0.2.3").status_code == 201
    clock[0] += 3600
    assert api.post(url(world.a), REMOTE_ADDR="192.0.2.4").status_code == 201


@pytest.mark.django_db
def test_widget_session_ip_limit_is_preserved(world, monkeypatch):
    monkeypatch.setattr(WidgetSessionCreationThrottle, "rate", "1/hour", raising=False)
    api = APIClient()
    first = f"/api/widget/{world.a.assistants[0].public_id}/sessions/"
    second = f"/api/widget/{world.b.assistants[0].public_id}/sessions/"
    assert api.post(first).status_code == 201
    assert api.post(second).status_code == 429
    assert api.post(second, REMOTE_ADDR="192.0.2.2").status_code == 201


@pytest.mark.django_db
def test_integration_conversation_reads_share_throttle_and_preserve_scope(
    world, monkeypatch, clock
):
    monkeypatch.setattr(MessageReadThrottle, "rate", "2/min", raising=False)
    api, messages = channel(world, "integration")
    detail = messages.removesuffix("messages/")
    listing = "/api/v2/integration/conversations/"
    assert api.get(listing).status_code == 200
    assert api.get(detail).status_code == 200
    blocked = api.head(detail)
    assert blocked.status_code == 429 and int(blocked["Retry-After"]) > 0
    assert api.get(messages).status_code == 429
    invalid = APIClient()
    invalid.credentials(HTTP_AUTHORIZATION="IntegrationSession invalid")
    assert invalid.get(detail).status_code == 401
    foreign, _ = channel(world, "integration", tenant=world.b)
    assert foreign.get(detail).status_code == 404
    different, _ = channel(world, "integration", identity="other")
    assert different.get(detail).status_code == 404
    clock[0] += 60
    assert api.get(detail).status_code == 200
    world.provider.responses.create.assert_not_called()
