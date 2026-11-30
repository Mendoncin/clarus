"""Classify known dependency boundaries without reading exception messages."""

from .events import degraded, exception_fields


def error_fields(error):
    try:
        from django.db import DatabaseError, InterfaceError, OperationalError
        from redis.exceptions import ConnectionError as RedisConnectionError
        from redis.exceptions import RedisError
        from redis.exceptions import TimeoutError as RedisTimeoutError

        fields = exception_fields(error)
        if isinstance(error, (DatabaseError, InterfaceError)):
            state = fields.get("sqlstate")
            code = (
                "database_unavailable"
                if state is not None
                and state.startswith("08")
                or state is None
                and isinstance(error, (InterfaceError, OperationalError))
                else "database_error"
            )
        elif isinstance(error, (RedisConnectionError, RedisTimeoutError)):
            code = "cache_unavailable"
        elif isinstance(error, RedisError):
            code = "cache_error"
        elif isinstance(error, (ConnectionError, TimeoutError)):
            code = "network_unavailable"
        else:
            # OSError alone does not identify a storage boundary.
            code = "http_500"
        return {**fields, "error_code": code}
    except Exception:
        degraded("formatting_failed")
        return {"error_code": "http_500"}
