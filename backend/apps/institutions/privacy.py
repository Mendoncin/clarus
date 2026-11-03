"""Exact rational two-sided geometric mechanism; no production parameters.

See docs/bk-019-r1-r2-remediation.md for adjacency, proof and exclusions.
Only public profile parameters may be persisted. Never persist samples/seeds.
"""

import hashlib
import json
import secrets
from dataclasses import dataclass
from fractions import Fraction
from functools import cached_property, lru_cache

from django.conf import settings

MECHANISM = "conversation-geometric-v1"
METRICS = ("conversations", "messages", "assistant", "fallback", "topics")


def positive_integer(value):
    if type(value) is not int or value <= 0:
        raise ValueError("Privacy profile requires positive integers")
    return value


def ratio(value):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError("Privacy ratios require an integer numerator and denominator")
    return Fraction(*(positive_integer(part) for part in value))


@dataclass(frozen=True)
class PrivacyProfile:
    reporting_version: str
    c_messages: int
    c_assistant: int
    probabilities: tuple[Fraction, ...]
    release_limit: Fraction
    cumulative_limit: Fraction

    @property
    def sensitivities(self):
        return (1, self.c_messages, self.c_assistant, self.c_assistant, 1)

    def q(self, metric):
        return self.probabilities[METRICS.index(metric)]

    @cached_property
    def release_ratio(self):
        # exp(epsilon_release), calculated EXACTLY. The histogram is ONE vector
        # with L1 sensitivity 1, not five independent contribution opportunities.
        result = Fraction(1)
        for q, sensitivity in zip(self.probabilities, self.sensitivities, strict=True):
            result *= (1 / q) ** sensitivity
        return result

    def as_dict(self):
        def pair(value):
            return [value.numerator, value.denominator]

        return {
            "mechanism": MECHANISM,
            "reporting_version": self.reporting_version,
            "c_messages": self.c_messages,
            "c_assistant": self.c_assistant,
            "q": {metric: pair(self.q(metric)) for metric in METRICS},
            "release_limit_ratio": pair(self.release_limit),
            "cumulative_limit_ratio": pair(self.cumulative_limit),
        }

    @property
    def fingerprint(self):
        return hashlib.sha256(
            json.dumps(self.as_dict(), sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()


def profile_from_dict(value):
    if not isinstance(value, dict) or set(value) != {
        "mechanism",
        "reporting_version",
        "c_messages",
        "c_assistant",
        "q",
        "release_limit_ratio",
        "cumulative_limit_ratio",
    }:
        raise ValueError("Missing or invalid privacy profile")
    if value["mechanism"] != MECHANISM:
        raise ValueError("Unsupported privacy mechanism")
    version = value["reporting_version"]
    if not isinstance(version, str) or not version or len(version) > 64:
        raise ValueError("Invalid reporting version")
    probabilities = value["q"]
    if not isinstance(probabilities, dict) or set(probabilities) != set(METRICS):
        raise ValueError(
            "Every protected metric requires an explicit privacy parameter"
        )
    result = PrivacyProfile(
        version,
        positive_integer(value["c_messages"]),
        positive_integer(value["c_assistant"]),
        tuple(ratio(probabilities[metric]) for metric in METRICS),
        ratio(value["release_limit_ratio"]),
        ratio(value["cumulative_limit_ratio"]),
    )
    if result.c_assistant > result.c_messages or any(
        not 0 < q < 1 for q in result.probabilities
    ):
        raise ValueError("Invalid clipping limits or geometric probabilities")
    if not 1 < result.release_ratio <= result.release_limit <= result.cumulative_limit:
        raise ValueError("Privacy composition exceeds the explicit release budget")
    return result


def privacy_profile():
    return profile_from_dict(settings.CLARUS_ANALYTICS_PRIVACY_PROFILE)


def discrete_laplace(q, *, randbelow=None):
    """G1-G2, iid P(G=k)=(1-q)q**k, k>=0. Exact integer Bernoulli trials.

    P(Z=z)=(1-q)/(1+q)*q**abs(z), all integer z. No floating point,
    truncation, retry cap, stored secret, bounded offset or Python random.
    Injection is an explicit Python argument for tests, never HTTP/configuration.
    """
    if not isinstance(q, Fraction) or not 0 < q < 1:
        raise ValueError(
            "Geometric continuation probability must be between zero and one"
        )
    draw = secrets.randbelow if randbelow is None else randbelow

    def geometric():
        count = 0
        while draw(q.denominator) < q.numerator:
            count += 1
        return count

    return geometric() - geometric()


def protect(count, metric, profile):
    if type(count) is not int or count < 0:
        raise ValueError("Protected inputs must be nonnegative bounded integer sums")
    return count + discrete_laplace(profile.q(metric))


@lru_cache(maxsize=128)
def noise_radius(q, tail=Fraction(1, 40)):
    """Smallest t>=0 with P(|Z|>t)<=tail, using exact rational arithmetic.

    Utility confidence bound only; this tail is NOT a DP delta. The mechanism
    remains pure epsilon-DP and samples the full infinite support.
    """
    power, radius = q, 0
    while 2 * power / (1 + q) > tail:
        radius += 1
        power *= q
    return radius
