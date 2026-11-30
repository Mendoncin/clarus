"""Phase C: final-line privacy, usage, real domain persistence and three channels."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import httpx2
import openai
import pytest
from apps.assistants import generation
from apps.conversations import turns
from apps.conversations.models import Message
from apps.documents import embeddings, rag
from config.observability import events
from config.observability.operations import Stages
from django.db import DatabaseError, IntegrityError

from .test_generation import response as generation_response
from .test_integrations import create_conversation, messages, session_client
from .test_integrations import env as integration_env_fixture
from .test_widget import authorize, create_session, url

integration_env = integration_env_fixture
MARKER = "PRIVATE_MARKER_bk022"


@pytest.fixture
def fake_provider(monkeypatch, settings):
    settings.OPENAI_API_KEY = "fake-bk022-only"
    factory = MagicMock()
    client = factory.return_value.__enter__.return_value
    monkeypatch.setattr(openai, "OpenAI", factory)
    client.responses.create.return_value = generation_response(text=MARKER)
    return client


@pytest.mark.parametrize(
    "state", ["reported", "not_returned", "invalid", "unknown", "incomplete"]
)
def test_F01_F05_F07_usage(state, fake_provider, observed_events):
    response = fake_provider.responses.create.return_value
    if state == "not_returned":
        response.usage = None
    elif state == "invalid":
        response.usage.input_tokens = True
    elif state == "unknown":
        fake_provider.responses.create.side_effect = openai.APITimeoutError(
            request=httpx2.Request("POST", "https://fake.invalid")
        )
    elif state == "incomplete":
        response.status = "incomplete"
    assistant = generation.Assistant(name="Synthetic", system_prompt=MARKER)
    if state in {"unknown", "incomplete"}:
        with pytest.raises(generation.GenerationError):
            generation.generate_text(assistant=assistant, input=MARKER)
    else:
        generation.generate_text(assistant=assistant, input=MARKER)
    rows = [row for row in observed_events() if row["event"] == "provider.call"]
    assert len(rows) == 1
    row = rows[0]
    assert row["usage_status"] == ("reported" if state == "incomplete" else state)
    if state in {"reported", "incomplete"}:
        assert (row["input_tokens"], row["output_tokens"], row["total_tokens"]) == (
            10,
            20,
            35,
        )
    else:
        assert not any(field.endswith("tokens") for field in row)
    if state == "incomplete":
        assert row["error_category"] == "incomplete" and row["outcome"] == "failure"
    assert MARKER not in json.dumps(rows)


@pytest.mark.parametrize(
    "kind,status,expected",
    [
        ("timeout", None, "timeout"),
        ("connection", None, "connection"),
        ("status", 429, "rate_limited"),
        ("status", 503, "server_error"),
        ("status", 401, "auth"),
        ("status", 400, "rejected"),
        ("invalid", None, "invalid_response"),
    ],
)
def test_F06_provider_categories(
    kind, status, expected, fake_provider, observed_events
):
    request = httpx2.Request("POST", "https://fake.invalid")
    if kind == "timeout":
        error = openai.APITimeoutError(request=request)
    elif kind == "connection":
        error = openai.APIConnectionError(request=request)
    elif kind == "invalid":
        error = openai.APIResponseValidationError(
            httpx2.Response(200, request=request), {"content": MARKER}, message=MARKER
        )
    else:
        error = openai.APIStatusError(
            MARKER,
            response=httpx2.Response(status, request=request),
            body={"secret": MARKER},
        )
    fake_provider.embeddings.create.side_effect = error
    with pytest.raises(embeddings.EmbeddingError):
        embeddings.embed_texts([MARKER])
    row = [row for row in observed_events() if row["event"] == "provider.call"][-1]
    assert row["error_category"] == expected
    assert row["usage_status"] == "unknown"
    assert "total_tokens" not in row
    assert MARKER not in json.dumps(row)


def test_F08_embeddings_each_batch_own_usage(fake_provider, settings, observed_events):
    settings.CLARUS_EMBEDDING_BATCH_SIZE = 1

    def result(**kwargs):
        return SimpleNamespace(
            data=[SimpleNamespace(index=0, embedding=[1.0] * 1536)],
            usage=SimpleNamespace(prompt_tokens=7, total_tokens=7),
            _request_id="req_fake",
        )

    fake_provider.embeddings.create.side_effect = result
    embeddings.embed_texts([MARKER, MARKER])
    rows = [row for row in observed_events() if row["event"] == "provider.call"]
    assert len(rows) == 2
    assert len({row["call_id"] for row in rows}) == 2
    assert sum(row["total_tokens"] for row in rows) == 14
    assert all(row["provider_request_id"] == "req_fake" for row in rows)


@pytest.fixture
def flow(request, integration_env, monkeypatch):
    env = integration_env
    monkeypatch.setattr(turns, "answer_question", rag.answer_question)
    channel = request.param
    if channel == "chat":
        conversation = turns.start_conversation(
            user=env.user, assistant_id=env.assistant.pk
        )
        client = env.admin
        endpoint = f"/api/conversations/{conversation.public_id}/messages/"
    elif channel == "widget":
        env.assistant.widget_enabled = True
        env.assistant.save()
        token = create_session(env)
        authorize(env, token)
        client, endpoint = env.client, url(env.assistant)
    else:
        client, _ = session_client(env, identity=MARKER)
        endpoint = messages(create_conversation(client))
    return env, channel, client, endpoint


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("flow", ["chat", "widget", "integration"], indirect=True)
@pytest.mark.parametrize(
    "scenario",
    [
        "answered",
        "no_candidates",
        "below_threshold",
        "context_budget",
        "invalid_score",
        "embedding",
        "sql",
        "generation",
        "persistence",
        "cache",
    ],
)
def test_G01_G06_H01_H05_all_channels(
    flow, scenario, fake_provider, monkeypatch, observed_events
):
    env, channel, client, endpoint = flow
    chunk = SimpleNamespace(
        pk=11,
        document_id=21,
        score=0.8,
        text=MARKER,
        document=SimpleNamespace(name=MARKER),
    )
    search = Mock(return_value=[chunk])
    monkeypatch.setattr(rag, "search_chunks", search)
    expected = scenario
    if scenario == "cache":
        from redis.exceptions import ConnectionError as RedisConnectionError

        monkeypatch.setattr(
            turns,
            "enforce_institution_ai_limit",
            Mock(side_effect=RedisConnectionError(MARKER)),
        )
        expected = "dependency_unavailable"
    elif scenario == "no_candidates":
        search.return_value = []
    elif scenario == "below_threshold":
        chunk.score = 0.1
    elif scenario == "context_budget":
        chunk.text = MARKER * 1000
    elif scenario == "invalid_score":
        chunk.score = float("nan")
    elif scenario == "embedding":
        search.side_effect = embeddings.TransientEmbeddingError(MARKER)
        expected = "retrieval_failed"
    elif scenario == "sql":
        search.side_effect = DatabaseError(MARKER)
        expected = "retrieval_failed"
    elif scenario == "generation":
        fake_provider.responses.create.side_effect = openai.APITimeoutError(
            request=httpx2.Request("POST", "https://fake.invalid")
        )
        expected = "generation_unavailable"
    elif scenario == "persistence":
        original = Message.objects.create

        def create(**kwargs):
            if kwargs["role"] == Message.Role.ASSISTANT:
                raise IntegrityError(MARKER)
            return original(**kwargs)

        monkeypatch.setattr(Message.objects, "create", create)
        expected = "persistence_failed"
    client.raise_request_exception = False
    forged_id = events.new_id()
    response = client.post(
        endpoint,
        {"content": MARKER},
        format="json",
        HTTP_X_REQUEST_ID=forged_id,
        HTTP_X_INSTITUTION_ID="999999",
        HTTP_X_PRIVATE=MARKER,
    )
    request_id = response["X-Request-ID"]
    assert request_id != forged_id
    rows = [row for row in observed_events() if row.get("request_id") == request_id]
    terminal = [row for row in rows if row["event"] == "rag.turn"]
    assert len(terminal) == 1
    row = terminal[0]
    assert row["channel"] == channel
    assert row["institution_id"] == env.institution.pk
    assert row["outcome"] == expected
    if scenario in {"no_candidates", "below_threshold", "context_budget"}:
        assert row["level"] == "INFO" and row["usage_status"] == "not_called"
        fake_provider.responses.create.assert_not_called()
    elif scenario == "invalid_score":
        assert row["level"] == "WARNING"
    if scenario == "cache":
        assert row["failed_stage"] == "throttle"
        assert row["level"] == "ERROR"
        assert not Message.objects.exists()
        fake_provider.responses.create.assert_not_called()
    if scenario == "persistence":
        assert row["failed_stage"] == "persistence"
        assert Message.objects.filter(role="user").exists()
        assert not Message.objects.filter(role="assistant").exists()
    assert MARKER not in json.dumps(rows)
    assert events.context() == {}


def test_G07_deterministic_stage_clock(monkeypatch):
    values = iter([10.0, 10.1, 10.35, 10.5])
    monkeypatch.setattr(
        "config.observability.operations.time.monotonic", lambda: next(values)
    )
    stages = Stages()
    with stages.stage("embed"):
        pass
    fields = stages.fields()
    assert fields["duration_ms"] == 500
    assert fields["stage_durations_ms"] == {"embed": 250}
