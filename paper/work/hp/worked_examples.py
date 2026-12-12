"""Worked examples for the laboratory section (Table 4): one real group for each outcome of the counting rule."""
import json
import math
import sys

import pandas as pd
from scipy.stats import binom

sys.path.insert(0, './work')
from rule import cause  # noqa: E402
from micstats import label  # noqa: E402

O = './work/hp/out/'


def summary(hist, p=0.9):
    """hist: list of (sign, value, count). Sample percentile and distribution-free 95% interval (categories)."""
    order = sorted(hist, key=lambda r: (r[1], {'<=': 0, '=': 1, '>': 2}[r[0]]))
    cats = [(s, v) for s, v, c in order for _ in range(int(c))]
    n = len(cats)
    r = math.ceil(n * p - 1e-12)
    L = int(binom.ppf(0.025, n, p)); H = int(binom.ppf(0.975, n, p)) + 1
    lo = label(cats[L - 1]) if L >= 1 else 'open'
    hi = label(cats[H - 1]) if H <= n else 'open'
    return label(cats[r - 1]), lo, hi


ex = {}
S = pd.read_csv('./data/spain_histograms.csv')
U_OLD = dict(CIP=16, ERY=128, GEN=16, NAL=64, STR=16, TET=64)


def spain(sp, yr, dr):
    g = S[(S.species == sp) & (S.year == yr) & (S.drug == dr)]
    U = U_OLD[dr]
    A = int(g[((g.sign == '>') & (g.mic >= U)) | ((g.sign != '>') & (g.mic > U))]['count'].sum())
    n = int(g.n.iloc[0])
    smp, lo, hi = summary(list(zip(g.sign, g.mic, g['count'])))
    return dict(group=f'C. {sp}, {dr}, Spain {yr}', n=n, U=U, A=A, M=0, decision=cause(A, 0, n, 0.9), sample=smp, lo=lo, hi=hi)


ex['within'] = spain('jejuni', 2016, 'STR')
ex['above'] = spain('jejuni', 2016, 'NAL')
ex['unresolved_above_U'] = spain('jejuni', 2016, 'CIP')
# NARMS: 30 to 35 isolates, nothing above U (MIC90 may be calculated under CLSI M39)
N = pd.read_csv('./data/narms_strata_audit.csv')
c = N[(N.n >= 30) & (N.n < 36) & (N.A + N.M == 0) & (N.taxon == 'E. faecium')].sort_values(['YEAR', 'drug', 'SOURCE']).iloc[0]
df = pd.read_parquet('./data/narms_clean.parquet')
g = df[(df.PLATE == c.PLATE) & (df.drug == c.drug) & (df.taxon == c.taxon) & (df.SOURCE == c.SOURCE) & (df.YEAR == c.YEAR)]
h = g.groupby(['sign', 'micv']).size().reset_index(name='cnt')
smp, lo, hi = summary(list(zip(h.sign, h.micv, h.cnt)))
ex['too_few'] = dict(group=f'{c.taxon}, {c.drug}, {c.SOURCE.replace("Retail ", "").lower()}, NARMS {c.YEAR}', n=int(c.n), U=float(c.U),
                     A=int(c.A), M=int(c.M), decision=cause(int(c.A), int(c.M), int(c.n), 0.9), sample=smp, lo=lo, hi=hi)
# CRyPTIC: within when readings are taken as reported, unresolved when low-quality readings at or above U are unclear.
# The group of Table 4 is fixed. In the submitted version it was the group with the most unclear readings when
# readings at U/2 were also counted; with the definition used now another group has slightly more (52), and the group
# is kept so that Table 4 shows the same group.
A = pd.read_csv(O + 'cryptic_audit.csv'); A = A[A.p == 0.9]
pr = A[A.variant == 'primary'].set_index(['drug', 'plate', 'site'])
s2 = A[A.variant == 'S2'].set_index(['drug', 'plate', 'site'])
j = pr.join(s2, rsuffix='_s2')
k = ('ETH', 'UKMYC6', 'site.10'); r = j.loc[k]
assert r.status == 'within' and r.status_s2 != 'within', (k, r.status, r.status_s2)
ex['unclear'] = dict(group=f'M. tuberculosis, {k[0]}, {k[1]}, laboratory {k[2].replace("site.", "")}', n=int(r.n), U=float(r.U),
                     A=int(r.A), M=0, decision='within', A_s2=int(r.A_s2), M_s2=int(r.M_s2), decision_s2=cause(int(r.A_s2), int(r.M_s2), int(r.n_s2), 0.9))
json.dump(ex, open(O + 'worked_examples.json', 'w', encoding='utf-8', newline='\n'), indent=1, default=str)
print(json.dumps(ex, indent=1, default=str))
