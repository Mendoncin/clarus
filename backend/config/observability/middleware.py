import sys
import time

from .events import (
    ENUMS,
    degraded,
    elapsed,
    emit,
    invalidate_context,
    new_id,
    replace_context,
    reset_context,
)
from .failures import error_fields


def capture_exception(sender=None, request=None, **kwargs):
    if request is not None:
        error = sys.exc_info()[1]
        if error is not None:
            request._clarus_exception = error_fields(error)


def outcome_for(status):
    return {
        401: "access_denied",
        403: "access_denied",
        409: "conflict",
        429: "throttled",
        502: "dependency_failed",
        503: "dependency_unavailable",
    }.get(
        status,
        "internal_error"
        if status >= 500
        else "client_error"
        if status >= 400
        else "success",
    )


class ObservabilityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request_id = new_id()
        token = None
        try:
            token = replace_context(
                request_id=request_id,
                correlation_id=request_id,
                correlation_origin="http",
                service="web",
            )
        except Exception:
            invalidate_context()
            degraded("emission_failed")
        request.request_id = request_id
        start = time.monotonic()
        status = 500
        fields = {}
        try:
            response = self.get_response(request)
            status = response.status_code
            response["X-Request-ID"] = request_id
            return response
        except Exception as error:
            fields = error_fields(error)
            raise
        finally:
            try:
                fields.update(getattr(request, "_clarus_exception", {}))
                match = getattr(request, "resolver_match", None)
                route = getattr(match, "route", None)
                fields.setdefault(
                    "error_code",
                    "http_500"
                    if status == 500
                    else "dependency_unavailable"
                    if status == 503
                    else "dependency_failed"
                    if status == 502
                    else None,
                )
                if status == 429 and not getattr(
                    request, "_clarus_throttle_recorded", False
                ):
                    scopes = sorted(
                        set(getattr(request, "_clarus_throttle_scopes", ()))
                        & ENUMS["scope"]
                    ) or ["unknown"]
                    for scope in scopes:
                        emit(
                            "throttle.denied",
                            component="throttle",
                            outcome="throttled",
                            scope=scope,
                        )
                emit(
                    "http.request",
                    component="http",
                    outcome=outcome_for(status),
                    level="WARNING"
                    if status == 503
                    else "ERROR"
                    if status >= 500
                    else "INFO",
                    method=request.method
                    if request.method in ENUMS["method"]
                    else "OTHER",
                    route=route,
                    status_code=status,
                    duration_ms=elapsed(start),
                    **fields,
                )
            finally:
                try:
                    reset_context(token)
                except Exception:
                    invalidate_context()
                    degraded("emission_failed")
