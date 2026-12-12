"""Reporting-rule benchmark across sample sizes (equal weight over documented-plate strata)."""
import numpy as np, pandas as pd
from scipy.stats import binom

df = pd.read_parquet('./data/narms_clean.parquet')
keys = ['PLATE', 'drug', 'taxon', 'SOURCE', 'YEAR']
df['sord'] = df.sign.map({'<=': 0, '=': 1, '>': 2})
H = df.groupby(keys + ['sign', 'micv', 'sord']).size().rename('cnt').reset_index()
hist = []
for k, g in H.groupby(keys):
    g = g.sort_values(['micv', 'sord'])
    top = g.sign.iloc[-1] == '>'
    # for an off-scale top category '>v': index of the category '=v' (None if the histogram has none)
    eq = np.flatnonzero((g.sign == '=').to_numpy() & (g.micv == g.micv.iloc[-1]).to_numpy()) if top else []
    hist.append(((g.cnt / g.cnt.sum()).to_numpy(), top, int(eq[0]) if len(eq) else None))

out = []
for n in [36, 50, 100, 170, 300]:
    r = int(np.ceil(0.9 * n - 1e-12))
    L = int(binom.ppf(0.025, n, .9)); Hh = int(binom.ppf(0.975, n, .9)) + 1
    nb = np.arange(0, L)
    sw, cw, iw, ic, ms = [], [], [], [], []
    for pr, top, eq in hist:
        F = np.cumsum(pr); F[-1] = 1.0; Fm = np.concatenate([[0], F[:-1]])
        t = int(np.searchsorted(F, 0.9 - 1e-12))
        p = np.diff(np.concatenate([[0], binom.sf(r - 1, n, F)]))
        s = 1 - p[t]; sw.append(s)
        if top:
            if t == len(pr) - 1:
                cw.append(1.0)  # population category off-scale: the report is always wrong
            else:
                # '>U replaced by U': a sample percentile in the off-scale category '>v' is reported as v, which is
                # the population category only if that category is '=v'; without a category '=v' the report is wrong
                cw.append(1 - (p[t] + p[-1] if t == eq else p[t]))
        else:
            cw.append(s)
        # P(N_<c < L and N_<=c >= H) for each category c, vectorised over nb
        q = np.clip(np.where(Fm < 1, pr / np.where(Fm < 1, 1 - Fm, 1), 0), 0, 1)
        pb = binom.pmf(nb[None, :], n, Fm[:, None])
        tail = binom.sf(Hh - nb[None, :] - 1, n - nb[None, :], q[:, None])
        both = (pb * tail).sum(axis=1)
        ic.append(both[t]); iw.append(both.sum() - both[t])
        # interval misses the population category: X_(L) above it or X_(H) below it (disjoint events)
        ms.append(binom.cdf(L - 1, n, F[t]) + binom.sf(Hh - 1, n, Fm[t]))
    out.append((n, 100 * np.mean(sw), 100 * np.mean(cw), 100 * np.mean(iw), 100 * np.mean(ic), 100 * np.mean(ms)))
    print(out[-1], flush=True)
pd.DataFrame(out, columns=['n', 'signed_wrong', 'clipped_wrong', 'interval_wrong_single', 'interval_correct_single', 'interval_miss_any']).to_csv(
    './data/benchmark_by_n.csv', index=False, lineterminator='\n')
