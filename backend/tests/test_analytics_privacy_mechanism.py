"""Exact distribution/likelihood calculations, plus sampler conformance tests.

The proof is the triangle inequality for ALL integer outputs, not Monte Carlo.
The seeded random source here is explicitly test-only and never installed in app
settings. Finite sampling below checks implementation conformance, not privacy.
"""

from collections import Counter
from fractions import Fraction
from random import Random

import pytest
from apps.institutions.privacy import (
    discrete_laplace,
    noise_radius,
    profile_from_dict,
)

from .privacy_fixtures import test_profile as synthetic_profile


def pmf(q, z):
    return (1 - q) / (1 + q) * q ** abs(z)


def cdf(q, z):
    return q ** (-z) / (1 + q) if z < 0 else 1 - q ** (z + 1) / (1 + q)


@pytest.mark.parametrize("q", [Fraction(1, 2), Fraction(2, 3), Fraction(9, 10)])
def test_exact_normalization_and_geometric_difference_identity(q):
    # Infinite series evaluated exactly; no truncated approximation to total mass.
    assert (1 - q) / (1 + q) * (1 + 2 * q / (1 - q)) == 1
    for z in range(-20, 21):
        # Sum_{j>=0} (1-q)^2 q^(2j+|z|).
        assert (1 - q) ** 2 * q ** abs(z) / (1 - q**2) == pmf(q, z)
        assert cdf(q, z) - cdf(q, z - 1) == pmf(q, z)
        assert pmf(q, z) > 0 and pmf(q, z) == pmf(q, -z)


@pytest.mark.parametrize("sensitivity", [1, 10, 20])
def test_exact_neighbor_likelihood_ratio_and_extremal_tails(sensitivity):
    q = Fraction(9, 10)
    # Triangle inequality: ||z-d|-|z|| <= |d| <= sensitivity. This reduces
    # the proof for infinitely many z to a bound on the integer exponent.
    for delta in range(-sensitivity, sensitivity + 1):
        for z in range(-2 * sensitivity - 1, 2 * sensitivity + 2):
            exponent = abs(z - delta) - abs(z)
            assert -sensitivity <= exponent <= sensitivity
            assert q**sensitivity <= pmf(q, z) / pmf(q, z - delta) <= q**-sensitivity
    assert pmf(q, 0) / pmf(q, -sensitivity) == q**-sensitivity
    # Outside the inspected range the sign is fixed, so the exponent is +/-d
    # identically, proving the same ratio for every remaining integer tail.
    assert pmf(q, 1000) / pmf(q, 1000 - sensitivity) == q**sensitivity


@pytest.mark.parametrize(
    "left,right",
    [
        (29, 30),
        (99, 100),
        (9, 10),
        (99, 100),
        (249, 250),
        (499, 500),
        (999, 1000),
        (4999, 5000),
    ],
)
def test_exact_threshold_event_probabilities_overlap_and_obey_bound(left, right):
    q = Fraction(9, 10)
    for threshold in [10, 30, 100, 250, 500, 1000, 5000]:
        probabilities = [1 - cdf(q, threshold - count - 1) for count in [left, right]]
        assert all(0 < p < 1 for p in probabilities)
        assert q <= probabilities[0] / probabilities[1] <= 1 / q
        assert q <= (1 - probabilities[0]) / (1 - probabilities[1]) <= 1 / q


def test_exact_joint_composition_counts_fallback_and_one_hot_histogram():
    profile = profile_from_dict(synthetic_profile())
    expected = Fraction(1)
    for q, delta in zip(profile.probabilities, profile.sensitivities, strict=True):
        expected *= q**-delta
    assert profile.release_ratio == expected <= profile.release_limit
    # Add/remove one conversation changes at most ONE histogram coordinate.
    assert profile.sensitivities[-1] == 1
    assert expected**2 <= profile.cumulative_limit


@pytest.mark.parametrize("q", [Fraction(0), Fraction(1), Fraction(-1), 0.5])
def test_invalid_noise_parameters_rejected(q):
    with pytest.raises(ValueError):
        discrete_laplace(q)


def test_sampler_unbounded_positive_and_negative_tails_without_retry_cap():
    for expected, draws in [
        (10000, [0] * 10000 + [1, 1]),
        (-10000, [1] + [0] * 10000 + [1]),
    ]:
        values = iter(draws)
        assert (
            discrete_laplace(Fraction(1, 2), randbelow=lambda bound: next(values))
            == expected
        )


def test_production_sampler_uses_secrets_randbelow(monkeypatch):
    from apps.institutions import privacy

    limits = []

    def secure_source(bound):
        limits.append(bound)
        return bound - 1

    monkeypatch.setattr(privacy.secrets, "randbelow", secure_source)
    assert privacy.discrete_laplace(Fraction(2, 3)) == 0
    assert limits == [3, 3]


def test_seeded_sampler_matches_pmf_as_conformance_check_only():
    source = Random(731001)
    q = Fraction(2, 3)
    values = [discrete_laplace(q, randbelow=source.randrange) for _ in range(40000)]
    counts = Counter(values)
    assert abs(sum(values) / len(values)) < 0.07
    for z in range(-8, 9):
        assert abs(counts[z] / len(values) - float(pmf(q, z))) < 0.009


def test_noise_radius_has_exact_tail_bound_not_privacy_delta():
    q = Fraction(9, 10)
    radius = noise_radius(q)
    assert 2 * q ** (radius + 1) / (1 + q) <= Fraction(1, 40)
    assert 2 * q**radius / (1 + q) > Fraction(1, 40)


@pytest.mark.parametrize(
    "change",
    ["missing", "boolean", "q_zero", "q_one", "budget", "clipping", "extra", "version"],
)
def test_profiles_fail_closed_on_missing_invalid_or_underbudgeted_parameters(change):
    profile = synthetic_profile()
    if change == "missing":
        profile["q"].pop("fallback")
    elif change == "boolean":
        profile["c_messages"] = True
    elif change == "q_zero":
        profile["q"]["topics"] = [0, 10]
    elif change == "q_one":
        profile["q"]["topics"] = [10, 10]
    elif change == "budget":
        profile["release_limit_ratio"] = [101, 100]
    elif change == "clipping":
        profile["c_assistant"] = profile["c_messages"] + 1
    elif change == "extra":
        profile["seed"] = "forbidden"
    else:
        profile["reporting_version"] = ""
    with pytest.raises(ValueError):
        profile_from_dict(profile)
