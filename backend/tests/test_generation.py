import logging
from dataclasses import FrozenInstanceError
from json import JSONDecodeError
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx2
import openai
import pytest
from apps.assistants import generation
from apps.assistants.models import Assistant
from openai.types.responses import (
    Response,
    ResponseOutputMessage,
    ResponseOutputText,
    ResponseUsage,
)


def response(text="  Resposta Unicode: olá!\n", status="completed"):
    return Response.model_construct(
        id="resp_fake",
        status=status,
        model="gpt-6-luna-snapshot",
        output=[
            ResponseOutputMessage.model_construct(
                type="message",
                content=[
                    ResponseOutputText.model_construct(type="output_text", text=text)
                ],
            )
        ],
        usage=ResponseUsage.model_construct(
            input_tokens=10, output_tokens=20, total_tokens=35
        ),
    )


@pytest.fixture
def assistant():
    return Assistant(name="Test", system_prompt="  private-system-prompt\n line two  ")


@pytest.fixture
def provider(monkeypatch, settings):
    settings.OPENAI_API_KEY = "  fake-key  "
    factory = MagicMock()
    client = factory.return_value.__enter__.return_value
    client.responses.create.return_value = response()
    monkeypatch.setattr(generation.openai, "OpenAI", factory)
    return factory, client


def test_success(provider, assistant, settings, caplog):
    factory, client = provider
    assert settings.CLARUS_GENERATION_MODEL == "gpt-6-luna"
    with caplog.at_level(logging.INFO):
        result = generation.generate_text(
            assistant=assistant, input="  private-input olá\n"
        )
    factory.assert_called_once_with(
        api_key="fake-key", timeout=settings.CLARUS_GENERATION_TIMEOUT, max_retries=0
    )
    client.responses.create.assert_called_once_with(
        model="gpt-6-luna",
        reasoning={"effort": "none"},
        input="  private-input olá\n",
        max_output_tokens=1024,
        store=False,
        instructions=assistant.system_prompt,
    )
    client.chat.completions.create.assert_not_called()
    factory.return_value.__exit__.assert_called_once()
    assert result == generation.GenerationResult(
        "  Resposta Unicode: olá!\n",
        "gpt-6-luna-snapshot",
        generation.GenerationUsage(10, 20, 35),
    )
    assert "private" not in caplog.text
    assert result.text not in caplog.text
    for instance, field in [(result, "text"), (result.usage, "input_tokens")]:
        with pytest.raises(FrozenInstanceError):
            setattr(instance, field, None)


@pytest.mark.parametrize("prompt", ["", " \t\n"])
def test_blank_prompt_omitted(provider, assistant, prompt):
    assistant.system_prompt = prompt
    generation.generate_text(assistant=assistant, input="text")
    assert "instructions" not in provider[1].responses.create.call_args.kwargs


@pytest.mark.parametrize("platform", [None, "", " \t\n", "  Platform rules\n  "])
@pytest.mark.parametrize("prompt", ["", " \t\n", "  Literal assistant\n  "])
@pytest.mark.parametrize("reminder", [None, "", " \t\n", "  Final rules\n  "])
def test_platform_instruction_composition(
    provider, assistant, platform, prompt, reminder
):
    assistant.system_prompt = prompt
    generation.generate_text(
        assistant=assistant,
        input="text",
        platform_instructions=platform,
        platform_reminder=reminder,
    )
    expected_parts = [
        value for value in (platform, prompt, reminder) if value and value.strip()
    ]
    params = provider[1].responses.create.call_args.kwargs
    if expected_parts:
        assert params["instructions"] == "\n\n".join(expected_parts)
    else:
        assert "instructions" not in params


@pytest.mark.parametrize("platform", [False, 1, b"rules", ["rules"], {"rules": "text"}])
def test_invalid_platform_instructions(provider, assistant, platform):
    with pytest.raises(ValueError):
        generation.generate_text(
            assistant=assistant, input="text", platform_instructions=platform
        )
    provider[0].assert_not_called()


@pytest.mark.parametrize("reminder", [False, 1, b"rules", ["rules"], {"rules": "text"}])
def test_invalid_platform_reminder(provider, assistant, reminder):
    with pytest.raises(ValueError):
        generation.generate_text(
            assistant=assistant, input="text", platform_reminder=reminder
        )
    provider[0].assert_not_called()


def test_three_instruction_layers(provider, assistant):
    assistant.system_prompt = "ASSISTANT"
    generation.generate_text(
        assistant=assistant,
        input="text",
        platform_instructions="PLATFORM",
        platform_reminder="FINAL",
    )
    assert (
        provider[1].responses.create.call_args.kwargs["instructions"]
        == "PLATFORM\n\nASSISTANT\n\nFINAL"
    )


def test_inactive(provider, assistant):
    assistant.is_active = False
    with pytest.raises(
        generation.GenerationError, match="^generation_assistant_inactive$"
    ):
        generation.generate_text(assistant=assistant, input="text")
    provider[0].assert_not_called()


