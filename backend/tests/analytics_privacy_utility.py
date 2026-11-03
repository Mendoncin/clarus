"""Reproducible TEST ONLY utility experiment, never imported by application code.

Run: python backend/tests/analytics_privacy_utility.py
All parameters are illustrative, not product-approved. Seeded randomness is
injected into the exact sampler only here. This experiment is NOT a DP proof.
"""

import json
import math
import sys
from collections import Counter
from pathlib import Path
from random import Random
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apps.institutions.disclosure import band_from_protected, interval_from_protected
from apps.institutions.privacy import discrete_laplace, noise_radius, profile_from_dict

from tests.privacy_fixtures import test_profile


def experiment(repetitions=5000):
    profile = profile_from_dict(test_profile())
    source = Random(731019)

    def draw(metric):
        return discrete_laplace(profile.q(metric), randbelow=source.randrange)

    radius_n = noise_radius(profile.q("fallback"))
    radius_d = noise_radius(profile.q("assistant"))
    scenarios = []
    for volume in [20, 150, 2000]:
        errors = {
            key: [] for key in ["conversations", "messages", "assistant", "fallback"]
        }
        bands, rate_states, rate_errors = Counter(), Counter(), []
        theme_published = zero_theme_published = 0
        for _ in range(repetitions):
            perturbations = {key: draw(key) for key in errors}
            for key, noise in perturbations.items():
                errors[key].append(abs(noise))
            result = band_from_protected(volume + perturbations["conversations"])
            bands[result.get("code", result["state"])] += 1
            rate = interval_from_protected(
                2 * volume + perturbations["fallback"],
                10 * volume + perturbations["assistant"],
                numerator_radius=radius_n,
                denominator_radius=radius_d,
            )
            rate_states[rate["state"]] += 1
            if rate["state"] == "interval":
                rate_errors.append(abs(rate["lower_percent"] + 2.5 - 20))
            theme_published += volume // 5 + draw("topics") >= 10
            zero_theme_published += draw("topics") >= 10
        scenarios.append(
            {
                "conversations": volume,
                "bounded_messages": 20 * volume,
                "bounded_assistant": 10 * volume,
                "bounded_fallback": 2 * volume,
                "true_fallback_percent": 20,
                "true_one_category_count": volume // 5,
                "conversation_outputs_fraction": {
                    key: value / repetitions for key, value in sorted(bands.items())
                },
                "fallback_unavailable_fraction": rate_states["insufficient_data"]
                / repetitions,
                "fallback_published_median_midpoint_error_pp": median(rate_errors)
                if rate_errors
                else None,
                "category_recurring_fraction": theme_published / repetitions,
                "zero_category_false_positive_fraction": zero_theme_published
                / repetitions,
                "median_absolute_noise": {
                    key: median(values) for key, values in errors.items()
                },
                "p95_absolute_noise": {
                    key: sorted(values)[int(0.95 * len(values)) - 1]
                    for key, values in errors.items()
                },
            }
        )
    return {
        "scope": "SYNTHETIC TEST ONLY; no production parameter approval; not a privacy proof",
        "repetitions_per_volume": repetitions,
        "seed": "test-experiment-only-731019",
        "profile": profile.as_dict(),
        "epsilon_components": {
            key: delta * math.log(1 / float(q))
            for key, q, delta in zip(
                ["conversations", "messages", "assistant", "fallback", "topics"],
                profile.probabilities,
                profile.sensitivities,
                strict=True,
            )
        },
        "epsilon_release": math.log(float(profile.release_ratio)),
        "epsilon_cumulative_limit": math.log(float(profile.cumulative_limit)),
        "utility_noise_radii": {"fallback": radius_n, "assistant": radius_d},
        "scenarios": scenarios,
    }


if __name__ == "__main__":
    print(json.dumps(experiment(), indent=2))
