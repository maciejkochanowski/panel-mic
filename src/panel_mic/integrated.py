"""The counting rule of the article: is a MIC percentile at or below a tested concentration, above it,
or unresolved? Exact two-sided limits for the proportion above the concentration (2.5% in each tail by default).

Guarantees hold for a fixed number of independent, representative isolates (IID).
"""
from fractions import Fraction
from scipy.stats import binom
from .models import Reference, real
from .numerics import binomial_cutoff, excess_tail_significant, cp_lower, cp_upper, minimum_reference
from .errors import ValidationError

def epsilon(p):
    p=real(p,'p',minimum=0,maximum=1,open_min=True,open_max=True)
    return float(1-Fraction(str(p)))

def n_zero(p,alpha=.025):
    return minimum_reference(epsilon(p),alpha)

DECISION={'INSIDE':'within the panel','ABOVE':'above the panel','UNDECIDED':'unresolved'}

def _lower_tail(n,m,eps,alpha):
    k=binomial_cutoff(n,eps,alpha)
    return k is not None and m<=k

def certify(ref,t,p,alpha=.025):
    if not isinstance(ref,Reference): raise ValidationError('Reference required')
    eps=epsilon(p);alpha=real(alpha,'alpha',minimum=0,maximum=.5,open_min=True,open_max=True)
    a,m=ref.tail_counts(t);n=ref.n
    # A: readings definitely above t; M: unclear readings; possible = A + M.
    result={'n':n,'A':a,'M':m-a,'possible':m,'threshold':t,'p':p,'alpha':alpha,
            'verdict':'IID_NOT_DECLARED','decision':None,'unresolved_type':None,'q_bounds':None}
    if not ref.iid:return result
    above=excess_tail_significant(a,n,eps,alpha)
    inside=_lower_tail(n,m,eps,alpha)
    if above and inside: raise ArithmeticError('inconsistent count decisions')
    verdict='ABOVE' if above else 'INSIDE' if inside else 'UNDECIDED'
    kind=None
    if verdict=='UNDECIDED':
        # Below the minimum n no count places the percentile within the panel.
        n0=n_zero(p,alpha)
        kind='too few isolates' if n0 is None or n<n0 else 'readings above U'
    result.update(verdict=verdict,decision=DECISION[verdict],unresolved_type=kind,
                  q_bounds=[cp_lower(a,n,alpha),cp_upper(m,n,alpha)],
                  p_above=float(binom.sf(a-1,n,eps)),p_inside=float(binom.cdf(m,n,eps)))
    return result
