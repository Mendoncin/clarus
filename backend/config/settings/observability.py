"""All process logging uses stderr; stdout command protocols remain untouched."""

import logging
import os

logging.raiseExceptions = False

OBSERVABILITY_LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "request_terminal": {"()": "config.observability.formatting.DropRequestLog"},
        "redact_invitation": {
            "()": "apps.accounts.invitation_logging.RedactInvitationURL"
        },
    },
    "formatters": {"json": {"()": "config.observability.formatting.JsonFormatter"}},
    "handlers": {
        "stderr": {
            "class": "config.observability.formatting.SafeStderrHandler",
            "stream": "ext://sys.stderr",
            "formatter": "json",
            "filters": ["request_terminal"],
        }
    },
    "root": {"handlers": ["stderr"], "level": "INFO"},
    "loggers": {
        name: {"handlers": [], "propagate": True, "level": level}
        for name, level in {
            "apps": "INFO",
            "django": "INFO",
            "django.server": "INFO",
            "django.request": "INFO",
            "django.security.csrf": "WARNING",
            "celery": "WARNING",
            "celery.task": "WARNING",
            "celery.app.trace": "WARNING",
            "kombu": "WARNING",
            "amqp": "WARNING",
            "openai": "WARNING",
            "httpx": "WARNING",
            "httpx2": "WARNING",
            "httpcore": "WARNING",
            "pypdf": "WARNING",
            "clarus.events": "INFO",
        }.items()
    },
}
for _logger_name in ("django.server", "django.request", "django.security.csrf"):
    OBSERVABILITY_LOGGING["loggers"][_logger_name]["filters"] = ["redact_invitation"]
OBSERVABILITY_LOGGING["loggers"]["celery.app.trace"]["filters"] = ["request_terminal"]

OBSERVABILITY_LOGGING["root"]["level"] = (
    os.environ.get("CLARUS_LOG_LEVEL", "INFO")
    if os.environ.get("CLARUS_LOG_LEVEL", "INFO")
    in {"INFO", "WARNING", "ERROR", "CRITICAL"}
    else "INFO"
)
