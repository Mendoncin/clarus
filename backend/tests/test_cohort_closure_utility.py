"""Reproducible utility targets, not Monte Carlo proofs of privacy or coverage."""

from fractions import Fraction

import pytest
from apps.institutions import cohort_privacy as p

from .cohort_closure_utility import evaluate


@pytest.fixture(scope="module")
def utility():
    return evaluate(trials=12000)


def test_exact_t01_p2_volume_target_and_t_false_positive():
    profile = p.p2_profile()
    r = p.sum_noise_radius(profile.q("H"), 3)
    assert Fraction(r, 250) <= Fraction(1, 10)
    assert 1 - p.sum_noise_tail(profile.q("H"), 3, r) >= Fraction(95, 100)
    for months in (1, 3):
        t = p.theme_threshold(profile.q("T"), months=months)
        assert 5 * p.sum_noise_tail(profile.q("T"), months, t - 1) / 2 <= Fraction(
            1, 100
        )


def test_p2_h_worst_cell_p95_in_listed_n250_scenarios(utility):
    for row in utility["H_monte_carlo"]:
        assert row["worst_cell_p95"] <= 0.05, row
        assert row["published_worst_cell_p95"] <= 0.05, row


def test_p2_f_width_target_in_listed_volume_answered_share_scenarios(utility):
    for row in utility["F_monte_carlo"]:
        assert row["published"] > 4000, row
        assert row["narrow_fraction"] >= 0.95, row
        # Exact proof is in the mechanism tests; MC has sampling error.
        assert row["conditional_coverage_empirical"] >= 0.94, row
