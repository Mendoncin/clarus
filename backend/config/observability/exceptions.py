"""DRF hooks keep response behavior intact and annotate throttle/dependencies."""

from rest_framework.exceptions import Throttled
from rest_framework.views import exception_handler as default_handler

from .events import ENUMS, emit
from .throttling import mark_recorded


def exception_handler(error, context):
    if isinstance(error, Throttled) and not getattr(error, "_clarus_recorded", False):
        view = context.get("view")
        module = type(view).__module__
        scope = (
            "widget"
            if module.startswith("apps.widget")
            else "integration"
            if module.startswith("apps.integrations")
            else "auth"
            if getattr(view, "throttle_scope", None) == "auth"
            else "user"
        )
        scopes = getattr(context.get("request"), "_clarus_throttle_scopes", ())
        scopes = sorted({item for item in scopes if item in ENUMS["scope"]}) or [scope]
        for denied_scope in scopes:
            emit(
                "throttle.denied",
                component="throttle",
                outcome="throttled",
                scope=denied_scope,
            )
    if isinstance(error, Throttled):
        mark_recorded(context.get("request"))
    return default_handler(error, context)
