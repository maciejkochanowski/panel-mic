"""S1 Appendix, section 2: the counting rule equals the distribution-free order-statistic interval (n = 1..1000)."""
import sys
from scipy.stats import binom
sys.path.insert(0, './work')
from micstats import decision  # noqa: E402

bad = 0
for n in range(1, 1001):
    for p in (0.9, 0.95, 0.99):
        L = int(binom.ppf(0.025, n, p)); H = int(binom.ppf(0.975, n, p)) + 1
        for k in range(n + 1):
            d = decision(k, 0, n, p)
            bad += (d == 'within') != (n - k >= H)
            bad += (d == 'above') != (n - k < L)
print('mismatches', bad)
