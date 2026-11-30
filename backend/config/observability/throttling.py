"""Technical request annotations only; never alter admission or cache accounting."""

from rest_framework.throttling import (
    ScopedRateThrottle,
    SimpleRateThrottle,
    UserRateThrottle,
)

from .events import ENUMS, degraded


class ObservedThrottleMixin:
    def allow_request(self, request, view):
        allowed = super().allow_request(request, view)
        if not allowed:
            annotate_denial(request, self.scope)
        return allowed


class ObservedUserRateThrottle(ObservedThrottleMixin, UserRateThrottle):
    pass


class ObservedScopedRateThrottle(ObservedThrottleMixin, ScopedRateThrottle):
    pass


class ObservedSimpleRateThrottle(ObservedThrottleMixin, SimpleRateThrottle):
    pass


def annotate_denial(request, scope):
    try:
        if scope in ENUMS["scope"]:
            scopes = getattr(request, "_clarus_throttle_scopes", ())
            request._clarus_throttle_scopes = (*scopes, scope)
    except Exception:
        degraded("emission_failed")


def mark_recorded(request):
    try:
        if request is not None:
            request._clarus_throttle_recorded = True
            original = getattr(request, "_request", None)
            if original is not None:
                original._clarus_throttle_recorded = True
    except Exception:
        degraded("emission_failed")
