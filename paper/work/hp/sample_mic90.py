"""How often the sample MIC90, alone and with the interval of the rule, names a wrong MIC90 (S3 Table).

Each observed MIC histogram of NARMS and CRyPTIC is a population. Its MIC90 category is the dilution, or >U, that holds
its 90th percentile. For a new sample of n isolates, exact binomial probabilities give, per population:

    sample_wrong           the sample MIC90 (rank ceil(0.9 n), the sign > kept) lies in another category
    sample_wrong_side      ... and that category is on the other side of U
    replaced_wrong         the same reading with >U stored as the number U
    interval_wrong_alone   both ends of the 95% interval lie in one wrong category
    interval_right_alone   both ends lie in the population category
    interval_missed        the interval does not hold the population category
    within                 the rule places MIC90 within the panel (at most W(n) readings above U or unclear)
    wrong_and_within       the rule does so and the sample MIC90 lies in another category

wrong_after_within is wrong_and_within over within, both averaged first. Results are means over populations with equal
weight, in per cent, for five sets of populations: all; MIC90 at or below U; MIC90 above U; at least 100 isolates; and at
least 100 isolates without those whose cumulative share comes within one isolate of 0.90 at a dilution boundary.
The rows of all populations must equal benchmark_by_n.csv and benchmark_CRyPTIC of prelim.json.

Writes work/hp/out/sample_mic90.csv and sample_mic90.json.
"""
import json
import sys

import numpy as np
import pandas as pd
from scipy.stats import binom

sys.path.insert(0, './work')
sys.path.insert(0, './work/hp')
from rule import max_possible_for_within, PANEL_MIC_VERSION  # noqa: E402
from cryptic_load import load  # noqa: E402
from cryptic_analysis import long_table, U5, U6  # noqa: E402

O = './work/hp/out/'
P = 0.9
SIZES = {'NARMS': (36, 50, 100, 170, 300), 'CRyPTIC': (36, 100, 170, 300)}
ORDER = {'<=': 0, '=': 1, '>': 2}

N = pd.read_parquet('./data/narms_clean.parquet').assign(mic=lambda d: d.micv)
C = long_table(load())
C['U'] = [(U5 if p == 'UKMYC5' else U6)[g] for p, g in zip(C.plate, C.drug)]
GROUPS = {'NARMS': (N, ['PLATE', 'drug', 'taxon', 'SOURCE', 'YEAR']), 'CRyPTIC': (C, ['drug', 'plate', 'site'])}


def populations(d, keys):
    """Per group: counts of the categories in ascending order, index of the MIC90 category, flags."""
    d = d.assign(o=d['sign'].map(ORDER))
    out = []
    for _, g in d.groupby(keys):
        U = float(g['U'].iloc[0])
        h = g.groupby(['mic', 'o']).size()
        v = h.index.get_level_values(0).to_numpy(dtype=float)
        o = h.index.get_level_values(1).to_numpy()
        c = h.to_numpy()
        F = np.cumsum(c) / c.sum()
        F[-1] = 1.0
        t = int(np.searchsorted(F, P - 1e-12))
        above = (o == 2) | (v > U + 1e-9)                       # above U or, for '>v' with v below U, unclear
        number = [i for i in range(len(v)) if o[-1] == 2 and o[i] == 1 and v[i] == v[-1]]     # '=v' for a top '>v'
        out.append(dict(c=c, F=F, t=t, above=above, off=bool(o[-1] == 2), eq=number[0] if number else None,
                        size=int(c.sum()), top=bool(above[t]), near=float(np.abs(F - P).min() * c.sum())))
    return out


