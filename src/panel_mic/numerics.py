"""Exact-distribution formulas with directed checks for reported guarantees.

SciPy supplies inverse seeds. Confidence bounds, the count cutoffs of the rule and
zero-count sample minima use directed arithmetic.
"""
import math
import struct
from decimal import Decimal, localcontext, ROUND_FLOOR, ROUND_CEILING
from fractions import Fraction
from functools import lru_cache
from scipy.stats import binom, beta
from .models import integer, real
from .errors import ValidationError

def probability(value,name):
    return real(value,name,minimum=0,maximum=1,open_min=True,open_max=True)

def error_probability(value,name='alpha'):
    return real(value,name,minimum=0,maximum=.5,open_min=True,open_max=True)

def _exact_cdf(k,n,q):
    """Exact arithmetic on the supplied binary float, only near small-sample ties."""
    if k<0: return Fraction(0)
    if k>=n: return Fraction(1)
    a,b=q.as_integer_ratio(); z=b-a
    term=z**n; total=term
    for j in range(1,k+1):
        term=term*(n-j+1)*a//(j*z)
        total+=term
    return Fraction(total,b**n)

def _cdf_at_most(k,n,q,alpha):
    if k==0:
        return _cdf_relation(n,k,q,alpha) == -1
    value=float(binom.cdf(k,n,q))
    guard=1e-11*alpha
    if abs(value-alpha)>guard: return value<=alpha
    if n<=10000: return _exact_cdf(k,n,q)<=Fraction(alpha)
    return value<alpha-guard  # abstain on an unresolved numerical boundary

def excess_tail_significant(k,n,q,alpha):
    """Strict upper-tail test, with exact comparison near small-sample ties."""
    value=float(binom.sf(k-1,n,q));guard=1e-11*alpha
    if abs(value-alpha)>guard: return value<alpha
    if n<=10000: return 1-_exact_cdf(k-1,n,q)<Fraction(alpha)
    return value<alpha-guard

def binomial_cutoff(n,q,alpha):
    n=integer(n,'n',1); q=probability(q,'q'); alpha=error_probability(alpha)
    return _cutoff(n,q,alpha)

@lru_cache(maxsize=8192)
def _cutoff(n,q,alpha):
    if not _cdf_at_most(0,n,q,alpha):
        return None
    lo,hi=0,n
    while lo<hi:
        mid=(lo+hi+1)//2
        if _cdf_at_most(mid,n,q,alpha): lo=mid
        else: hi=mid-1
    return lo

def _decimal_integer_power(base, exponent):
    """Positive integer power using only the active directed multiplications."""
    value=Decimal(1)
    while exponent:
        if exponent & 1:value*=base
        exponent//=2
        if exponent:base*=base
    return value


def _decimal_cdf_bounds(n,k,q):
    """Enclose a positive binomial sum without an absolute probability margin."""
    dq=Decimal.from_float(q)
    with localcontext() as ctx:
        ctx.prec=100;ctx.rounding=ROUND_FLOOR;complement_lower=1-dq
    with localcontext() as ctx:
        ctx.prec=100;ctx.rounding=ROUND_CEILING;complement_upper=1-dq
    bounds=[]
    for rounding,base,denominator in (
        (ROUND_FLOOR,complement_lower,complement_upper),
        (ROUND_CEILING,complement_upper,complement_lower)):
        with localcontext() as ctx:
            ctx.prec=100;ctx.rounding=rounding
            term=_decimal_integer_power(base,n);value=term
            for j in range(1,k+1):
                term=term*Decimal(n-j+1)*dq/Decimal(j)/denominator
                value+=term
            bounds.append(value)
    return bounds[0],min(Decimal(1),bounds[1])


def _cdf_relation(n,k,q,level):
    """Return -1 for CDF <= level, +1 for CDF > level, or None if unresolved.

    Equality belongs to the acceptance set. The zero-count version is shared
    by minimum_reference and binomial_cutoff, including n above 10000.
    """
    if k<0 or (q==1 and k<n):return -1
    if k>=n or q==0:return 1 if level<1 else -1
    if k>100000:return None
    lower,upper=_decimal_cdf_bounds(n,k,q)
    exact_level=Decimal.from_float(level)
    if upper<=exact_level:return -1
    if lower>exact_level:return 1
    if n<=10000:
        return -1 if _exact_cdf(k,n,q)<=Fraction(level) else 1
    return None


def _tail_relation(n,k,q,level):
    """Return -1 for P(X >= k) <= level, +1 for P(X >= k) > level, or None if unresolved.

    For 1 <= k <= min(n, 100001) and 0 <= q < 1; equality belongs to the
    acceptance set, as in _cdf_relation. Exact arithmetic decides near a tie up
    to n = 10000.
    """
    lower,upper=_decimal_cdf_bounds(n,k-1,q)
    complement=1-Fraction(level)
    if Fraction(lower)>=complement:return -1
    if Fraction(upper)<complement:return 1
    if n<=10000:
        return -1 if _exact_cdf(k-1,n,q)>=complement else 1
    return None


