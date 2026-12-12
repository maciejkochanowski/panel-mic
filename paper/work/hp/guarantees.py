"""Exhaustive check of the three arithmetic guarantees of the counting rule (n = 1..1000, p = 0.90, 0.95, 0.99)."""
import sys
import numpy as np
from scipy.stats import beta
sys.path.insert(0, './work')
from micstats import ALPHA

bad = 0
for n in range(1, 1001):
    x = np.arange(n + 1)
    up = np.where(x == n, 1.0, beta.ppf(1 - ALPHA, x + 1, n - x))
    lo = np.where(x == 0, 0.0, beta.ppf(ALPHA, np.maximum(x, 1), n - x + 1))
    bad += int((np.diff(up) < 0).sum() + (np.diff(lo) < 0).sum())     # monotone in the count
    for p in (0.90, 0.95, 0.99):
        nmin = int(np.ceil(np.log(ALPHA) / np.log(p)))
        if n < nmin:
            bad += int(up[0] <= 1 - p)                                   # zero off-scale cannot give 'within'
        else:
            bad += int(up[0] > 1 - p)
print('violations', bad)