@pytest.mark.parametrize("value", [None, 1, True, "1", object()])
def test_invalid_assistant(provider, value):
    with pytest.raises(ValueError):
        generation.generate_text(assistant=value, input="text")
    provider[0].assert_not_called()


@pytest.mark.parametrize("field", ["is_active", "system_prompt"])
def test_deferred_fields_never_query(provider, assistant, field):
    del assistant.__dict__[field]
    with pytest.raises(ValueError, match="already be loaded"):
        generation.generate_text(assistant=assistant, input="text")
    provider[0].assert_not_called()


@pytest.mark.parametrize("value", ["", " \n\t", None, True, 12, b"text"])
def test_invalid_input(provider, assistant, value):
    with pytest.raises(ValueError):
        generation.generate_text(assistant=assistant, input=value)
    provider[0].assert_not_called()


@pytest.mark.parametrize("value", [0, 0.2, 1, 2, None])
def test_temperature(provider, assistant, value):
    generation.generate_text(assistant=assistant, input="text", temperature=value)
    params = provider[1].responses.create.call_args.kwargs
    assert params["reasoning"] == {"effort": "none"}
    assert params["model"] == "gpt-6-luna"
    if value is None:
        assert "temperature" not in params
    else:
        assert params["temperature"] == value


@pytest.mark.parametrize(
    "value", [-0.1, 2.1, float("nan"), float("inf"), -float("inf"), True, "0.5"]
)
def test_invalid_temperature(provider, assistant, value):
    with pytest.raises(ValueError):
        generation.generate_text(assistant=assistant, input="text", temperature=value)
    provider[0].assert_not_called()


@pytest.mark.parametrize("value,expected", [(None, 32), (1, 1), (32, 32)])
def test_output_limit(provider, assistant, settings, value, expected):
    settings.CLARUS_GENERATION_MAX_OUTPUT_TOKENS = 32
    generation.generate_text(assistant=assistant, input="text", max_output_tokens=value)
    assert (
        provider[1].responses.create.call_args.kwargs["max_output_tokens"] == expected
    )


@pytest.mark.parametrize("value", [0, -1, 1025, True, 1.0, "10"])
def test_invalid_output_limit(provider, assistant, value):
    with pytest.raises(ValueError):
        generation.generate_text(
            assistant=assistant, input="text", max_output_tokens=value
        )
    provider[0].assert_not_called()


@pytest.mark.parametrize("key", [None, "", " \t"])
def test_missing_key(provider, assistant, settings, key):
    settings.OPENAI_API_KEY = key
    with pytest.raises(generation.GenerationError, match="^generation_not_configured$"):
        generation.generate_text(assistant=assistant, input="text")
    provider[0].assert_not_called()


@pytest.mark.parametrize(
    "name,value",
    [
        ("MODEL", ""),
        ("MODEL", " \n"),
        ("MODEL", None),
        ("MODEL", 1),
        ("TIMEOUT", 0),
        ("TIMEOUT", -1),
        ("TIMEOUT", True),
        ("TIMEOUT", "60"),
        ("TIMEOUT", None),
        ("TIMEOUT", float("nan")),
        ("TIMEOUT", float("inf")),
        ("MAX_OUTPUT_TOKENS", 0),
        ("MAX_OUTPUT_TOKENS", -1),
        ("MAX_OUTPUT_TOKENS", True),
        ("MAX_OUTPUT_TOKENS", 1.0),
        ("MAX_OUTPUT_TOKENS", "1024"),
        ("MAX_OUTPUT_TOKENS", None),
    ],
)
def test_invalid_configuration(provider, assistant, settings, name, value):
    setattr(settings, "CLARUS_GENERATION_" + name, value)
    with pytest.raises(
        generation.GenerationError, match="^generation_invalid_configuration$"
    ):
        generation.generate_text(assistant=assistant, input="text")
    provider[0].assert_not_called()


@pytest.mark.parametrize(
    "status",
    ["incomplete", "failed", "in_progress", "queued", "cancelled", None, "unknown"],
)
def test_response_status(provider, assistant, status):
    provider[1].responses.create.return_value = response(
        text="partial text", status=status
    )
    code = (
        "generation_incomplete"
        if status == "incomplete"
        else "generation_invalid_response"
    )
    with pytest.raises(generation.GenerationError, match=f"^{code}$"):
        generation.generate_text(assistant=assistant, input="text")


@pytest.mark.parametrize("text", ["", " \n", None, 42])
def test_invalid_sdk_output(provider, assistant, text):
    provider[1].responses.create.return_value = response(text=text)
    with pytest.raises(
        generation.GenerationError, match="^generation_invalid_response$"
    ):
        generation.generate_text(assistant=assistant, input="text")


