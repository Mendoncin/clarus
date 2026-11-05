"""F04 vector mechanism and exact distribution calculations, extending privacy.py.

All authorization arithmetic uses rational exp(epsilon), never floating epsilon.
One Conversation is the unit. This is not natural-person or end-to-end privacy.
"""

import hashlib
import json
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from math import comb

from . import privacy

FAMILIES = {"H": 3, "F": 2, "T": 5}
SENSITIVITY = {"H": 1, "F": 1, "T": 60}
PARTITION = "first-user-utc-month-v2"
MECHANISM = privacy.MECHANISM


@dataclass(frozen=True)
class CohortProfile:
    version: str
    observation_days: int
    probabilities: tuple[Fraction, ...]
    ceiling: Fraction
    effective_from: str

    def q(self, family):
        return self.probabilities[tuple(FAMILIES).index(family)]

    def cost(self, family):
        # Five T cells form ONE vector with L1 sensitivity 60 integer units.
        return (1 / self.q(family)) ** SENSITIVITY[family]

    def as_dict(self):
        from apps.conversations.knowledge_gap_domains import TAXONOMY_VERSION

        def pair(x):
            return [x.numerator, x.denominator]

        return {
            "version": self.version,
            "observation_days": self.observation_days,
            "q": {f: pair(self.q(f)) for f in FAMILIES},
            "ceiling_ratio": pair(self.ceiling),
            "effective_from": self.effective_from,
            "partition": PARTITION,
            "mechanism": MECHANISM,
            "taxonomy_version": TAXONOMY_VERSION,
        }

    @property
    def digest(self):
        return hashlib.sha256(
            json.dumps(self.as_dict(), sort_keys=True).encode()
        ).hexdigest()


def profile_from_dict(value):
    from datetime import date

    from apps.conversations.knowledge_gap_domains import TAXONOMY_VERSION

    if not isinstance(value, dict) or set(value) != {
        "version",
        "observation_days",
        "q",
        "ceiling_ratio",
        "effective_from",
        "partition",
        "mechanism",
        "taxonomy_version",
    }:
        raise ValueError("Explicit cohort profile required")
    if value["partition"] != PARTITION or value["mechanism"] != MECHANISM:
        raise ValueError("Unsupported cohort mechanism/partition")
    if (
        type(value["taxonomy_version"]) is not int
        or value["taxonomy_version"] != TAXONOMY_VERSION
    ):
        raise ValueError("Unsupported fixed taxonomy")
    version = value["version"]
    if not isinstance(version, str) or not version or len(version) > 64:
        raise ValueError("Invalid cohort profile version")
    days = privacy.positive_integer(value["observation_days"])
    if days > 32767:
        raise ValueError("Observation window exceeds metadata representation")
    if set(value["q"]) != set(FAMILIES):
        raise ValueError("Explicit family parameters required")
    probabilities = tuple(privacy.ratio(value["q"][f]) for f in FAMILIES)
    if any(not 0 < q < 1 for q in probabilities):
        raise ValueError("Invalid geometric probability")
    start = date.fromisoformat(value["effective_from"])
    if start.day != 1 or start.isoformat() != value["effective_from"]:
        raise ValueError("Canonical profile start required")
    profile = CohortProfile(
        version,
        days,
        probabilities,
        privacy.ratio(value["ceiling_ratio"]),
        start.isoformat(),
    )
    if profile.ceiling <= 1 or any(profile.cost(f) > profile.ceiling for f in FAMILIES):
        raise ValueError("Family exceeds explicit cohort ceiling")
    return profile


def protect_vector(values, *, family, profile):
    if family not in FAMILIES or len(values) != FAMILIES[family]:
        raise ValueError("Invalid fixed vector domain")
    if any(type(x) is not int or x < 0 for x in values):
        raise ValueError("Nonnegative integer inputs required")
    return [x + privacy.discrete_laplace(profile.q(family)) for x in values]


@lru_cache(maxsize=8192)
def sum_noise_pmf(q, cells, z):
    """Exact convolution: sum of cells DL(q) = NB(cells,q)-NB(cells,q).

    For z>=0 its mass is q^z(1-q)^(2c) sum_k P(k)q^(2k), where
    P(k)=C(k+z+c-1,c-1)C(k+c-1,c-1), degree 2c-2.
    Newton's finite differences and sum C(k,j)x^k=x^j/(1-x)^(j+1)
    evaluate the infinite series exactly; no truncated convolution.
    """
    if (
        not isinstance(q, Fraction)
        or not 0 < q < 1
        or type(cells) is not int
        or cells < 1
    ):
        raise ValueError("Invalid exact distribution")
    z, x = abs(z), q * q
    differences = [
        comb(k + z + cells - 1, cells - 1) * comb(k + cells - 1, cells - 1)
        for k in range(2 * cells - 1)
    ]
    series, j = Fraction(0), 0
    while differences:
        series += differences[0] * x**j / (1 - x) ** (j + 1)
        differences = [b - a for a, b in zip(differences, differences[1:])]
        j += 1
    return q**z * (1 - q) ** (2 * cells) * series


