"""Exact reference computations for the path tests, written independently of panel_mic.

binom_cdf: the binomial distribution function of a binary-float success probability as an exact Fraction,
by a Horner scheme in a/z with math.comb coefficients (numerics._exact_cdf uses a forward term recurrence).
float_up and float_down: the smallest float at or above, and the largest float at or below, an exact value,
found by stepping with math.nextafter and comparing exactly. zero_count_at_most: whether (1 - q)^n <= delta,
exactly with Fractions for moderate n and with 200-digit decimal logarithms (margin checked) for huge n.
cp_upper_exact_ok: the defining property of a one-sided exact upper limit.
"""
import math
from decimal import Decimal, localcontext
from fractions import Fraction


def binom_cdf(n, k, q):
    """P(X <= k) for X ~ Binomial(n, q), q a float in [0, 1], as an exact Fraction."""
    if k < 0:
        return Fraction(0)
    if k >= n:
        return Fraction(1)
    a, b = Fraction(q).as_integer_ratio()
    z = b - a
    # h_j = sum_{i=j..k} C(n, i) a^(i-j) z^(k-i), so h_0 z^(n-k) = sum_{i<=k} C(n, i) a^i z^(n-i).
    h, zp = math.comb(n, k), 1
    for j in range(k - 1, -1, -1):
        zp *= z
        h = math.comb(n, j) * zp + a * h
    return Fraction(h * z ** (n - k), b ** n)


def binom_sf(n, k, q):
    """P(X >= k) as an exact Fraction."""
    return 1 - binom_cdf(n, k - 1, q)


def float_up(value):
    """Smallest float >= value (value: Fraction, Decimal, int or float)."""
    x = Fraction(value)
    f = float(x)
    while Fraction(f) < x:
        f = math.nextafter(f, math.inf)
    while Fraction(math.nextafter(f, -math.inf)) >= x:
        f = math.nextafter(f, -math.inf)
    return f


def float_down(value):
    """Largest float <= value."""
    x = Fraction(value)
    f = float(x)
    while Fraction(f) > x:
        f = math.nextafter(f, -math.inf)
    while Fraction(math.nextafter(f, math.inf)) <= x:
        f = math.nextafter(f, math.inf)
    return f


def zero_count_at_most(n, q, delta):
    """(1 - q)^n <= delta for floats q in (0, 1), delta in (0, 1), and n >= 0."""
    if n <= 20000:
        return (1 - Fraction(q)) ** n <= Fraction(delta)
    with localcontext() as ctx:
        ctx.prec = 200
        one_minus_q = Decimal(1) - Decimal(q)        # exact: q is dyadic with fewer than 200 digits
        lhs = Decimal(n) * one_minus_q.ln()
        rhs = Decimal(delta).ln()
        gap = lhs - rhs
        assert abs(gap) > Decimal('1e-150'), 'decimal oracle cannot resolve this case'
        return gap <= 0


def exact_zero_count_minimum(q, delta, start=1):
    """Smallest n >= start with (1 - q)^n <= delta, by exact integer arithmetic (moderate n only):
    with 1 - q = a/b and delta = c/d, (1 - q)^n <= delta exactly when a^n d <= c b^n."""
    a, b = (1 - Fraction(q)).as_integer_ratio()
    c, d = Fraction(delta).as_integer_ratio()
    n, power_a, power_b = start, a ** start, b ** start
    while power_a * d > c * power_b:
        n += 1
        power_a *= a
        power_b *= b
    return n


def exact_thresholds(n, q, alpha):
    """(W, B) for X ~ Binomial(n, q): W is the largest c with P(X <= c) <= alpha (-1 if none) and B the smallest
    a >= 1 with P(X >= a) < alpha (n + 1 if none), from one exact pass over the integer terms (small n)."""
    a, b = Fraction(q).as_integer_ratio()
    z = b - a
    c, d = Fraction(alpha).as_integer_ratio()
    total = b ** n
    cdf, running, power_a = [], 0, 1
    for j in range(n + 1):
        running += math.comb(n, j) * power_a * z ** (n - j)
        cdf.append(running)
        power_a *= a
    w = max((k for k in range(n + 1) if cdf[k] * d <= c * total), default=-1)
    # P(X >= a) = 1 - P(X <= a - 1) < alpha  <=>  (total - cdf[a - 1]) d < c total
    big_b = min((k for k in range(1, n + 1) if (total - cdf[k - 1]) * d < c * total), default=n + 1)
    return w, big_b


def exact_within_count(n, q, alpha, seed):
    """W for large n: the largest c with P(X <= c) <= alpha, found from a float seed by exact verification."""
    c = seed
    while c >= 0 and binom_cdf(n, c, q) > Fraction(alpha):
        c -= 1
    while c + 1 <= n and binom_cdf(n, c + 1, q) <= Fraction(alpha):
        c += 1
    return c


def cp_upper_exact_ok(k, n, upper, alpha):
    """A one-sided upper limit u for k of n satisfies P(X <= k; n, u) <= alpha (exact)."""
    return binom_cdf(n, k, upper) <= Fraction(alpha)