@pytest.mark.parametrize(
    "field,value",
    [
        ("output_text", None),
        ("output_text", 42),
        ("model", None),
        ("model", ""),
        ("model", "  "),
        ("model", 42),
    ],
)
def test_invalid_metadata(provider, assistant, field, value):
    fake = SimpleNamespace(status="completed", output_text="text", model="model")
    setattr(fake, field, value)
    provider[1].responses.create.return_value = fake
    with pytest.raises(
        generation.GenerationError, match="^generation_invalid_response$"
    ):
        generation.generate_text(assistant=assistant, input="text")


@pytest.mark.parametrize("field", ["output_text", "model", "status"])
def test_missing_response_fields(provider, assistant, field):
    fake = SimpleNamespace(status="completed", output_text="text", model="model")
    delattr(fake, field)
    provider[1].responses.create.return_value = fake
    with pytest.raises(
        generation.GenerationError, match="^generation_invalid_response$"
    ):
        generation.generate_text(assistant=assistant, input="text")


@pytest.mark.parametrize("missing", [False, True])
def test_absent_usage(provider, assistant, missing):
    fake = response()
    if missing:
        del fake.usage
    else:
        fake.usage = None
    provider[1].responses.create.return_value = fake
    assert generation.generate_text(assistant=assistant, input="text").usage is None


@pytest.mark.parametrize("field", ["input_tokens", "output_tokens", "total_tokens"])
@pytest.mark.parametrize("value", [-1, True, 1.0, "private-usage", None])
def test_malformed_usage(provider, assistant, caplog, field, value):
    fake = response()
    setattr(fake.usage, field, value)
    provider[1].responses.create.return_value = fake
    result = generation.generate_text(assistant=assistant, input="private-input")
    assert result.text == fake.output_text
    assert result.usage is None
    assert "Generation usage metadata invalid" in caplog.text
    assert all(record.levelno == logging.WARNING for record in caplog.records)
    assert "private" not in repr([record.__dict__ for record in caplog.records])


@pytest.mark.parametrize(
    "error_type,status,code,transient",
    [
        (openai.APITimeoutError, None, "generation_timeout", True),
        (openai.APIConnectionError, None, "generation_provider_unavailable", True),
        *[
            (openai.APIStatusError, status, "generation_provider_unavailable", True)
            for status in (408, 409, 429, 500, 503)
        ],
        *[
            (openai.APIStatusError, status, "generation_provider_auth", False)
            for status in (401, 403)
        ],
        *[
            (openai.APIStatusError, status, "generation_provider_rejected", False)
            for status in (400, 404, 422)
        ],
        (openai.APIResponseValidationError, 200, "generation_invalid_response", False),
        (openai.OpenAIError, None, "generation_provider_error", False),
        (JSONDecodeError, None, "generation_invalid_response", False),
    ],
)
def test_provider_errors(
    provider, assistant, caplog, error_type, status, code, transient
):
    request = httpx2.Request("POST", "https://api.openai.com/v1/responses")
    secret = "private-provider-message"
    if error_type is openai.OpenAIError:
        error = error_type(secret)
    elif error_type is JSONDecodeError:
        error = error_type(secret, secret, 0)
    elif status is None:
        error = error_type(request=request)
        error.args = (secret,)
    elif error_type is openai.APIResponseValidationError:
        error = error_type(
            httpx2.Response(status, request=request), {"secret": secret}, message=secret
        )
    else:
        error = error_type(
            secret,
            response=httpx2.Response(status, request=request),
            body={"secret": secret},
        )
    provider[1].responses.create.side_effect = error
    expected = (
        generation.TransientGenerationError if transient else generation.GenerationError
    )
    with pytest.raises(expected) as caught:
        generation.generate_text(
            assistant=assistant, input="private-input", temperature=0.5
        )
    assert type(caught.value) is expected
    assert str(caught.value) == code
    assert caught.value.__suppress_context__
    assert caught.value.__cause__ is None
    assert "private" not in repr([record.__dict__ for record in caplog.records])
    assert "fake-key" not in caplog.text
    assert len(caplog.records) == 1
    assert caplog.records[0].generation_error_code == code
    assert caplog.records[0].provider_exception_class == error_type.__name__
    assert caplog.records[0].levelno == logging.WARNING
    provider[1].responses.create.assert_called_once()


def test_unexpected_bug(provider, assistant):
    bug = RuntimeError("bug")
    provider[1].responses.create.side_effect = bug
    with pytest.raises(RuntimeError) as caught:
        generation.generate_text(assistant=assistant, input="text")
    assert caught.value is bug


def test_offline_guard(assistant, settings):
    settings.OPENAI_API_KEY = "fake-key"
    with pytest.raises(AssertionError, match="Real OpenAI clients are forbidden"):
        generation.generate_text(assistant=assistant, input="text")


@pytest.mark.parametrize(
    "keyword", ["tools", "reasoning", "reasoning_effort", "reasoning_mode", "model"]
)
def test_unknown_keyword(provider, assistant, keyword):
    with pytest.raises(TypeError):
        generation.generate_text(
            assistant=assistant, input="text", **{keyword: "value"}
        )
    provider[0].assert_not_called()
