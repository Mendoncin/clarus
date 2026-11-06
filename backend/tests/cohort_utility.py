"""Reproducible exact TEST ONLY utility analysis; no DB/provider calls.

Run with DJANGO_SETTINGS_MODULE=config.settings.test using the isolated launcher.
Decimal rendering is informational; all bounds/decisions come from Fractions.
"""

import json
from decimal import Decimal, localcontext
from fractions import Fraction

from apps.institutions import cohort_privacy as p

from tests.cohort_privacy_fixtures import candidate
from tests.test_cohort_mechanism import exact_selection_bounds


def display(x):
    with localcontext() as ctx:
        ctx.prec = 18
        return str(Decimal(x.numerator) / Decimal(x.denominator))


def evaluate():
    profiles = {}
    for name in ("P1", "P2", "P3"):
        profile = p.profile_from_dict(candidate(name))
        r = p.sum_noise_radius(profile.q("H"), 3)
        t = p.theme_threshold(profile.q("T"))
        tq = p.theme_threshold(profile.q("T"), months=3)
        cost = profile.cost("H") * profile.cost("F") * profile.cost("T")
        profiles[name] = {
            "test_only": True,
            "H_radius": r,
            "H_coverage": display(1 - p.sum_noise_tail(profile.q("H"), 3, r)),
            "H_interval_at_protected_sum_250": [250 - r, 250 + r],
            "F_monthly_cell_radius": p.sum_noise_radius(
                profile.q("F"), 1, Fraction(1, 40)
            ),
            "F_quarterly_cell_radius": p.sum_noise_radius(
                profile.q("F"), 3, Fraction(1, 40)
            ),
            "F_intervals_at_protected_25pct": [
                {
                    "protected_total": n,
                    "monthly": p.fallback_interval(
                        [n // 4, n - n // 4], profile.q("F")
                    ),
                    "quarterly": p.fallback_interval(
                        [n // 4, n - n // 4], profile.q("F"), months=3
                    ),
                }
                for n in (40, 250, 1000, 3000)
            ],
            "T_monthly_threshold_units": t,
            "T_quarterly_threshold_units": tq,
            "T_monthly_joint_zero_input_fp_upper": display(
                5 * p.sum_noise_tail(profile.q("T"), 1, t - 1) / 2
            ),
            "T_quarterly_joint_zero_input_fp_upper": display(
                5 * p.sum_noise_tail(profile.q("T"), 3, tq - 1) / 2
            ),
            "max_cohort_charge_ratio_24_60_120": str(cost),
            "max_cohort_epsilon_informational": display_fraction_log(cost),
        }
    conditional = []
    for a, b in ((0, 20), (10, 30), (50, 150), (0, 250)):
        released, covered, remainder = exact_selection_bounds(a, b)
        conditional.append(
            {
                "synthetic_q": [1, 2],
                "true_cells": [a, b],
                "release_probability_lower": display(released),
                "release_probability_upper": display(released + remainder),
                "conditional_coverage_lower": display(covered / (released + remainder))
                if released
                else None,
                "conditional_coverage_upper": display(
                    min(Fraction(1), (covered + remainder) / released)
                )
                if released
                else None,
                "omitted_probability_upper": display(remainder),
            }
        )
    return {
        "notice": "COMPARATIVE TEST ONLY; P2/W=7 have technical approval, production remains disabled. Candidate ceiling 5 is historical test data, not approved B_max. Decimal strings render exact bounds. Current authoritative closure evidence is cohort_closure_utility; the historical JSON predates the independent-H F correction.",
        "profiles": profiles,
        "conditional_exact_enumeration": conditional,
    }


def display_fraction_log(x):
    with localcontext() as ctx:
        ctx.prec = 18
        return str((Decimal(x.numerator) / Decimal(x.denominator)).ln())


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
