"""OpenAI provider boundary. Celery, not the SDK, owns retries."""

import math
from json import JSONDecodeError

import openai
from config.observability.providers import ProviderCall
from django.conf import settings


class EmbeddingError(Exception):
    """Permanent provider, configuration, or response failure."""


class TransientEmbeddingError(EmbeddingError):
    """Retryable connection, timeout, rate-limit, or server failure."""


def _vectors(response, count):
    try:
        data = response.data
        if len(data) != count:
            raise ValueError
        ordered = [None] * count
        for item in data:
            index = item.index
            if type(index) is not int or not 0 <= index < count:
                raise ValueError
            if ordered[index] is not None:
                raise ValueError
            vector = item.embedding
            if len(vector) != settings.CLARUS_EMBEDDING_DIMENSIONS:
                raise ValueError
            if any(
                type(value) not in (int, float) or not math.isfinite(value)
                for value in vector
            ):
                raise ValueError
            ordered[index] = [float(value) for value in vector]
        return ordered
    except (AttributeError, TypeError, ValueError, OverflowError):
        raise EmbeddingError("embedding_invalid_response") from None


def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    key = settings.OPENAI_API_KEY.strip()
    if not key:
        raise EmbeddingError("embedding_not_configured")
    batch_size = settings.CLARUS_EMBEDDING_BATCH_SIZE
    if (
        type(batch_size) is not int
        or batch_size < 1
        or settings.CLARUS_EMBEDDING_DIMENSIONS != 1536
        or not isinstance(settings.CLARUS_EMBEDDING_MODEL, str)
        or not settings.CLARUS_EMBEDDING_MODEL.strip()
    ):
        raise EmbeddingError("embedding_invalid_configuration")
    if any(not isinstance(text, str) or not text.strip() for text in texts):
        raise EmbeddingError("embedding_invalid_input")
    vectors = []
    try:
        with openai.OpenAI(api_key=key, timeout=30.0, max_retries=0) as client:
            for offset in range(0, len(texts), batch_size):
                batch = texts[offset : offset + batch_size]
                with ProviderCall(
                    "embedding", settings.CLARUS_EMBEDDING_MODEL
                ) as observation:
                    response = client.embeddings.create(
                        input=batch,
                        model=settings.CLARUS_EMBEDDING_MODEL,
                        dimensions=settings.CLARUS_EMBEDDING_DIMENSIONS,
                        encoding_format="float",
                    )
                    observation.response = response
                    vectors.extend(_vectors(response, len(batch)))
    except (openai.APIConnectionError, openai.RateLimitError):
        raise TransientEmbeddingError("embedding_provider_unavailable") from None
    except openai.APIStatusError as error:
        if error.status_code in (408, 409, 429) or 500 <= error.status_code < 600:
            raise TransientEmbeddingError("embedding_provider_unavailable") from None
        raise EmbeddingError("embedding_provider_rejected") from None
    except openai.OpenAIError:
        raise EmbeddingError("embedding_provider_error") from None
    except JSONDecodeError:
        raise EmbeddingError("embedding_invalid_response") from None
    return vectors
