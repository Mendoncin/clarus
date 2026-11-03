"""Proposed disclosure policy. Mitigation only: neither anonymity nor DP.

Changing parameters/key requires a new definitions version for republication.
The code release locks intentionally remain closed pending privacy review.
"""

import hashlib
import hmac
import json
import os

from django.conf import settings
from django.db import connection

DEFINITIONS_VERSION = 4
ACTIVITY_RELEASE_APPROVED = False
THEMES_RELEASE_APPROVED = False
# N2: passing tests / enabling the general flag is not independent approval.
# These locks apply even to the ordinary isolated Analytics test mode. Dedicated
# boundary tests may simulate approvals explicitly; no endpoint/command can do so.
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
    parameters = [
        settings.CLARUS_ANALYTICS_COUNT_JITTER,
        settings.CLARUS_ANALYTICS_RATE_JITTER_BP,
        settings.CLARUS_ANALYTICS_THEME_JITTER,
        settings.CLARUS_ANALYTICS_KEY_ID,
    ]
    digest = hashlib.sha256(json.dumps(parameters).encode()).hexdigest()[:12]
    return f"v4-proposed-1-{digest}"


def authorized(kind):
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
    key = settings.CLARUS_ANALYTICS_DISCLOSURE_KEY
    valid = (
        isinstance(key, str)
        and len(key) >= 32
        and bool(settings.CLARUS_ANALYTICS_KEY_ID)
        and type(settings.CLARUS_ANALYTICS_COUNT_JITTER) is int
        and 1 <= settings.CLARUS_ANALYTICS_COUNT_JITTER <= 20
        and type(settings.CLARUS_ANALYTICS_RATE_JITTER_BP) is int
        and 1 <= settings.CLARUS_ANALYTICS_RATE_JITTER_BP <= 250
        and type(settings.CLARUS_ANALYTICS_THEME_JITTER) is int
        and 1 <= settings.CLARUS_ANALYTICS_THEME_JITTER <= 5
    )
    return flag is True and (approved or isolated) and valid


def offset(*, institution_id, month, metric, radius):
    # Domain-separated secret PRF. The count is deliberately NOT in this key:
    # the same offset applies throughout this institution/month/metric/version.
    domain = json.dumps(
        [institution_id, month.isoformat(), metric, policy_version()],
        separators=(",", ":"),
    ).encode()
    digest = hmac.new(
        settings.CLARUS_ANALYTICS_DISCLOSURE_KEY.encode(), domain, hashlib.sha256
    ).digest()
    return int.from_bytes(digest, "big") % (2 * radius + 1) - radius


def count_band(count, **scope):
    if not authorized("activity"):
        return state("withheld_by_policy")
    if count < 30:
        return state("insufficient_data")
    approximate = count + offset(**scope, radius=settings.CLARUS_ANALYTICS_COUNT_JITTER)
    if approximate < 30:
        return state("insufficient_data")
    code = next(code for minimum, code in reversed(BANDS) if approximate >= minimum)
    return {"state": "band", "code": code, "approximate": True}


def fallback_interval(numerator, denominator, **scope):
    if not authorized("activity"):
        return state("withheld_by_policy")
    if denominator < 100:
        return state("insufficient_data")
    # Integer basis points avoid floating point boundary ambiguity.
    bp = max(
        0,
        min(
            10000,
            numerator * 10000 // denominator
            + offset(**scope, radius=settings.CLARUS_ANALYTICS_RATE_JITTER_BP),
        ),
    )
    lower = min(95, bp // 500 * 5)
    return {
        "state": "interval",
        "lower_percent": lower,
        "upper_percent": lower + 5,
        "upper_inclusive": lower == 95,
        "approximate": True,
    }


def theme_recurs(count, **scope):
    return (
        authorized("themes")
        and count >= 10
        and count + offset(**scope, radius=settings.CLARUS_ANALYTICS_THEME_JITTER) >= 10
    )
