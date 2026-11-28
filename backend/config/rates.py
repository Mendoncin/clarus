"""Strict, startup-safe parsing of DRF-compatible positive request rates."""

import re

from django.core.exceptions import ImproperlyConfigured


def positive_rate(value, *, name, required=False):
    if value is None and not required:
        return None
    if not isinstance(value, str) or not re.fullmatch(
        r"[1-9][0-9]*/(second|minute|hour|day|sec|min|s|m|h|d)", value
    ):
        raise ImproperlyConfigured(
            f"{name} must be an explicit positive count/time-unit rate."
        )
    try:
        int(value.split("/", 1)[0])
    except ValueError:
        raise ImproperlyConfigured(f"{name} count cannot be represented.") from None
    return value
