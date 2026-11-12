"""Protected statistics followed only by deterministic public post-processing.

No binding release profile exists. Code approvals and feature flags stay closed.
The conditional numerical mechanism is not end-to-end/person-level privacy.
"""

import hashlib
import json
import os
from fractions import Fraction

from django.conf import settings
from django.db import connection

from .privacy import noise_radius, privacy_profile, protect

DEFINITIONS_VERSION = 4
ACTIVITY_RELEASE_APPROVED = False
THEMES_RELEASE_APPROVED = False
THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED = False
THEMES_PRODUCT_PRIVACY_APPROVED = False
BANDS = (
    (30, "30_99"),
    (100, "100_249"),
    (250, "250_499"),
    (500, "500_999"),
    (1000, "1000_4999"),
    (5000, "5000_plus"),
)
STATES = (
    "band",
    "interval",
    "recurring",
    "insufficient_data",
    "not_consolidated",
    "not_classified",
    "withheld_by_policy",
)


def state(code):
    return {"state": code}


def policy_version():
    # Legacy key ID is a public invalidation label only. There is no PRF/noise
    # seed, and neither a key nor a profile change permits another monthly draw.
    try:
        profile = privacy_profile().as_dict()
    except (ValueError, TypeError, KeyError):
        profile = None
    label = settings.CLARUS_ANALYTICS_KEY_ID
    parameters = [profile, label if isinstance(label, str) else ""]
    digest = hashlib.sha256(
        json.dumps(parameters, sort_keys=True).encode()
    ).hexdigest()[:12]
    return f"v4-geometric-1-{digest}"


# Availability compatibility only. Numeric profile/fingerprint/budget unchanged.
KNOWLEDGE_AVAILABILITY_VERSION = "kg-op2"


def readable_policy_versions():
    """Numeric compatibility survives classifier-only availability revisions."""
    base = policy_version()
    return {base, *(f"{base}:{v}" for v in ("kg-op1", KNOWLEDGE_AVAILABILITY_VERSION))}


def publication_policy_version():
    return f"{policy_version()}:{KNOWLEDGE_AVAILABILITY_VERSION}"


def authorized(kind):
    if kind not in {"activity", "themes"}:
        return False
    if kind == "themes" and not (
        THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED and THEMES_PRODUCT_PRIVACY_APPROVED
    ):
        return False
    flag = getattr(settings, f"CLARUS_ANALYTICS_{kind.upper()}_ENABLED", False)
    isolated = (
        os.environ.get("DJANGO_SETTINGS_MODULE") == "config.settings.test"
        and settings.CLARUS_ANALYTICS_ISOLATED_TEST_MODE is True
        and connection.settings_dict["NAME"].startswith("test_")
    )
    approved = (
        ACTIVITY_RELEASE_APPROVED if kind == "activity" else THEMES_RELEASE_APPROVED
    )
    if flag is not True or not (approved or isolated):
        return False
    try:
        privacy_profile()
    except (ValueError, TypeError, KeyError):
        return False
    return True


def band_from_protected(value):
    if value < 30:
        return state("insufficient_data")
    code = next(code for minimum, code in reversed(BANDS) if value >= minimum)
    return {"state": "band", "code": code, "approximate": True}


def interval_from_protected(
    numerator, denominator, *, numerator_radius, denominator_radius
):
    # Every branch uses protected values and fixed public profile parameters.
    if (
        denominator < 100
        or denominator - denominator_radius <= 0
        or not 0 <= numerator <= denominator
    ):
        return state("insufficient_data")
    low = max(
        Fraction(0),
        Fraction(numerator - numerator_radius, denominator + denominator_radius),
    )
    high = min(
        Fraction(1),
        Fraction(
            max(0, numerator + numerator_radius), denominator - denominator_radius
        ),
    )
    if low > high or high - low > Fraction(1, 20):
        return state("insufficient_data")
    protected_bp = max(0, min(10000, numerator * 10000 // denominator))
    lower = min(95, protected_bp // 500 * 5)
    return {
        "state": "interval",
        "lower_percent": lower,
        "upper_percent": lower + 5,
        "upper_inclusive": lower == 95,
        "approximate": True,
    }


def count_band(count, *, metric="messages", profile=None, **scope):
    if not authorized("activity"):
        return state("withheld_by_policy")
    return band_from_protected(protect(count, metric, profile or privacy_profile()))


def fallback_interval(numerator, denominator, *, profile=None, **scope):
    if not authorized("activity"):
        return state("withheld_by_policy")
    profile = profile or privacy_profile()
    protected_numerator = protect(numerator, "fallback", profile)
    protected_denominator = protect(denominator, "assistant", profile)
    return interval_from_protected(
        protected_numerator,
        protected_denominator,
        numerator_radius=noise_radius(profile.q("fallback")),
        denominator_radius=noise_radius(profile.q("assistant")),
    )


def theme_recurs(count, *, profile=None, **scope):
    return (
        authorized("themes")
        and protect(count, "topics", profile or privacy_profile()) >= 10
    )
