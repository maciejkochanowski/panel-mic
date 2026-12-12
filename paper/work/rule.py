"""The counting rule as used in the paper. Decisions are computed with the Panel-MIC package.

micstats.py holds an independent implementation of the same rule; hp/panel_mic_check.py compares the two."""
from functools import lru_cache

import panel_mic
from panel_mic import Reference, certify

PANEL_MIC_VERSION = '3.1.0'
assert panel_mic.__version__ == PANEL_MIC_VERSION, f'Panel-MIC {PANEL_MIC_VERSION} required, found {panel_mic.__version__}'
ALPHA = 0.025  # per tail
WORDS = {'within the panel': 'within', 'above the panel': 'above', 'unresolved': 'unresolved'}


@lru_cache(maxsize=None)
def _certify(A, M, n, p, a):
    """Panel-MIC decision for A readings above U, M unclear readings and n isolates (U itself does not enter)."""
    rows = [dict(lower=None, upper=1.0, count=n - A - M), dict(lower=None, upper=None, count=M), dict(lower=1.0, upper=None, count=A)]
    c = certify(Reference.from_intervals([r for r in rows if r['count'] > 0], iid=True), 1.0, p, alpha=a)
    assert (c['n'], c['A'], c['M']) == (n, A, M)
    return WORDS[c['decision']], c['unresolved_type']


def decision(A, M, n, p, a=ALPHA):
    """'within', 'above' or 'unresolved'."""
    return _certify(int(A), int(M), int(n), float(p), float(a))[0]


def cause(A, M, n, p, a=ALPHA):
    """Decision with the type of an unresolved result ('too few isolates' or 'readings above U')."""
    d, kind = _certify(int(A), int(M), int(n), float(p), float(a))
    return d if kind is None else f'unresolved: {kind}'


def max_possible_for_within(n, p, a=ALPHA):
    """Largest A + M that still places the percentile within the panel; None if no count does."""
    best = None
    for k in range(n + 1):
        if decision(k, 0, n, p, a) != 'within':
            break
        best = k
    return best


def min_definite_for_above(n, p, a=ALPHA):
    """Smallest A that places the percentile above the panel; None if no count does."""
    for k in range(n + 1):
        if decision(k, 0, n, p, a) == 'above':
            return k
    return None
