"""Conditional binomial arithmetic for legacy/nonblocking diagnostics, not G gates.

Decimal bisection renders the inverse binomial bounds; gates evaluate exact
finite binomial tails at legacy rational thresholds, without rounding. Sampling
independence and representativeness are not established by these calculations.
No normal approximation and no external statistical dependency.
"""

from decimal import Decimal, localcontext
from fractions import Fraction

ALPHA = Fraction(1, 20)


def _validate(k, n):
    if type(k) is not int or type(n) is not int or not 0 <= k <= n <= 100000:
        raise ValueError("Invalid binomial observations")


def binomial_cdf_exact(k, n, p):
    if k < 0:
        return Fraction(0)
    if k >= n:
        return Fraction(1)
    a, b = p.numerator, p.denominator
    # Integer arithmetic, one exact common denominator.
    term = (b - a) ** n
    total = term
    for j in range(k):
        term = term * (n - j) * a // ((j + 1) * (b - a))
        total += term
    return Fraction(total, b**n)


def lower_meets(k, n, target):
    _validate(k, n)
    return n > 0 and k > 0 and 1 - binomial_cdf_exact(k - 1, n, target) <= ALPHA


def upper_meets(k, n, target):
    _validate(k, n)
    return n > 0 and binomial_cdf_exact(k, n, target) <= ALPHA


def clopper_pearson(k, n):
    """Both ONE-SIDED 95% bounds; not a two-sided 95% interval."""
    _validate(k, n)
    if not n:
        return dict(lower=None, upper=None)

    def cdf(x, count):
        if count < 0:
            return Decimal(0)
        if count >= n:
            return Decimal(1)
        term = (1 - x) ** n
        total = term
        for j in range(count):
            term *= Decimal(n - j) * x / (Decimal(j + 1) * (1 - x))
            total += term
        return total

    with localcontext() as ctx:
        ctx.prec = 60
        alpha = Decimal(1) / 20

        def root(count, tail):
            low, high = Decimal(0), Decimal(1)
            for _ in range(180):
                middle = (low + high) / 2
                probability = cdf(1 - middle, n - count) if tail else cdf(middle, count)
                if (probability < alpha) == tail:
                    low = middle
                else:
                    high = middle
            return (low + high) / 2

        lower = Decimal(0) if k == 0 else root(k, True)
        upper = Decimal(1) if k == n else root(k, False)
        return dict(lower=str(lower), upper=str(upper))


def kappa(pairs, labels):
    n = len(pairs)
    if not n:
        return None
    observed = Fraction(sum(a == b for a, b in pairs), n)
    expected = sum(
        Fraction(
            sum(a == label for a, b in pairs) * sum(b == label for a, b in pairs), n * n
        )
        for label in labels
    )
    return None if expected == 1 else (observed - expected) / (1 - expected)
