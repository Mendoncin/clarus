"""Versioned aggregate process events. Never serialize exception text or objects."""

import json
from datetime import UTC
from time import monotonic
from uuid import uuid4

from django.db import DatabaseError
from django.utils import timezone


def error_code(error):
    from .external_evidence import ExternalEvidenceError

    if isinstance(error, ExternalEvidenceError):
        return "ledger_integrity"
    cause = getattr(error, "__cause__", None)
    if getattr(cause, "sqlstate", None) in {"40P01", "40001", "55P03", "57014"}:
        return "concurrency"
    if isinstance(error, DatabaseError):
        return "infrastructure"
    if isinstance(error, (ValueError, TypeError, KeyError)):
        return "retention_integrity"
    return "operation_failed"


class Operation:
    def __init__(self, output, operation, *, period=None):
        self.output = output
        self.operation = operation
        self.period = period
        self.run_id = str(uuid4())
        self.started = monotonic()
        self.emit("started")

    def emit(self, state, **totals):
        self.output.write(
            json.dumps(
                {
                    "schema": "clarus.operations.v1",
                    "operation": self.operation,
                    "run_id": self.run_id,
                    "timestamp": timezone.now()
                    .astimezone(UTC)
                    .isoformat()
                    .replace("+00:00", "Z"),
                    "state": state,
                    "period": self.period,
                    "duration_ms": round((monotonic() - self.started) * 1000),
                    **totals,
                },
                sort_keys=True,
            )
        )