@lru_cache(maxsize=128)
def noise_polynomial(q, cells):
    # pmf(z)/q^z is a polynomial of degree cells-1 for integer z>=0.
    values = [sum_noise_pmf(q, cells, z) / q**z for z in range(cells)]
    coefficients = []
    while values:
        coefficients.append(values[0])
        values = [b - a for a, b in zip(values, values[1:])]
    return tuple(coefficients)


def sum_noise_tail(q, cells, radius):
    """Exact P(|sum DL|>radius), summing the infinite polynomial-geometric tail.

    The same Newton series identity as the PMF avoids truncation/approximations
    and remains practical for T's sensitivity-60 integer scale.
    """
    if type(radius) is not int or radius < 0:
        raise ValueError("Nonnegative integer radius required")
    coefficients = noise_polynomial(q, cells)
    start = radius + 1
    values = [
        sum(c * comb(start + k, j) for j, c in enumerate(coefficients))
        for k in range(cells)
    ]
    total, j = Fraction(0), 0
    while values:
        total += values[0] * q**j / (1 - q) ** (j + 1)
        values = [b - a for a, b in zip(values, values[1:])]
        j += 1
    return 2 * q**start * total


@lru_cache(maxsize=128)
def sum_noise_radius(q, cells, tail=Fraction(1, 20)):
    if not 0 < tail < 1:
        raise ValueError("Invalid coverage tail")
    if sum_noise_tail(q, cells, 0) <= tail:
        return 0
    low, high = 0, 1
    while sum_noise_tail(q, cells, high) > tail:
        low, high = high, high * 2
    while high - low > 1:
        middle = (low + high) // 2
        if sum_noise_tail(q, cells, middle) <= tail:
            high = middle
        else:
            low = middle
    return high


def volume_interval(protected_cells, q):
    radius = sum_noise_radius(q, 3)
    total = sum(protected_cells)  # T01 is post-processing, NEVER a fresh draw.
    return {
        "state": "interval",
        "lower": max(0, total - radius),
        "upper": max(0, total + radius),
        "coverage_percent": 95,
    }


def intensity_proportions(cells):
    positive = [max(0, x) for x in cells]
    total = sum(positive)
    if not total:
        return {"state": "insufficient_protected_evidence"}
    # This is a protected point estimate, not a confidence interval.
    basis_points = [x * 10000 // total for x in positive]
    basis_points[-1] += 10000 - sum(basis_points)
    return {
        "state": "estimate",
        "one_question_bp": basis_points[0],
        "two_to_four_bp": basis_points[1],
        "five_plus_bp": basis_points[2],
    }


def fallback_interval(cells, q, *, months=1):
    """Simultaneous cell confidence rectangle, then ratio projection.

    P(both |errors|<=r) >= (39/40)^2 > .95. Withheld reports correspond
    to the full [0,1] confidence set. Selection by width does NOT guarantee
    95% coverage conditional on publication. All decisions use noisy cells.
    Quarterly errors are exact sums of three independent monthly noises.
    """
    r = sum_noise_radius(q, months, Fraction(1, 40))
    a, b = cells
    la, lb = max(0, a - r), max(0, b - r)
    ua, ub = a + r, b + r
    unavailable = {"state": "insufficient_protected_evidence"}
    if ua < 0 or ub < 0 or la + lb <= 0:
        return unavailable
    low, high = Fraction(la, la + ub), Fraction(ua, ua + lb)
    lower = low * 10000 // 1
    upper = -(-high * 10000 // 1)
    if upper - lower > 1500:
        return unavailable
    return {
        "state": "interval",
        "lower_bp": lower,
        "upper_bp": upper,
        "coverage_percent": 95,
        "coverage_scope": "unconditional_with_withholding",
    }


@lru_cache(maxsize=128)
def theme_threshold(q, *, months=1):
    """Union bound <=1% over five truly zero INPUT categories.

    Uses the exact convolution tail; this says nothing about classifier errors.
    Symmetry: P(S>=t)=(1-P(|S|<=t-1))/2.
    """
    return sum_noise_radius(q, months, Fraction(1, 250)) + 1


def recurring_themes(cells, q, *, months=1):
    from apps.conversations.knowledge_gap_domains import CATEGORIES

    threshold = theme_threshold(q, months=months)
    return [
        code
        for code, count in zip(CATEGORIES, cells, strict=True)
        if count >= threshold
    ]
