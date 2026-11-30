"""Ephemeral technical turn diagnosis without changing the RAG return contract."""

from contextlib import contextmanager
from contextvars import ContextVar

from .events import degraded

_DIAGNOSIS = ContextVar("clarus_turn_diagnosis", default=None)


def note(**fields):
    try:
        current = _DIAGNOSIS.get()
        if current is not None:
            current.update(fields)
    except Exception:
        degraded("emission_failed")


@contextmanager
def diagnosis():
    data = {"outcome": "unknown", "usage_status": "not_called"}
    token = None
    try:
        token = _DIAGNOSIS.set(data)
    except Exception:
        degraded("emission_failed")
    try:
        yield data
    finally:
        if token is not None:
            try:
                _DIAGNOSIS.reset(token)
            except Exception:
                degraded("emission_failed")
                try:
                    _DIAGNOSIS.set(None)
                except Exception:
                    pass
