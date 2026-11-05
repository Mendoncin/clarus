"""Independent finite-series checks and exact rational probability bounds."""

from fractions import Fraction
from math import comb

import pytest
from apps.institutions import cohort_privacy as p

from .cohort_privacy_fixtures import candidate


@pytest.mark.parametrize("q", [Fraction(1, 2), Fraction(4, 5)])
@pytest.mark.parametrize("z", [0, 1, 4, 20])
def test_exact_distribution_matches_independent_formula_and_series(q, z):
    c = (1 - q) / (1 + q)
    assert p.sum_noise_pmf(q, 1, z) == c * q**z
    assert p.sum_noise_pmf(q, 2, z) == c * c * q**z * (z + 1 + 2 * q * q / (1 - q * q))
    # Independent NB autocorrelation partial sum with a rigorous remainder.
    for n in (3, 6):
        terms = [
            comb(k + z + n - 1, n - 1)
            * comb(k + n - 1, n - 1)
            * q ** (2 * k + z)
            * (1 - q) ** (2 * n)
            for k in range(101)
        ]
        ratio = terms[-1] / terms[-2]  # Successive ratios decrease toward q^2.
        assert ratio < 1
        exact = p.sum_noise_pmf(q, n, z)
        assert sum(terms) <= exact <= sum(terms) + terms[-1] * ratio / (1 - ratio)
    for n in (1, 2, 3, 6):
        # Independently accumulate the finite central mass; the tail evaluator
        # must exactly equal its complement, including radius zero.
        central = p.sum_noise_pmf(q, n, 0) + 2 * sum(
            p.sum_noise_pmf(q, n, k) for k in range(1, z + 1)
        )
        assert p.sum_noise_tail(q, n, z) == 1 - central


@pytest.mark.parametrize("name", ["P1", "P2", "P3"])
def test_h_exact_radius_minimal_coverage_and_n250(name):
    profile = p.profile_from_dict(candidate(name))
    q = profile.q("H")
    r = p.sum_noise_radius(q, 3)
    mass = p.sum_noise_pmf(q, 3, 0) + 2 * sum(
        p.sum_noise_pmf(q, 3, z) for z in range(1, r + 1)
    )
    assert mass >= Fraction(95, 100)
    assert mass - 2 * p.sum_noise_pmf(q, 3, r) < Fraction(95, 100)
    interval = p.volume_interval([84, 83, 83], q)
    assert interval["lower"] == 250 - r and interval["upper"] == 250 + r
    assert r <= 25
    if name == "P1":
        assert r == 25  # Boundary utility target at N=250, exact sum of 3 noises.


def test_vector_calibration_and_t_scaled_sensitivity(monkeypatch):
    profile = p.profile_from_dict(candidate())
    draws = []
    monkeypatch.setattr(p.privacy, "discrete_laplace", lambda q: draws.append(q) or 2)
    assert p.protect_vector([1, 2, 3], family="H", profile=profile) == [3, 4, 5]
    assert draws == [profile.q("H")] * 3
    assert profile.cost("H") == 1 / profile.q("H")  # Not cubed.
    assert profile.cost("T") == (1 / profile.q("T")) ** 60
    assert p.volume_interval([3, 4, 5], profile.q("H"))["lower"] == 0
    assert len(draws) == 3  # Total post-processing performs no extra draw.


@pytest.mark.parametrize(
    "cells", [[-1, 0], [0, 0], [-50, 300], [100, 100], [1000, 9000]]
)
def test_f_interval_uses_protected_rectangle(cells):
    q = Fraction(4, 5)
    result = p.fallback_interval(cells, q)
    if result["state"] == "interval":
        assert 0 <= result["lower_bp"] <= result["upper_bp"] <= 10000
        assert result["upper_bp"] - result["lower_bp"] <= 1500
    else:
        assert result == {"state": "insufficient_protected_evidence"}


def exact_selection_bounds(a, b, q=Fraction(1, 2), radius=16):
    """Exhaustive finite support with exact mass and explicit omitted remainder.

    For each integer pair in [-r,r]^2 use common-denominator integer weights.
    Remainder bounds BOTH released probability and joint coverage probability.
    """
    den, num = q.denominator, q.numerator
    weights = {
        z: num ** abs(z) * den ** (radius - abs(z)) for z in range(-radius, radius + 1)
    }
    factor = ((1 - q) / (1 + q)) ** 2 / den ** (2 * radius)
    released, covered = 0, 0
    truth = Fraction(a, a + b)
    for za, wa in weights.items():
        for zb, wb in weights.items():
            result = p.fallback_interval([a + za, b + zb], q)
            if result["state"] == "interval":
                released += wa * wb
                if (
                    Fraction(result["lower_bp"], 10000)
                    <= truth
                    <= Fraction(result["upper_bp"], 10000)
                ):
                    covered += wa * wb
    mass = sum(weights.values()) ** 2 * factor
    return released * factor, covered * factor, 1 - mass


@pytest.mark.parametrize("a,b", [(0, 20), (10, 30), (50, 150), (0, 250)])
def test_f_unconditional_coverage_and_conditional_bounds(a, b):
    q = Fraction(1, 2)
    r = p.sum_noise_radius(q, 1, Fraction(1, 40))
    tail = 2 * q ** (r + 1) / (1 + q)
    assert (1 - tail) ** 2 >= Fraction(95, 100)
    released, covered, remainder = exact_selection_bounds(a, b)
    # Withheld confidence set is [0,1]. Rigorous unconditional lower bound.
    assert 1 - released + covered - remainder >= Fraction(95, 100)
    if released:
        lower = covered / (released + remainder)
        upper = min(Fraction(1), (covered + remainder) / released)
        assert 0 <= lower <= upper <= 1
        if (a, b) == (10, 30):
            # A rigorous selection counterexample: unconditional validity does
            # not imply conditional coverage, even remotely near 95%.
            assert upper < Fraction(7, 100)
    # No inference that this conditional lower bound must be >=95%.


def test_t_joint_zero_input_false_positive_bound_exact():
    # Test a rational q cheaply; candidate T q uses the SAME proven formula.
    q = Fraction(9, 10)
    for months in (1, 3):
        threshold = p.theme_threshold(q, months=months)
        mass = p.sum_noise_pmf(q, months, 0) + 2 * sum(
            p.sum_noise_pmf(q, months, z) for z in range(1, threshold)
        )
        assert 5 * (1 - mass) / 2 <= Fraction(1, 100)
        assert p.recurring_themes([threshold] * 5, q, months=months)
        assert "unknown" not in p.recurring_themes([threshold] * 5, q, months=months)
