"""The counting rule of the article: is a MIC percentile at or below a tested concentration, above it,
or unresolved? Exact two-sided limits for the proportion above the concentration (2.5% in each tail by default).

Guarantees hold for a fixed number of independent, representative isolates (IID).
"""
from fractions import Fraction
from math import comb
from .models import Reference, real
from .numerics import binomial_cutoff, excess_tail_significant, cp_lower, cp_upper, minimum_reference
from .errors import ValidationError

def epsilon(p):
    p=real(p,'p',minimum=0,maximum=1,open_min=True,open_max=True)
    return float(1-Fraction(str(p)))

def n_zero(p,alpha=.025):
    return minimum_reference(epsilon(p),alpha)

def _terms(n,u,w,first,last):
    """Sum of C(n,k) u^k w^(n-k) for k = first..last (inclusive, first <= last), in exact integers. Each term
    follows the one before it by an exact division: C(n,k+1) u^(k+1) w^(n-k-1) = C(n,k) u^k w^(n-k) (n-k) u / ((k+1) w)."""
    term=comb(n,first)*u**first*w**(n-first);total=term
    for k in range(first,last):
        term=term*(n-k)*u//((k+1)*w);total+=term
    return total

#: Fraction bits of the bounded sum of a binomial tail (see _bounded).
TAIL_BITS=128

def _bounded(n,u,w,k,up):
    """Bounds of the tail sum of t_j = C(n,j) u^j w^(n-j) from j = k upwards (up) or downwards, for a tail whose terms
    decrease away from k: (t_k, low, high) with low <= 2^TAIL_BITS * (tail sum) / t_k <= high. Each term after t_k is
    the term before it times its ratio, rounded down to an integer of TAIL_BITS fraction bits, so the i-th of them is
    low by less than i units; the sum stops at the end of the tail, or at a term that rounds to 0 with a ratio below 1,
    where the terms left are at most that term times ratio / (1 - ratio), as the ratios only fall further."""
    r=total=1<<TAIL_BITS;j=k;steps=rest=0
    while (j<n) if up else (j>0):
        num,den=((n-j)*u,(j+1)*w) if up else (j*w,(n-j+1)*u)
        j+=1 if up else -1
        r=r*num//den;steps+=1;total+=r
        if r==0 and num<den:
            rest=-(-steps*num//(den-num));break
    return comb(n,k)*u**k*w**(n-k),total,total+steps*(steps+1)//2+rest

def exact_tails(n,above,possible,p):
    """Exact (p_above, p_inside) = (P(X >= above), P(X <= possible)) for X ~ Binomial(n, eps), eps = 1 - p taken as
    the exact decimal fraction of p (as the percentile is written), each as the nearest double.

    The tail beyond k on the side away from the mode (where the terms fall) is bounded from both sides in integer
    arithmetic (_bounded), and the other tail is its complement; when both bounds round to the same double, that
    double is the nearest one to the exact value. Otherwise (a value very close to the middle between two doubles)
    the tail is summed exactly. The time grows about linearly with n, not with its square."""
    eps=1-Fraction(str(float(p)));u,v=eps.numerator,eps.denominator;w=v-u;total=v**n;mode=(n+1)*u
    def exact(k,up):
        if up:return (_terms(n,u,w,k,n) if n-k+1<=k else total-_terms(n,u,w,0,k-1))/total
        return (_terms(n,u,w,0,k) if k+1<=n-k else total-_terms(n,u,w,k+1,n))/total
    def tail(k,up):  # P(X >= k) if up else P(X <= k), for 0 < k <= n (up) or 0 <= k < n
        direct=k*v>=mode-v if up else k*v<=mode
        term,low,high=_bounded(n,u,w,*((k,up) if direct else (k-1,False) if up else (k+1,True)))
        scale=total<<TAIL_BITS;a,b=term*low,term*high
        if not direct:a,b=scale-b,scale-a
        x=a/scale
        return x if x==b/scale else exact(k,up)
    def upper(k):  # P(X >= k)
        if k<=0:return 1.0
        if k>n:return 0.0
        return tail(k,True)
    def lower(k):  # P(X <= k)
        if k<0:return 0.0
        if k>=n:return 1.0
        return tail(k,False)
    return upper(above),lower(possible)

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
    tails=exact_tails(n,a,m,p)
    result.update(verdict=verdict,decision=DECISION[verdict],unresolved_type=kind,
                  q_bounds=[cp_lower(a,n,alpha),cp_upper(m,n,alpha)],
                  p_above=tails[0],p_inside=tails[1])
    return result
