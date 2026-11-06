"""Read-only verification of F04's pre-closure v2 snapshots.

Never emits the old selective F interval or changes stored snapshots/releases.
This verifier preserves provenance; current output is recomputed from protected
cells with the corrected utility policy, without sampling or a budget charge.
"""

from fractions import Fraction

from . import cohort_privacy as p


def legacy_payload(family, cells, profile):
    if family == "H":
        volume = p.volume_interval(cells, profile.q("H"))
        volume.pop("coverage_scope")
        volume.pop("limited_utility")
        return {
            "conversations_started": volume,
            "question_intensity": p.intensity_proportions(cells),
        }
    if family == "F":
        r = p.sum_noise_radius(profile.q("F"), 1, Fraction(1, 40))
        a, b = cells
        la, lb = max(0, a - r), max(0, b - r)
        ua, ub = a + r, b + r
        unavailable = {"state": "insufficient_protected_evidence"}
        if ua < 0 or ub < 0 or la + lb <= 0:
            return unavailable
        low, high = Fraction(la, la + ub), Fraction(ua, ua + lb)
        lower, upper = low * 10000 // 1, -(-high * 10000 // 1)
        if upper - lower > 1500:
            return unavailable
        return {
            "state": "interval",
            "lower_bp": lower,
            "upper_bp": upper,
            "coverage_percent": 95,
            "coverage_scope": "unconditional_with_withholding",
        }
    return None
