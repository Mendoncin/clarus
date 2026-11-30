"""One observation per actual SDK create call, including response validation.

No raw-response hooks: compatible with BK-020 AccountedClient and simple fakes.
"""

import time
from json import JSONDecodeError

import openai

from .events import ERROR_CODES, elapsed, emit, exception_fields, new_id


def usage_fields(response, operation):
    if response is None:
        return {"usage_status": "unknown"}
    usage = getattr(response, "usage", None)
    if usage is None:
        return {"usage_status": "not_returned"}
    fields = (
        ("prompt_tokens", "total_tokens")
        if operation == "embedding"
        else ("input_tokens", "output_tokens", "total_tokens")
    )
    values = {field: getattr(usage, field, None) for field in fields}
    for detail, field, output in (
        ("input_tokens_details", "cached_tokens", "cached_tokens"),
        ("input_tokens_details", "cache_write_tokens", "cache_write_tokens"),
        ("output_tokens_details", "reasoning_tokens", "reasoning_tokens"),
    ):
        value = getattr(getattr(usage, detail, None), field, None)
        if value is not None:
            values[output] = value
    if any(
        type(value) is not int or not 0 <= value <= 2**63 - 1
        for value in values.values()
    ):
        return {"usage_status": "invalid"}
    return {"usage_status": "reported", **values}


def category(error):
    status = getattr(error, "status_code", None)
    if isinstance(error, openai.APITimeoutError) or status == 408:
        return "timeout"
    if isinstance(error, openai.APIConnectionError):
        return "connection"
    if status == 429:
        return "rate_limited"
    if status in (401, 403):
        return "auth"
    if type(status) is int and status >= 500:
        return "server_error"
    if isinstance(error, (openai.APIResponseValidationError, JSONDecodeError)):
        return "invalid_response"
    if type(status) is int and 400 <= status < 500:
        return "rejected"
    code = error.args[0] if error.args else None
    if type(code) is not str:
        return "unknown"
    if code == "generation_incomplete":
        return "incomplete"
    if code in {"generation_invalid_response", "embedding_invalid_response"}:
        return "invalid_response"
    return "unknown"


def public_code(error, operation):
    code = error.args[0] if error.args else None
    if type(code) is str and code in ERROR_CODES:
        return code
    kind = category(error)
    if operation == "generation":
        if getattr(error, "status_code", None) in (408, 409, 429):
            return "generation_provider_unavailable"
        return {
            "timeout": "generation_timeout",
            "connection": "generation_provider_unavailable",
            "rate_limited": "generation_provider_unavailable",
            "server_error": "generation_provider_unavailable",
            "auth": "generation_provider_auth",
            "rejected": "generation_provider_rejected",
            "invalid_response": "generation_invalid_response",
        }.get(kind, "generation_provider_error")
    return {
        "timeout": "embedding_provider_unavailable",
        "connection": "embedding_provider_unavailable",
        "rate_limited": "embedding_provider_unavailable",
        "server_error": "embedding_provider_unavailable",
        "auth": "embedding_provider_rejected",
        "rejected": "embedding_provider_rejected",
        "invalid_response": "embedding_invalid_response",
    }.get(kind, "embedding_provider_error")


class ProviderCall:
    def __init__(self, operation, model, *, logger=None, assistant_id=None):
        self.operation, self.model = operation, model
        self.logger, self.assistant_id = logger, assistant_id
        self.response = None

    def __enter__(self):
        self.start = time.monotonic()
        self.call_id = new_id()
        if self.operation == "generation":
            from .turns import note

            note(usage_status="unknown")
        return self

    def __exit__(self, error_type, error, tb):
        # Telemetry parsing and emission are also fail-open, not just logging I/O.
        try:
            usage = usage_fields(self.response, self.operation)
            code = public_code(error, self.operation) if error is not None else None
            fields = exception_fields(error) if error is not None else {}
            legacy = {}
            message = None
            if self.operation == "generation":
                legacy = {"assistant_id": self.assistant_id}
                if error is not None:
                    legacy.update(
                        generation_error_code=code,
                        provider_exception_class=type(error).__name__,
                        status_code=getattr(error, "status_code", None),
                    )
                    message = "Generation provider failure"
                elif usage["usage_status"] == "invalid":
                    message = "Generation usage metadata invalid"
            emit(
                "provider.call",
                component="provider",
                outcome="failure" if error is not None else "success",
                level="WARNING"
                if error is not None or usage["usage_status"] == "invalid"
                else "INFO",
                logger=self.logger,
                legacy_message=message,
                legacy_extra=legacy,
                operation=self.operation,
                model=self.model,
                assistant_id=self.assistant_id,
                call_id=self.call_id,
                duration_ms=elapsed(self.start),
                error_category=category(error) if error is not None else None,
                error_code=code,
                status_code=getattr(error, "status_code", None),
                provider_request_id=getattr(error, "request_id", None)
                if error is not None
                else getattr(self.response, "_request_id", None),
                **usage,
                **fields,
            )
        except Exception:
            from .events import degraded

            degraded("emission_failed")
        return False
