import runpy
from json import JSONDecodeError
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx2
import openai
import pytest
from apps.documents import embeddings
from django.core.exceptions import ImproperlyConfigured

from .test_deploy_runtime import RUNTIME_ENV


def response(count, dimensions=1536):
    return SimpleNamespace(
        data=[
            SimpleNamespace(index=index, embedding=[float(index + 1)] * dimensions)
            for index in reversed(range(count))
        ]
    )


@pytest.fixture
def provider(monkeypatch, settings):
    settings.OPENAI_API_KEY = "  fake-key  "
    factory = MagicMock()
    client = factory.return_value.__enter__.return_value
    client.embeddings.create.side_effect = lambda **kw: response(len(kw["input"]))
    monkeypatch.setattr(embeddings.openai, "OpenAI", factory)
    return factory, client


def test_batches_order_and_configuration(provider, settings):
    factory, client = provider
    texts = [str(index) for index in range(250)]
    vectors = embeddings.embed_texts(texts)
    assert len(vectors) == 250
    assert [vectors[index][0] for index in (0, 95, 96, 191, 192, 249)] == [
        1,
        96,
        1,
        96,
        1,
        58,
    ]
    factory.assert_called_once_with(api_key="fake-key", timeout=30.0, max_retries=0)
    calls = client.embeddings.create.call_args_list
    assert [len(call.kwargs["input"]) for call in calls] == [96, 96, 58]
    assert [text for call in calls for text in call.kwargs["input"]] == texts
    assert all(call.kwargs["model"] == "text-embedding-3-small" for call in calls)
    assert all(call.kwargs["dimensions"] == 1536 for call in calls)
    assert all(call.kwargs["encoding_format"] == "float" for call in calls)


@pytest.mark.parametrize("key", ["", " \t"])
def test_missing_key_no_client(settings, key):
    settings.OPENAI_API_KEY = key
    with pytest.raises(embeddings.EmbeddingError, match="embedding_not_configured"):
        embeddings.embed_texts(["text"])


def test_empty_input():
    assert embeddings.embed_texts([]) == []


def test_guard(settings):
    settings.OPENAI_API_KEY = "fake-key"
    with pytest.raises(AssertionError, match="Real OpenAI clients"):
        embeddings.embed_texts(["text"])


@pytest.mark.parametrize(
    "error_type,status,transient",
    [
        (openai.APIConnectionError, None, True),
        (openai.APITimeoutError, None, True),
        (openai.APIStatusError, 408, True),
        (openai.ConflictError, 409, True),
        (openai.RateLimitError, 429, True),
        (openai.APIStatusError, 429, True),
        (openai.InternalServerError, 500, True),
        (openai.APIStatusError, 503, True),
        (openai.AuthenticationError, 401, False),
        (openai.PermissionDeniedError, 403, False),
        (openai.BadRequestError, 400, False),
        (openai.NotFoundError, 404, False),
        (openai.UnprocessableEntityError, 422, False),
        (openai.APIResponseValidationError, 200, False),
    ],
)
def test_error_mapping(provider, error_type, status, transient):
    _, client = provider
    request = httpx2.Request("POST", "https://api.openai.com/v1/embeddings")
    if status is None:
        error = error_type(request=request)
    elif error_type is openai.APIResponseValidationError:
        error = error_type(httpx2.Response(status, request=request), None)
    else:
        error = error_type(
            "private provider details",
            response=httpx2.Response(status, request=request),
            body=None,
        )
    client.embeddings.create.side_effect = error
    expected = (
        embeddings.TransientEmbeddingError if transient else embeddings.EmbeddingError
    )
    with pytest.raises(expected) as caught:
        embeddings.embed_texts(["text"])
    assert type(caught.value) is expected
    assert "private" not in str(caught.value)


@pytest.mark.parametrize(
    "malformation", ["count", "dimension", "duplicate", "index", "nan", "missing"]
)
def test_malformed_response(provider, malformation):
    _, client = provider
    result = response(2)
    if malformation == "count":
        result.data.pop()
    elif malformation == "dimension":
        result.data[0].embedding.pop()
    elif malformation == "duplicate":
        result.data[0].index = result.data[1].index
    elif malformation == "index":
        result.data[0].index = -1
    elif malformation == "nan":
        result.data[0].embedding[0] = float("nan")
    else:
        del result.data
    client.embeddings.create.side_effect = None
    client.embeddings.create.return_value = result
    with pytest.raises(embeddings.EmbeddingError, match="embedding_invalid_response"):
        embeddings.embed_texts(["one", "two"])


def test_unexpected_bug_is_not_transient(provider):
    _, client = provider
    client.embeddings.create.side_effect = RuntimeError("bug")
    with pytest.raises(RuntimeError, match="bug"):
        embeddings.embed_texts(["text"])


def test_invalid_json_response(provider):
    _, client = provider
    client.embeddings.create.side_effect = JSONDecodeError("invalid", "", 0)
    with pytest.raises(embeddings.EmbeddingError, match="embedding_invalid_response"):
        embeddings.embed_texts(["text"])


@pytest.mark.parametrize("key", [None, "", "   ", "  fake-key  "])
def test_production_key(monkeypatch, production_http_env, key):
    monkeypatch.setenv("CLARUS_INSTITUTION_AI_RATE", "100/hour")
    monkeypatch.setenv("CACHE_URL", RUNTIME_ENV["CACHE_URL"])
    monkeypatch.setenv("DJANGO_SECRET_KEY", "test-only")
    monkeypatch.setenv("MEDIA_ROOT", "/private/media")
    monkeypatch.setenv("CELERY_BROKER_URL", RUNTIME_ENV["CELERY_BROKER_URL"])
    monkeypatch.setenv("CLARUS_REDIS_CA_FILE", RUNTIME_ENV["CLARUS_REDIS_CA_FILE"])
    if key is None:
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    else:
        monkeypatch.setenv("OPENAI_API_KEY", key)
    if key and key.strip():
        assert (
            runpy.run_module("config.settings.production")["OPENAI_API_KEY"]
            == "fake-key"
        )
    else:
        with pytest.raises(ImproperlyConfigured, match="OPENAI_API_KEY"):
            runpy.run_module("config.settings.production")


def test_invalid_configuration(provider, settings):
    settings.CLARUS_EMBEDDING_BATCH_SIZE = 0
    with pytest.raises(
        embeddings.EmbeddingError, match="embedding_invalid_configuration"
    ):
        embeddings.embed_texts(["text"])