def errors(q, n, r, lo, hi, w):
    c, F, t = q['c'], q['F'], q['t']
    prob = c / c.sum()
    Fm = np.r_[0.0, F[:-1]]
    at = np.diff(np.r_[0.0, binom.sf(r - 1, n, F)])              # category of the sample MIC90
    side = at[q['above'] != q['above'][t]].sum()
    if q['off']:
        replaced = 1.0 if t == len(c) - 1 else 1 - (at[t] + at[-1] if t == q['eq'] else at[t])
    else:
        replaced = 1 - at[t]
    nb = np.arange(lo)
    rest = np.clip(np.where(Fm < 1, prob / np.where(Fm < 1, 1 - Fm, 1), 0), 0, 1)
    both = (binom.pmf(nb[None, :], n, Fm[:, None]) * binom.sf(hi - nb[None, :] - 1, n - nb[None, :], rest[:, None])).sum(axis=1)
    missed = binom.cdf(lo - 1, n, F[t]) + binom.sf(hi - 1, n, Fm[t])
    # the rule and the sample value together: a readings above U or unclear, the other n - a at or below U
    theta = c[q['above']].sum() / c.sum()
    a = np.arange(w + 1)
    pa = binom.pmf(a, n, theta)
    if theta < 1 and not q['above'][t]:
        up = binom.sf(r - 1, n - a, min(1.0, F[t] / (1 - theta)))
        down = binom.sf(r - 1, n - a, Fm[t] / (1 - theta))
        right = (pa * (up - down)).sum()
    else:
        right = 0.0                                              # A <= W <= n - r: the sample MIC90 is at or below U
    return (1 - at[t], side, replaced, both.sum() - both[t], both[t], missed, pa.sum(), pa.sum() - right)


COLS = ['sample_wrong', 'sample_wrong_side', 'replaced_wrong', 'interval_wrong_alone', 'interval_right_alone',
        'interval_missed', 'within', 'wrong_and_within']
rows = []
for prog, (d, keys) in GROUPS.items():
    pops = populations(d, keys)
    f = pd.DataFrame({k: [q[k] for q in pops] for k in ('size', 'top', 'near')})
    sets = {'all': f.index == f.index, 'MIC90 at or below U': ~f.top, 'MIC90 above U': f.top,
            'at least 100 isolates': f['size'] >= 100,
            'at least 100 isolates, no boundary': (f['size'] >= 100) & (f.near > 1 + 1e-9)}
    for n in SIZES[prog]:
        r = int(np.ceil(P * n - 1e-12))
        lo, hi = int(binom.ppf(0.025, n, P)), int(binom.ppf(0.975, n, P)) + 1
        w = max_possible_for_within(n, P)
        assert w <= n - r
        E = pd.DataFrame([errors(q, n, r, lo, hi, w) for q in pops], columns=COLS)
        for name, keep in sets.items():
            m = E[np.asarray(keep)].mean()
            rows.append(dict(programme=prog, n=n, populations=name, count=int(np.sum(keep)), **(100 * m).to_dict(),
                             interval_two_or_more=100 * (1 - m.interval_wrong_alone - m.interval_right_alone),
                             wrong_after_within=100 * m.wrong_and_within / m.within if m.within > 0 else np.nan))
T = pd.DataFrame(rows)

# the rows of all populations against the two stored benchmarks
A = T[T.populations == 'all'].set_index(['programme', 'n'])
B = pd.read_csv('./data/benchmark_by_n.csv').set_index('n')
Q = pd.DataFrame(json.load(open(O + 'prelim.json', encoding='utf-8'))['benchmark_CRyPTIC']).set_index('n')
for n in SIZES['NARMS']:
    assert np.allclose(A.loc[('NARMS', n), ['sample_wrong', 'replaced_wrong', 'interval_wrong_alone', 'interval_right_alone', 'interval_missed']].astype(float),
                       B.loc[n, ['signed_wrong', 'clipped_wrong', 'interval_wrong_single', 'interval_correct_single', 'interval_miss_any']], rtol=1e-9)
for n in SIZES['CRyPTIC']:
    assert np.allclose(A.loc[('CRyPTIC', n), ['sample_wrong', 'replaced_wrong', 'interval_wrong_alone', 'interval_right_alone', 'interval_missed']].astype(float),
                       Q.loc[n, ['signed_wrong', 'clipped_wrong', 'rule_wrong_single', 'rule_correct_single', 'rule_miss_any']], rtol=1e-9)
T.to_csv(O + 'sample_mic90.csv', index=False, lineterminator='\n', float_format='%.12g')

json.dump(dict(panel_mic_version=PANEL_MIC_VERSION, table=json.loads(T.to_json(orient='records', double_precision=12))),
          open(O + 'sample_mic90.json', 'w', encoding='utf-8', newline='\n'), indent=1)
pd.set_option('display.width', 250)
pd.set_option('display.max_columns', 30)
print(T.round(2).to_string(index=False))
