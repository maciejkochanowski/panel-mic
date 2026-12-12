"""Exact counting rules for upper MIC percentiles (independent re-implementation)."""
import math
from scipy.stats import beta, binom

ALPHA = 0.025  # per tail


def cp_lower(x, n, a=ALPHA):
    return 0.0 if x == 0 else beta.ppf(a, x, n - x + 1)


def cp_upper(x, n, a=ALPHA):
    return 1.0 if x == n else beta.ppf(1 - a, x + 1, n - x)


def decision(A, M, n, p, a=ALPHA):
    """A definite exceedances, M ambiguous; returns 'within', 'above' or 'unresolved'."""
    tol = 1 - p
    if cp_upper(A + M, n, a) <= tol:
        return "within"
    if cp_lower(A, n, a) > tol:
        return "above"
    return "unresolved"


def max_possible_for_within(n, p, a=ALPHA):
    """Largest A+M that still allows 'within'; None if impossible."""
    best = None
    for k in range(n + 1):
        if cp_upper(k, n, a) <= 1 - p:
            best = k
        else:
            break
    return best


def min_definite_for_above(n, p, a=ALPHA):
    for k in range(n + 1):
        if cp_lower(k, n, a) > 1 - p:
            return k
    return None


def ordered_categories(hist):
    """hist: list of (sign, mic, count) -> list of category labels in rank order."""
    order = sorted(hist, key=lambda r: (r[1], {"<=": 0, "=": 1, ">": 2}[r[0]]))
    out = []
    for s, m, c in order:
        out += [(s, m)] * c
    return out


def label(cat):
    s, m = cat
    mm = ("%g" % m)
    return {"<=": "≤" + mm, "=": mm, ">": ">" + mm}[s]


def sample_percentile(hist, p):
    cats = ordered_categories(hist)
    n = len(cats)
    r = math.ceil(n * p - 1e-12)
    return cats[r - 1]


def rank_set(hist, p, a=ALPHA):
    """Distribution-free rank interval [X_(L), X_(H)] for the population p-quantile."""
    cats = ordered_categories(hist)
    n = len(cats)
    L = int(binom.ppf(a, n, p))
    H = int(binom.ppf(1 - a, n, p)) + 1
    lo = cats[L - 1] if L >= 1 else ("open", -1)
    hi = cats[H - 1] if H <= n else ("open", 1e9)
    return L, H, lo, hi


def rank_set_coverage(n, p, a=ALPHA):
    L = int(binom.ppf(a, n, p))
    H = int(binom.ppf(1 - a, n, p)) + 1
    # P(X_(L) <= Q < X_(H)) for continuous: P(L <= Bin(n,p) < H)
    return L, H, binom.cdf(H - 1, n, p) - binom.cdf(L - 1, n, p)


def n_min(p, a=ALPHA):
    """Smallest n for which a 'within' decision is possible (A + M = 0)."""
    return math.ceil(math.log(a) / math.log(p))


def cause(A, M, n, p, a=ALPHA):
    """Decision with the cause of an unresolved result.

    'unresolved: too few isolates' when n is below n_min(p): no panel and no count can give 'within';
    only more isolates can help. 'unresolved: readings above U' otherwise (readings above or unclear at U)."""
    d = decision(A, M, n, p, a)
    if d != 'unresolved':
        return d
    return 'unresolved: too few isolates' if n < n_min(p, a) else 'unresolved: readings above U'