def minimum_reference(q,delta=.05):
    q=real(q,'q',minimum=0,maximum=1,open_max=True); delta=error_probability(delta,'delta')
    if q==0: return None
    value=math.log(delta)/math.log1p(-q)
    if value>2**53-1: return None
    n=max(1,math.ceil(value))
    # Logs are only a seed: their rounded equality can be off by one.
    # Never report an exact minimum without proving both sides of the boundary.
    for _ in range(128):
        relation=_cdf_relation(n,0,q,delta)
        if relation is None:return None
        if relation==1:
            if n==2**53-1:return None
            n+=1
            continue
        if n==1:return n
        previous=_cdf_relation(n-1,0,q,delta)
        if previous is None:return None
        if previous==1:return n
        n-=1
    return None

def _count_pair(k,n,alpha):
    n=integer(n,'n',1); k=integer(k,'k'); alpha=error_probability(alpha)
    if k>n: raise ValidationError('k cannot exceed n')
    return k,n,alpha

def _cp_upper_seed(k,n,alpha):
    """Unverified inverse seed; never expose it as a confidence bound."""
    if k==0: return -math.expm1(math.log(alpha)/n)
    return float(beta.isf(alpha,k+1,n-k))


def _float_index(x):
    """Order-preserving position of a float in [0, 1] among the floats (its bit pattern as an unsigned integer).
    Negative floats, floats above 1, infinities and NaN all lie above the position of 1."""
    return int.from_bytes(struct.pack('<d',x),'little')


def _index_float(i):
    (x,)=struct.unpack('<d',i.to_bytes(8,'little'))
    return x


_ONE=_float_index(1.)


def _as_is(t):
    """Position of a float for cp_upper: its bit pattern (0 is 0.0, _ONE is 1.0)."""
    return t


def _mirrored(t):
    """Position of a float for cp_lower: _ONE minus its bit pattern (0 is 1.0, _ONE is 0.0)."""
    return _ONE-t


def _extreme(proven,seed,to):
    """The float next to the boundary on the proven side, by exact comparisons only.

    Positions t run from 0, the end of [0, 1] where no float is a bound, to _ONE,
    the end where every float is one; to (_as_is or _mirrored) maps a bit pattern
    to its position and back. The ends are known and never compared. proven(q)
    is True only for a proven bound (False also when unresolved). From the seed
    the search gallops by 1, 2, 4, ... floats until the comparison changes side,
    then bisects; at most 126 comparisons, whatever the seed (a seed outside
    (0, 1), infinite or not a number leaves all of [0, 1] to bisect, 62
    comparisons). The returned float is a proven bound or the end _ONE; it is
    the extreme one when every comparison on the way resolves.
    """
    bad,good=0,_ONE
    t=to(_float_index(seed))
    if bad<t<good:
        width=1
        if proven(_index_float(to(t))):
            good=t
            while good>width and proven(_index_float(to(good-width))):   # bad is still the end 0
                good-=width;width*=2
            bad=max(bad,good-width)
        else:
            bad=t
            while good-bad>width and not proven(_index_float(to(bad+width))):
                bad+=width;width*=2
            good=min(good,bad+width)
    while good-bad>1:
        mid=(good+bad)//2
        if proven(_index_float(to(mid))):good=mid
        else:bad=mid
    return _index_float(to(good))


def cp_upper(k,n,alpha):
    """Conservative one-sided CP bound verified by directed CDF inversion.

    The result is the smallest float u with P(X <= k; n, u) <= alpha, every
    comparison exact (_extreme, from the inverse seed; at most 126 comparisons).
    A rounded beta quantile, even with one added ULP, is not a certificate.
    Above n = 10000 a comparison can stay unresolved near an exact tie; it then
    counts as not proven, and the result is the smallest proven bound, valid but
    possibly above the smallest valid float. For k = n, or outside the directed
    regime (k > 100000), return the valid uninformative upper bound 1.
    """
    k,n,alpha=_count_pair(k,n,alpha)
    return _cp_upper(k,n,alpha)


@lru_cache(maxsize=8192)
def _cp_upper(k,n,alpha):
    if k==n or k>100000:return 1.
    return _extreme(lambda q:_cdf_relation(n,k,q,alpha)==-1,_cp_upper_seed(k,n,alpha),_as_is)


def _cp_lower_seed(k,n,alpha):
    """Unverified inverse seed; never expose it as a confidence bound."""
    return float(beta.ppf(alpha,k,n-k+1))


def cp_lower(k,n,alpha):
    """Conservative lower CP bound verified by directed tail inversion.

    The result is the largest float l with P(X >= k; n, l) <= alpha, every
    comparison exact (_extreme, from the inverse seed; at most 126
    comparisons). Above n = 10000 a comparison can stay unresolved near an
    exact tie; it then counts as not proven, and the result is the largest
    proven bound, valid but possibly below the largest valid float. For k = 0,
    or k > 100001 (the tail would sum more than 100000 terms), return the valid
    uninformative lower bound 0.
    """
    k,n,alpha=_count_pair(k,n,alpha)
    if k==0: return 0.
    return _cp_lower(k,n,alpha)


@lru_cache(maxsize=8192)
def _cp_lower(k,n,alpha):
    if k>100001:return 0.
    return _extreme(lambda q:_tail_relation(n,k,q,alpha)==-1,_cp_lower_seed(k,n,alpha),_mirrored)
