"""One JSON object per line; all logging (including third parties) is sanitized."""

import json
import logging

from .events import (
    SCHEMA,
    context,
    degraded,
    exception_fields,
    sanitize,
    validate_event,
)


class JsonFormatter(logging.Formatter):
    def format(self, record):
        try:
            payload = getattr(record, "clarus_event", None)
            if type(payload) is dict:
                data = sanitize(payload)
            else:
                from datetime import datetime, timezone

                data = sanitize(
                    {
                        **context(),
                        "ts": datetime.now(timezone.utc).isoformat(),
                        "level": "CRITICAL"
                        if record.levelno >= logging.CRITICAL
                        else "ERROR"
                        if record.levelno >= logging.ERROR
                        else "WARNING"
                        if record.levelno >= logging.WARNING
                        else "INFO"
                        if record.levelno >= logging.INFO
                        else "DEBUG",
                        "event": "logger.event",
                        "component": "library",
                        "logger_name": record.name.split(".")[0]
                        if record.name.split(".")[0]
                        in {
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
                        }
                        else "other",
                        "outcome": "failure"
                        if record.levelno >= logging.WARNING
                        else "success",
                        "service": context().get("service", "command"),
                    }
                )
                if record.exc_info and isinstance(record.exc_info[1], BaseException):
                    data.update(exception_fields(record.exc_info[1]))
            data["schema"] = SCHEMA
            if not validate_event(data):
                raise ValueError("invalid event contract")
            return json.dumps(
                data, ensure_ascii=True, allow_nan=False, separators=(",", ":")
            )
        except Exception:
            degraded("formatting_failed")
            return '{"schema":"clarus.events/1","ts":"1970-01-01T00:00:00+00:00","level":"WARNING","event":"telemetry.degraded","component":"telemetry","outcome":"failure","service":"command","error_code":"formatting_failed"}'


class SafeStderrHandler(logging.StreamHandler):
    def handleError(self, record):
        # logging's default implementation prints msg, args and raw traceback.
        degraded("handler_failed")

    def emit(self, record):
        try:
            super().emit(record)
        except Exception:
            degraded("handler_failed")


class DropRequestLog(logging.Filter):
    def filter(self, record):
        # Request middleware owns the one terminal HTTP event; no raw request email.
        return record.name != "django.request" and not (
            record.name == "celery.app.trace" and record.levelno == logging.ERROR
        )
