"""clarus.events/1: closed event vocabulary and fail-open context/emission.

Domain identifiers must be attached only after authorization. This module has no
Django/model dependency and never inspects HTTP bodies or Celery arguments.
"""

import logging
import math
import os
import re
import time
from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

SCHEMA = "clarus.events/1"
EVENTS = frozenset(
    {
        "http.request",
        "throttle.denied",
        "task.published",
        "task.publish_failed",
        "task.started",
        "task.retry",
        "task.succeeded",
        "task.failed",
        "task.rejected",
        "task.revoked",
        "document.processing",
        "document.indexing",
        "document.reconciliation",
        "document.admin_recovery",
        "provider.call",
        "rag.turn",
        "rag.retrieval",
        "retrieval.embedding",
        "retrieval.search",
        "telemetry.degraded",
        "logger.event",
        "storage.failure",
        "storage.operation",
    }
)
COMPONENTS = frozenset(
    {
        "http",
        "celery",
        "documents",
        "provider",
        "rag",
        "retrieval",
        "telemetry",
        "library",
        "throttle",
    }
)
OUTCOMES = frozenset(
    {
        "success",
        "failure",
        "retry",
        "started",
        "published",
        "obsolete",
        "client_error",
        "access_denied",
        "conflict",
        "throttled",
        "dependency_unavailable",
        "dependency_failed",
        "internal_error",
        "answered",
        "no_candidates",
        "below_threshold",
        "context_budget",
        "invalid_score",
        "retrieval_failed",
        "generation_unavailable",
        "generation_failed",
        "persistence_failed",
        "rejected",
        "unknown",
        "revoked",
    }
)
STAGES = frozenset(
    {
        "claim",
        "read",
        "extract",
        "normalize",
        "chunk_check",
        "finalize",
        "index_chunk",
        "embed",
        "index_write",
        "embedding",
        "search",
        "selection",
        "generation",
        "persistence",
        "user_persistence",
        "throttle",
    }
)
ERROR_CODES = frozenset(
    {
        "internal_error",
        "dependency_unavailable",
        "dependency_failed",
        "http_500",
        "cache_unavailable",
        "database_unavailable",
        "publish_failed",
        "broker_oom",
        "recovery_overdue",
        "recovery_exhausted",
        "recovery_candidate",
        "recovery_staged",
        "task_failed",
        "worker_lost",
        "storage_unavailable",
        "file_missing",
        "encrypted_file",
        "content_too_large",
        "corrupted_file",
        "invalid_encoding",
        "unsupported_format",
        "no_extractable_text",
        "indexing_empty_content",
        "embedding_not_configured",
        "embedding_invalid_configuration",
        "embedding_invalid_input",
        "embedding_invalid_response",
        "embedding_provider_unavailable",
        "embedding_provider_rejected",
        "embedding_provider_error",
        "generation_timeout",
        "generation_provider_unavailable",
        "generation_provider_auth",
        "generation_provider_rejected",
        "generation_provider_error",
        "generation_invalid_response",
        "generation_incomplete",
        "generation_assistant_inactive",
        "generation_not_configured",
        "generation_invalid_configuration",
        "emission_failed",
        "formatting_failed",
        "handler_failed",
        "invalid_score",
        "retrieval_failed",
        "persistence_failed",
        "interrupted",
        "database_error",
        "cache_error",
        "network_unavailable",
    }
)
CATEGORIES = frozenset(
    {
        "timeout",
        "connection",
        "rate_limited",
        "auth",
        "rejected",
        "server_error",
        "invalid_response",
        "incomplete",
        "unknown",
    }
)
USAGE = frozenset({"reported", "not_returned", "invalid", "unknown", "not_called"})
ENUMS = {
    "event": EVENTS,
    "component": COMPONENTS,
    "outcome": OUTCOMES,
    "service": {"web", "worker", "command"},
    "level": {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"},
    "stage": STAGES,
    "failed_stage": STAGES,
    "error_code": ERROR_CODES,
    "error_category": CATEGORIES,
    "usage_status": USAGE,
    "anomaly_code": {"invalid_score"},
    "correlation_origin": {"http", "task", "command", "propagated"},
    "operation": {"embedding", "generation"},
    "storage_action": {"upload", "read", "probe", "cleanup"},
    "recovery": {"retry", "reprocess", "reindex", "correct_file", "none"},
    # Additive diagnostic fields; absence in historical records means unknown.
    "retry_status": {"requested", "published", "publish_failed"},
    "task_state": {"RETRY", "REJECTED"},
    "method": {
        "GET",
        "POST",
        "PUT",
        "PATCH",
        "DELETE",
        "HEAD",
        "OPTIONS",
        "TRACE",
        "OTHER",
    },
    "logger_name": {
        "django",
        "celery",
        "openai",
        "httpx2",
        "httpx",
        "httpcore",
        "kombu",
        "amqp",
        "pypdf",
        "apps",
        "other",
    },
    "channel": {"chat", "widget", "integration"},
    "scope": {
        "institution_ai",
        "user",
        "auth",
        "widget",
        "integration",
        "administration",
        "unknown",
        "conversation_messages",
        "conversation_feedback",
        "institution_user_creation",
        "institution_invitation",
        "institution_analytics",
        "admin_login_ip",
        "admin_login_account",
        "widget_sessions",
        "widget_sessions_assistant",
        "widget_messages_session",
        "widget_messages_ip",
        "widget_messages_assistant",
        "widget_messages_read",
        "widget_feedback_session",
        "widget_feedback_ip",
        "widget_feedback_attempts_session",
        "widget_feedback_attempts_ip",
        "integration_exchange_credential",
        "integration_exchange_ip",
        "integration_messages_session",
        "integration_messages_identity",
        "integration_messages_assistant",
        "integration_messages_read",
        "integration_conversations_session",
        "integration_conversations_identity",
        "integration_message_attempts_session",
        "integration_message_attempts_ip",
        "integration_feedback_session",
        "integration_feedback_attempts_session",
    },
}
UUID_FIELDS = {"event_id", "request_id", "correlation_id", "task_id", "call_id"}
INT_FIELDS = {
    "actor_id",
    "institution_id",
    "assistant_id",
    "document_id",
    "document_file_id",
    "processing_generation",
    "processing_attempt",
    "attempt",
    "status_code",
    "chunk_count",
    "char_count",
    "page_count",
    "retrieved_chunk_count",
    "selected_chunk_count",
    "source_document_count",
    "context_chars",
    "size_bytes",
    "input_tokens",
    "output_tokens",
    "total_tokens",
    "prompt_tokens",
    "cached_tokens",
    "reasoning_tokens",
    "cache_write_tokens",
}
FLOAT_FIELDS = {"duration_ms", "queue_delay_ms"}
TECH_FIELDS = {
    "task_name",
    "provider_request_id",
    "model",
    "exception_type",
    "constraint",
    "state_update_exception_type",
}
_CONTEXT = ContextVar("clarus_observability", default=None)
_CONTEXT_AVAILABLE = ContextVar("clarus_context_available", default=True)
_SOURCE_ROOT = Path(__file__).resolve().parents[2]
_SAFE = re.compile(r"[A-Za-z0-9_.:-]{1,160}\Z")


def new_id():
    return str(uuid4())


def valid_id(value):
    if not isinstance(value, str):
        return False
    try:
        parsed = UUID(value)
        return str(parsed) == value and parsed.version == 4
    except (ValueError, AttributeError):
        return False


def context():
    try:
        if not _CONTEXT_AVAILABLE.get():
            return {}
        return dict(_CONTEXT.get() or {})
    except Exception:
        degraded("emission_failed")
        return {}


def invalidate_context():
    # If entering/resetting a scope fails, hide stale tenant data until a fresh
    # scope succeeds. The separate flag does not depend on the failed variable.
    try:
        _CONTEXT_AVAILABLE.set(False)
    except Exception:
        pass


def replace_context(**fields):
    try:
        token = _CONTEXT.set(sanitize(fields))
        availability = _CONTEXT_AVAILABLE.set(True)
        return token, availability
    except Exception:
        invalidate_context()
        degraded("emission_failed")
        return None


def bind_context(**fields):
    try:
        if not _CONTEXT_AVAILABLE.get():
            return
        _CONTEXT.set({**context(), **sanitize(fields)})
    except Exception:
        invalidate_context()
        degraded("emission_failed")


def reset_context(token):
    if token is None:
        return
    try:
        data_token, availability = token
        _CONTEXT.reset(data_token)
        _CONTEXT_AVAILABLE.reset(availability)
    except Exception:
        invalidate_context()
        degraded("emission_failed")
        # A failed reset must not leave the previous tenant in a reused process.
        try:
            _CONTEXT.set(None)
        except Exception:
            pass


@contextmanager
def scoped_context(**fields):
    token = None
    try:
        token = replace_context(**{**context(), **fields})
    except Exception:
        invalidate_context()
        degraded("emission_failed")
    try:
        yield
    finally:
        try:
            reset_context(token)
        except Exception:
            invalidate_context()
            degraded("emission_failed")
            try:
                _CONTEXT.set(None)
            except Exception:
                pass


def elapsed(start):
    return max(0.0, (time.monotonic() - start) * 1000)


def sanitize(fields):
    """Discard unknown keys, incompatible values and unbounded data. No coercion."""
    clean = {}
    for key, value in fields.items():
        if value is None:
            continue
        if key in ENUMS:
            if type(value) is str and value in ENUMS[key]:
                clean[key] = value
        elif key in UUID_FIELDS:
            if valid_id(value):
                clean[key] = value
        elif key in INT_FIELDS:
            if type(value) is int and 0 <= value <= 2**63 - 1:
                clean[key] = value
        elif key in FLOAT_FIELDS:
            if (
                type(value) in (float, int)
                and math.isfinite(value)
                and 0 <= value <= 2**63 - 1
            ):
                clean[key] = round(value, 3)
        elif key in {"top_score", "lowest_selected_score"}:
            if type(value) in (float, int) and math.isfinite(value):
                clean[key] = round(value, 8)
        elif key in TECH_FIELDS:
            if type(value) is str and _SAFE.fullmatch(value):
                clean[key] = value
        elif key == "sqlstate":
            if type(value) is str and re.fullmatch(r"[0-9A-Z]{5}", value):
                clean[key] = value
        elif key in {"redelivered", "state_update_failed"}:
            if type(value) is bool:
                clean[key] = value
        elif key == "route":
            if (
                type(value) is str
                and len(value) <= 200
                and re.fullmatch(r"[A-Za-z0-9_/:<>.\^$?()\[\]\+*|\\-]*", value)
            ):
                clean[key] = value
        elif key == "content_type":
            if type(value) is str and value in {
                "application/pdf",
                "text/plain",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            }:
                clean[key] = value
        elif key == "stage_durations_ms" and type(value) is dict:
            clean[key] = {
                stage: round(duration, 3)
                for stage, duration in value.items()
                if stage in STAGES
                and type(duration) in (float, int)
                and math.isfinite(duration)
                and duration >= 0
            }
        elif key == "stack" and type(value) is list:
            clean[key] = [
                frame
                for frame in value[:24]
                if type(frame) is str
                and re.fullmatch(
                    r"[A-Za-z0-9_./<>-]{1,120}:\d{1,8}:[A-Za-z0-9_<>]{1,80}", frame
                )
            ]
        elif key in {"ts", "published_at"} and type(value) is str:
            try:
                parsed = datetime.fromisoformat(value)
                if parsed.utcoffset() is not None:
                    clean[key] = parsed.astimezone(timezone.utc).isoformat()
            except ValueError:
                pass
    return clean


def _exception_fields(error):
    """No str(error), SQL, source lines, absolute paths, locals or exception repr."""
    fields = {"exception_type": type(error).__name__}
    frames, seen = deque(maxlen=24), set()
    while error is not None and id(error) not in seen and len(seen) < 4:
        seen.add(id(error))
        state = getattr(error, "sqlstate", None)
        if state is not None:
            fields["sqlstate"] = state
        constraint = getattr(getattr(error, "diag", None), "constraint_name", None)
        if constraint is not None:
            fields["constraint"] = constraint
        tb = error.__traceback__
        while tb is not None:
            try:
                relative = (
                    Path(tb.tb_frame.f_code.co_filename)
                    .resolve()
                    .relative_to(_SOURCE_ROOT)
                )
                filename = "backend/" + relative.as_posix()
            except (ValueError, OSError):
                filename = "<external>"
            frames.append(f"{filename}:{tb.tb_lineno}:{tb.tb_frame.f_code.co_name}")
            tb = tb.tb_next
        error = error.__cause__ or (
            None if error.__suppress_context__ else error.__context__
        )
    fields["stack"] = list(frames)
    return sanitize(fields)


def exception_fields(error):
    try:
        return _exception_fields(error)
    except Exception:
        degraded("formatting_failed")
        return {}


def degraded(code):
    """One independent, constant-content attempt. stderr loss is unrecoverable."""
    try:
        os.write(
            2,
            (
                '{"schema":"clarus.events/1","event":"telemetry.degraded","component":"telemetry","outcome":"failure","service":"command","level":"WARNING","error_code":"'
                + code
                + '","ts":"'
                + datetime.now(timezone.utc).isoformat()
                + '"}\n'
            ).encode("ascii"),
        )
    except Exception:
        pass


def emit(
    event,
    *,
    component,
    outcome,
    level="INFO",
    logger=None,
    legacy_message=None,
    legacy_extra=None,
    legacy_exc_info=False,
    **fields,
):
    try:
        payload = sanitize(
            {
                **context(),
                **fields,
                "schema": SCHEMA,
                "ts": datetime.now(timezone.utc).isoformat(),
                "event_id": new_id(),
                "event": event,
                "component": component,
                "outcome": outcome,
                "level": level,
                "service": context().get("service", fields.get("service", "command")),
            }
        )
        payload["schema"] = SCHEMA
        if (
            not {"ts", "event", "component", "outcome", "level", "service"}
            <= payload.keys()
        ):
            raise ValueError("invalid event contract")
        # Legacy attributes/messages are static, internal call-site contracts only.
        # The JSON formatter never serializes msg, args or arbitrary record extras.
        (logger or logging.getLogger("clarus.events")).log(
            getattr(logging, level),
            legacy_message or event,
            extra={"clarus_event": payload, **(legacy_extra or {})},
            exc_info=legacy_exc_info,
        )
    except Exception:
        degraded("emission_failed")


def bind_http_institution(institution_id):
    """Call only after backend authorization; no lazy user access in middleware."""
    if context().get("service") == "web":
        bind_context(institution_id=institution_id)


def validate_event(data):
    """Read-side strict validation; never coerce unknown tokens or labels."""
    if (
        type(data) is not dict
        or not all(type(key) is str for key in data)
        or data.get("schema") != SCHEMA
    ):
        return False
    mandatory = {"schema", "ts", "level", "event", "component", "outcome", "service"}
    if not mandatory <= data.keys():
        return False
    clean = sanitize({key: value for key, value in data.items() if key != "schema"})
    if clean != {key: value for key, value in data.items() if key != "schema"}:
        return False
    tokens = INT_FIELDS & {key for key in data if key.endswith("tokens")}
    if tokens and (
        data.get("event") != "provider.call" or data.get("usage_status") != "reported"
    ):
        return False
    if data["event"] == "http.request":
        return {
            "request_id",
            "correlation_id",
            "method",
            "status_code",
            "duration_ms",
        } <= data.keys()
    if data["event"] == "provider.call":
        required = {"call_id", "operation", "model", "duration_ms", "usage_status"}
        if not required <= data.keys() or data["usage_status"] == "not_called":
            return False
        if data["usage_status"] == "reported":
            core = (
                {"prompt_tokens", "total_tokens"}
                if data["operation"] == "embedding"
                else {"input_tokens", "output_tokens", "total_tokens"}
            )
            return core <= data.keys()
        return True
    return True
