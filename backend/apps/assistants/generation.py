"""Synchronous generation for an already authorized Assistant; no database access.

Receiving an Assistant is not authorization. Callers must obtain it through trusted
tenant-scoped/authenticated context and load its runtime fields before calling.
"""

import logging
import math
from dataclasses import dataclass
from json import JSONDecodeError

import openai
from django.conf import settings

from .models import Assistant

logger = logging.getLogger(__name__)


class GenerationError(Exception):
    """Permanent configuration, state, provider, or response failure."""


class TransientGenerationError(GenerationError):
    """Transient provider failure; the caller decides whether to retry."""


@dataclass(frozen=True)
class GenerationUsage:
    input_tokens: int
    output_tokens: int
    total_tokens: int


@dataclass(frozen=True)
class GenerationResult:
    text: str
    model: str
    usage: GenerationUsage | None


def _provider_failure(assistant_id, code, error, *, transient=False):
    logger.warning(
        "Generation provider failure",
        extra={
            "assistant_id": assistant_id,
            "generation_error_code": code,
            "provider_exception_class": type(error).__name__,
            "status_code": getattr(error, "status_code", None),
        },
    )
    error_type = TransientGenerationError if transient else GenerationError
    return error_type(code)


def _result(response, assistant_id):
    status = getattr(response, "status", None)
    if status == "incomplete":
        raise GenerationError("generation_incomplete")
    if status != "completed":
        raise GenerationError("generation_invalid_response")
    # The SDK property can encounter malformed output content. Keep this scope
    # narrow rather than converting arbitrary application/programmer failures.
    try:
        text = response.output_text
    except (AttributeError, TypeError):
        raise GenerationError("generation_invalid_response") from None
    model = getattr(response, "model", None)
    if (
        not isinstance(text, str)
        or not text.strip()
        or not isinstance(model, str)
        or not model.strip()
    ):
        raise GenerationError("generation_invalid_response")
    raw_usage = getattr(response, "usage", None)
    usage = None
    if raw_usage is not None:
        counters = [
            getattr(raw_usage, field, None)
            for field in ("input_tokens", "output_tokens", "total_tokens")
        ]
        if all(type(value) is int and value >= 0 for value in counters):
            usage = GenerationUsage(*counters)
        else:
            logger.warning(
                "Generation usage metadata invalid",
                extra={"assistant_id": assistant_id},
            )
    return GenerationResult(text=text, model=model, usage=usage)


def generate_text(
    *,
    assistant: Assistant,
    input: str,
    temperature=None,
    max_output_tokens=None,
    platform_instructions: str | None = None,
    platform_reminder: str | None = None,
) -> GenerationResult:
    """Generate text without persistence, retrieval, retries, or authorization.

    The caller supplies an authorized Assistant with loaded runtime fields.
    Valid input and nonblank system prompts are passed literally to the provider.
    """
    if not isinstance(assistant, Assistant):
        raise ValueError("assistant must be an Assistant instance")
    if {"is_active", "system_prompt"} & assistant.get_deferred_fields():
        raise ValueError("Assistant runtime fields must already be loaded")
    if not isinstance(input, str) or not input.strip():
        raise ValueError("input must be a nonblank string")
    if platform_instructions is not None and not isinstance(platform_instructions, str):
        raise ValueError("platform_instructions must be a string or None")
    if platform_reminder is not None and not isinstance(platform_reminder, str):
        raise ValueError("platform_reminder must be a string or None")
    if temperature is not None and (
        type(temperature) not in (int, float) or not 0 <= temperature <= 2
    ):
        raise ValueError("temperature must be a finite number between 0 and 2")
    if assistant.is_active is False:
        raise GenerationError("generation_assistant_inactive")

    model = getattr(settings, "CLARUS_GENERATION_MODEL", None)
    timeout = getattr(settings, "CLARUS_GENERATION_TIMEOUT", None)
    ceiling = getattr(settings, "CLARUS_GENERATION_MAX_OUTPUT_TOKENS", None)
    if (
        not isinstance(model, str)
        or not model.strip()
        or type(timeout) not in (int, float)
        or not 0 < timeout < math.inf
        or type(ceiling) is not int
        or ceiling < 1
    ):
        raise GenerationError("generation_invalid_configuration")
    if max_output_tokens is None:
        max_output_tokens = ceiling
    elif type(max_output_tokens) is not int or not 1 <= max_output_tokens <= ceiling:
        raise ValueError("max_output_tokens must be an integer within the ceiling")
    key = getattr(settings, "OPENAI_API_KEY", None)
    if not isinstance(key, str) or not key.strip():
        raise GenerationError("generation_not_configured")

    params = {
        "model": model,
        "input": input,
        "max_output_tokens": max_output_tokens,
        "store": False,
    }
    instructions = []
    if model == "gpt-6-luna":
        # Internal compatibility choice: preserve optional temperature support.
        params["reasoning"] = {"effort": "none"}
    if platform_instructions is not None and platform_instructions.strip():
        instructions.append(platform_instructions)
    if assistant.system_prompt.strip():
        instructions.append(assistant.system_prompt)
    if platform_reminder is not None and platform_reminder.strip():
        instructions.append(platform_reminder)
    if instructions:
        params["instructions"] = "\n\n".join(instructions)
    if temperature is not None:
        params["temperature"] = temperature
    assistant_id = assistant.__dict__.get("id")
    try:
        with openai.OpenAI(
            api_key=key.strip(), timeout=timeout, max_retries=0
        ) as client:
            response = client.responses.create(**params)
    except openai.APITimeoutError as error:
        raise _provider_failure(
            assistant_id, "generation_timeout", error, transient=True
        ) from None
    except openai.APIConnectionError as error:
        raise _provider_failure(
            assistant_id, "generation_provider_unavailable", error, transient=True
        ) from None
    except openai.APIStatusError as error:
        status = error.status_code
        transient = status in (408, 409, 429) or 500 <= status < 600
        if transient:
            code = "generation_provider_unavailable"
        elif status in (401, 403):
            code = "generation_provider_auth"
        elif 400 <= status < 500:
            code = "generation_provider_rejected"
        else:
            code = "generation_provider_error"
        raise _provider_failure(
            assistant_id, code, error, transient=transient
        ) from None
    except (openai.APIResponseValidationError, JSONDecodeError) as error:
        raise _provider_failure(
            assistant_id, "generation_invalid_response", error
        ) from None
    except openai.OpenAIError as error:
        raise _provider_failure(
            assistant_id, "generation_provider_error", error
        ) from None
    try:
        return _result(response, assistant_id)
    except GenerationError as error:
        logger.warning(
            "Generation response unusable",
            extra={"assistant_id": assistant_id, "generation_error_code": str(error)},
        )
        raise
