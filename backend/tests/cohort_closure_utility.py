"""Seeded P2 utility experiment; exact math and simulation are reported separately.

No DB/provider calls. The inverse geometric sampler below is SIMULATION ONLY;
production retains the exact secrets/rational sampler. Run as tests.cohort_closure_utility.
"""

import json
import math
import random
from decimal import Decimal, localcontext
from fractions import Fraction

from apps.institutions import cohort_privacy as p


def evaluate(*, trials=20000, seed=19004):
    profile = p.p2_profile()
    rng = random.Random(seed)

    def dl(q):
        logq = math.log(float(q))
        return int(math.log1p(-rng.random()) / logq) - int(
            math.log1p(-rng.random()) / logq
        )

    def quantile95(values):
        return sorted(values)[math.ceil(len(values) * 0.95) - 1]

    h_results = []
    # Simplex corners, edges, balanced and asymmetric: no universal MC claim.
    for cells in (
        [250, 0, 0],
        [0, 250, 0],
        [0, 0, 250],
        [125, 125, 0],
        [84, 83, 83],
        [200, 25, 25],
        [25, 100, 125],
    ):
        errors, published_errors = [], []
        for _ in range(trials):
            noisy = [n + dl(profile.q("H")) for n in cells]
            result = p.intensity_proportions(
                noisy
            )  # Assess error including below gate.
            error = max(
                abs(result[k] / 10000 - n / 250)
                for k, n in zip(
                    ("one_question_bp", "two_to_four_bp", "five_plus_bp"),
                    cells,
                    strict=True,
                )
            )
            errors.append(error)
            if sum(noisy) >= p.intensity_gate(profile.q("H")):
                published_errors.append(error)
        h_results.append(
            dict(
                cells=cells,
                worst_cell_p95=quantile95(errors),
                published_worst_cell_p95=quantile95(published_errors),
                published=len(published_errors),
                trials=trials,
            )
        )
    f_results = []
    for n in (605, 750, 1000):
        for rho in (Fraction(4, 5), Fraction(1)):
            for rate in (Fraction(0), Fraction(1, 4), Fraction(1, 2), Fraction(1)):
                answered = int(n * rho)
                a = int(answered * rate)
                b = answered - a
                published = narrow = covered = 0
                for _ in range(trials):
                    h = n + sum(dl(profile.q("H")) for _ in range(9))
                    if h < p.fallback_gate(profile.q("F")):
                        continue
                    f = [
                        a + sum(dl(profile.q("F")) for _ in range(3)),
                        b + sum(dl(profile.q("F")) for _ in range(3)),
                    ]
                    interval = p.fallback_interval(f, profile.q("F"), months=3)
                    published += 1
                    narrow += interval["width_bp"] <= 1500
                    covered += (
                        interval["lower_bp"] * answered
                        <= a * 10000
                        <= interval["upper_bp"] * answered
                    )
                f_results.append(
                    dict(
                        n=n,
                        rho=str(rho),
                        true_cells=[a, b],
                        trials=trials,
                        published=published,
                        narrow_fraction=narrow / published,
                        conditional_coverage_empirical=covered / published,
                    )
                )
    rh = p.sum_noise_radius(profile.q("H"), 3)
    threshold = p.theme_threshold(profile.q("T"), months=3)
    bound = 5 * p.sum_noise_tail(profile.q("T"), 3, threshold - 1) / 2
    with localcontext() as ctx:
        ctx.prec = 20
        t_display = str(Decimal(bound.numerator) / Decimal(bound.denominator))
    return dict(
        notice="Exact rational guarantees below; seeded Monte Carlo assesses listed scenarios only. rho>=.8 is an assumption, not an institutional guarantee. No product-wide or person-level DP claim.",
        seed=seed,
        utility_version=p.UTILITY_VERSION,
        q={f: str(profile.q(f)) for f in "HFT"},
        exact=dict(
            ceiling_ratio=str(profile.ceiling),
            H_gate=p.intensity_gate(profile.q("H")),
            F_gate=p.fallback_gate(profile.q("F")),
            H_radius=rh,
            H_coverage=str(1 - p.sum_noise_tail(profile.q("H"), 3, rh)),
            H_half_width_fraction_at_N250=str(Fraction(rh, 250)),
            F_radius_quarter=p.sum_noise_radius(profile.q("F"), 3, Fraction(1, 40)),
            F_rectangle_coverage_lower=str(
                (
                    1
                    - p.sum_noise_tail(
                        profile.q("F"),
                        3,
                        p.sum_noise_radius(profile.q("F"), 3, Fraction(1, 40)),
                    )
                )
                ** 2
            ),
            T_threshold_quarter=threshold,
            T_family_false_positive_exact_formula="5 * P(|sum_3 DL(q_T)| > threshold-1) / 2 <= 1/100",
            T_family_false_positive_upper_informational=t_display,
        ),
        H_monte_carlo=h_results,
        F_monte_carlo=f_results,
    )


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
