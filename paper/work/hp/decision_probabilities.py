"""Probabilities of the three decisions of the rule for MIC90 at a given true share above U (S3 Table).

For n independent isolates with no unclear readings and a true share theta above U, the number above U is X ~ Bin(n,
theta). With the Panel-MIC thresholds W(n) and B(n) for MIC90 (alpha 0.025 per tail) the rule places MIC90 within the panel
with probability P(X <= W(n)), above it with P(X >= B(n)), and gives no decision otherwise. MIC90 lies at or below U when
theta <= 0.10, so a decision above U is an error for theta <= 0.10 and a decision within the panel an error for theta >
0.10. sample_within is the probability that the sample MIC90 lies at or below U, P(X <= floor(n / 10)). The grid is n = 36,
50, 100, 170, 300, 500 and theta = 2, 4, 5, 6, 8, 10, 12, 15, 20%. These are properties of the rule at a stated true
share (as Fig 4C), not a sample size to plan from a share estimated in a small sample.
Writes work/hp/out/decision_probabilities.csv (in per cent).
"""
import sys

import pandas as pd
from scipy.stats import binom

sys.path.insert(0, './work')
from rule import max_possible_for_within, min_definite_for_above  # noqa: E402

rows = []
for n in (36, 50, 100, 170, 300, 500):
    w, b = max_possible_for_within(n, .9), min_definite_for_above(n, .9)
    w = -1 if w is None else w
    for pct in (2, 4, 5, 6, 8, 10, 12, 15, 20):
        th = pct / 100
        pw, pa = binom.cdf(w, n, th), binom.sf(b - 1, n, th)
        rows.append(dict(n=n, W=w, B=b, theta_pct=pct, within=100 * pw, no_decision=100 * (1 - pw - pa), above=100 * pa,
                         wrong=100 * (pa if pct <= 10 else pw), sample_max=n // 10,
                         sample_within=100 * binom.cdf(n // 10, n, th)))
T = pd.DataFrame(rows)
T.to_csv('./work/hp/out/decision_probabilities.csv', index=False, lineterminator='\n', float_format='%.12g')
for c in ('within', 'no_decision', 'above', 'sample_within'):
    print(c); print(T.pivot(index='n', columns='theta_pct', values=c).round(2).to_string())
