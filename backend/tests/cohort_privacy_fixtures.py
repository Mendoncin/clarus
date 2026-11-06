"""TEST ONLY candidates. Rational q rounds upward: actual epsilon <= target.

P2/W now have technical approval; no production profile is installed.
The ceiling 5 is retained ONLY for historical comparative/regression fixtures.
Use cohort_privacy.p2_profile() for the approved exact H*F*T ceiling.
Decimal exp constructs comparative fixtures, never authorizes a release.
"""

from decimal import ROUND_CEILING, Decimal, localcontext

from apps.institutions.cohort_privacy import MECHANISM, PARTITION


def candidate(name="P2"):
    eps = {
        "P1": ("0.2", "0.1", "0.2"),
        "P2": ("0.3", "0.2", "0.3"),
        "P3": ("0.5", "0.5", "0.5"),
    }[name]
    q = {}
    with localcontext() as ctx:
        ctx.prec = 70
        for family, epsilon, sensitivity in zip("HFT", eps, (1, 1, 60), strict=True):
            numerator = int(
                ((-Decimal(epsilon) / sensitivity).exp() * 10**10).to_integral_value(
                    rounding=ROUND_CEILING
                )
            )
            q[family] = [numerator, 10**10]
    return {
        "version": f"TEST-ONLY-{name}",
        "observation_days": 7,
        "q": q,
        "ceiling_ratio": [5, 1],
        "effective_from": "2026-10-01",
        "partition": PARTITION,
        "mechanism": MECHANISM,
        "taxonomy_version": 2,
    }
