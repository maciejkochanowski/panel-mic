"""Check the calculator page (S1 File) against Panel-MIC.

Cases: the counts of all 5,973 groups, every pair of A and M for n = 1 to 60 and 1,500 random groups with
n from 61 to 5,000, at the three percentiles and both confidence levels. The page's own rule script is run in
Node (check_page.js) on every case. (1) Its decision and type of unresolved result are compared with
panel_mic.certify. (2) The numbers it suggests (fewest extra isolates, unclear readings that may read above U,
readings that must read at or below the top of a wider panel, isolates needed at an unchanged share) are
recomputed here from thresholds found with Panel-MIC's numerical functions, and those of 300 random cases are
confirmed with certify. The isolates needed at an unchanged share are the fewest isolates from which every larger
number gives the decision; they are checked up to HORIZON = 20,000 isolates and are given only up to 5,000 (none
otherwise), as in Panel-MIC 3.1.3. (3) The numbers of isolates for a new study are compared with planning.py
(out/planning_isolates.csv), and the probabilities of a decision with more isolates with values computed here with
scipy.stats.betabinom for 2,000 random unresolved groups. Writes out/page_check.json."""
import json
import os
import random
import subprocess
import sys
import tempfile
from functools import lru_cache

import numpy as np
import pandas as pd
from scipy.stats import betabinom

sys.path.insert(0, './work')
import rule  # noqa: E402,F401  (checks the Panel-MIC version)
from panel_mic import Reference, certify  # noqa: E402
from panel_mic.numerics import binomial_cutoff, excess_tail_significant  # noqa: E402

H = './work/hp/'
NMAX = 5000
HORIZON = 20000     # numbers of isolates up to which a decision at an unchanged share is checked
PS, LEVELS = (0.9, 0.95, 0.99), (0.025, 0.05)


@lru_cache(maxsize=None)
def truth(n, a, m, p, alpha):
    rows = [r for r in ({'lower': None, 'upper': 1.0, 'count': n - a - m}, {'lower': None, 'upper': None, 'count': m},
                        {'lower': 1.0, 'upper': None, 'count': a}) if r['count'] > 0]
    c = certify(Reference.from_intervals(rows, iid=True), 1.0, p, alpha=alpha)
    assert (c['n'], c['A'], c['M']) == (n, a, m)
    return c['decision'], c['unresolved_type']


# (1) the counts of all groups, as in panel_mic_check.py
N = pd.read_csv('./data/narms_strata_audit.csv')
groups = [(int(n), int(a), int(m)) for n, a, m in zip(N.n, N.A, N.M)]
Sp = pd.read_csv('./data/spain_histograms.csv')
U_OLD = dict(CIP=16, ERY=128, GEN=16, NAL=64, STR=16, TET=64)
U_NEW = dict(CIP=32, ERY=512, GEN=16, TET=64, CHL=64, ETP=4)
for (sp, yr, dr), g in Sp.groupby(['species', 'year', 'drug']):
    U = (U_OLD if yr < 2022 else U_NEW)[dr]
    A = int(g[((g.sign == '>') & (g.mic >= U)) | ((g.sign != '>') & (g.mic > U))]['count'].sum())
    M = int(g[(g.sign == '>') & (g.mic < U)]['count'].sum())
    groups.append((int(g.n.iloc[0]), A, M))
C = pd.read_csv(H + 'out/cryptic_audit.csv')
C = C[(C.variant == 'primary') & (C.p == 0.9)]
groups += [(int(n), int(a), int(m)) for n, a, m in zip(C.n, C.A, C.M)]
assert len(groups) == 5973          # 5,731 NARMS strata, 34 Spanish groups, 208 CRyPTIC units
triples = set(groups)
group_triples = len(triples)
for n in range(1, 61):
    for a in range(n + 1):
        for m in range(n - a + 1):
            triples.add((n, a, m))
rng = random.Random(20261205)
for _ in range(1500):
    n = rng.randint(61, NMAX)
    a = rng.randint(0, n // 5)
    m = rng.randint(0, min(n - a, n // 20))
    triples.add((n, a, m))
cases = [(n, a, m, p, al) for (n, a, m) in sorted(triples) for p in PS for al in LEVELS]
PLAN = pd.read_csv(H + 'out/planning_isolates.csv')
ORDER = {'MIC90': 0.9, 'P95': 0.95, 'P99': 0.99}
plan = dict(isolates=[[t / 100, ORDER[q], 0.025, g / 100] for q, t, g in zip(PLAN.percentile, PLAN.share_above_U_pct, PLAN.probability_pct)], more=[])
rng = random.Random(20261222)
while len(plan['more']) < 2000:
    n = rng.randint(5, 1000)
    a = rng.randint(0, n // 4)
    m = rng.randint(0, min(n - a, 5))
    p, al = rng.choice(PS), rng.choice(LEVELS)
    if truth(n, a, m, p, al)[0] == 'unresolved':
        plan['more'].append([n, a, m, rng.randint(n + 1, NMAX), p, al])
with tempfile.TemporaryDirectory() as tmp:          # exchange files with Node.js, removed afterwards
    cases_json, answers_json = os.path.join(tmp, 'page_cases.json'), os.path.join(tmp, 'page_answers.json')
    with open(cases_json, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(cases, f)
    plan_json = os.path.join(tmp, 'page_plan.json')
    with open(plan_json, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(plan, f)
    subprocess.run(['node', H + 'check_page.js', H + 'supp/S1_File.html', cases_json, answers_json, plan_json],
                   capture_output=True, text=True, check=True, encoding='utf-8')
    with open(answers_json, encoding='utf-8') as f:
        page = json.load(f)
assert page['n_max'] == NMAX and page['self_check'] is True
answers = page['answers']

# (1) decisions against certify
for (n, a, m, p, al), ans in zip(cases, answers):
    assert ans is not None and tuple(ans[:2]) == truth(n, a, m, p, al), (n, a, m, p, al, ans)

# (2) thresholds from Panel-MIC's numerical functions, independent of the page
W, B = {}, {}
for p in PS:
    for al in LEVELS:
        eps = round(1 - p, 12)
        w = np.full(HORIZON + 1, -1, dtype=np.int64)
        b = np.full(HORIZON + 1, 0, dtype=np.int64)
        prev = 0
        for n in range(1, HORIZON + 1):
            c = binomial_cutoff(n, eps, al)
            w[n] = -1 if c is None else c
            k = max(prev, w[n] + 1)
            while k <= n and not excess_tail_significant(k, n, eps, al):
                k += 1
            b[n] = prev = k  # n + 1 when no count gives above
        W[(p, al)], B[(p, al)] = w, b
K = np.arange(HORIZON + 1, dtype=np.int64)


def expected(n, a, m, p, al):
    w, b = W[(p, al)], B[(p, al)]
    d, t = truth(n, a, m, p, al)
    reread = extra = wider = share_within = share_above = None
    n0 = int(np.argmax(w >= 0))
    if t == 'too few isolates':
        hit = np.nonzero(w[n:NMAX + 1] >= a + m)[0]
        extra = int(n + hit[0]) if hit.size else None
    elif t == 'readings above U':
        if m > 0 and a <= w[n]:
            reread = int(w[n] - a)
        else:
            wider = int(a + m - w[n])
            L = round(1 / (1 - p))
            ks = K[n + 1:]
            if (a + m) * L < n:
                ok = (-(-(a + m) * ks // n)) <= w[n + 1:]
            elif a * L > n:
                ok = (b[n + 1:] <= ks) & ((a * ks) // n >= b[n + 1:])
            else:
                ok = None
            if ok is not None and ks.size:
                bad = np.nonzero(~ok)[0]
                first = (int(ks[bad[-1] + 1]) if bad[-1] + 1 < ks.size else None) if bad.size else int(ks[0])
                first = first if first is not None and first <= NMAX else None
                if (a + m) * L < n:
                    share_within = first
                else:
                    share_above = first
    assert n0 == next(nn for nn in range(1, NMAX + 1) if w[nn] >= 0)
    assert extra is None or extra <= NMAX
    return [d, t, reread, extra, wider, share_within, share_above]


numbers = 0
sample = []
for (n, a, m, p, al), ans in zip(cases, answers):
    e = expected(n, a, m, p, al)
    assert ans == e, (n, a, m, p, al, ans, e)
    if any(v is not None for v in e[2:]):
        numbers += sum(v is not None for v in e[2:])
        sample.append((n, a, m, p, al, e))

# (3) the suggested numbers of 300 random cases confirmed with certify
rng = random.Random(1)
confirmed = 0
for n, a, m, p, al, e in rng.sample(sample, 300):
    _, _, reread, extra, wider, share_within, share_above = e
    if reread is not None:
        assert truth(n, a + reread, 0, p, al)[0] == 'within the panel' and truth(n, a + reread + 1, 0, p, al)[0] != 'within the panel'
    if wider is not None:
        # the A + M readings, of which at least `wider` read at or below the new top
        assert truth(n, a + m - wider, 0, p, al)[0] == 'within the panel' and truth(n, a + m - wider + 1, 0, p, al)[0] != 'within the panel'
    if extra is not None:
        assert truth(extra, a + m, 0, p, al)[0] == 'within the panel'
        assert extra == n or truth(extra - 1, a + m, 0, p, al)[0] != 'within the panel'
    if share_within is not None:
        k = share_within
        assert truth(k, -(-(a + m) * k // n), 0, p, al)[0] == 'within the panel'
    if share_above is not None:
        k = share_above
        assert truth(k, a * k // n, 0, p, al)[0] == 'above the panel'
    confirmed += sum(v is not None for v in e[2:])

# (4) planning
for q, got, want in zip(plan['isolates'], page['planning']['isolates'], PLAN.isolates):
    assert got == (None if pd.isna(want) else int(want)), (q, got, want)
worst = 0.0
for (n, a, m, N, p, al), got in zip(plan['more'], page['planning']['more']):
    w, b, k = int(W[(p, al)][N]), int(B[(p, al)][N]), N - n
    want = (betabinom.cdf(w - a - m, k, a + m + 0.5, n - a - m + 0.5) if w >= a + m else 0.0,
            betabinom.sf(b - 1 - a, k, a + 0.5, n - a + 0.5))
    worst = max(worst, abs(got[0] - want[0]), abs(got[1] - want[1]))
assert worst < 1e-9, worst

res = dict(n_max=page['n_max'], panel_mic_version=page['version'], groups=len(groups), distinct_count_triples=len(triples),
           group_count_triples=group_triples, decisions_compared=len(cases), differences=0,
           suggested_numbers_compared=numbers, suggested_number_differences=0, cases_confirmed_with_certify=300,
           suggested_numbers_confirmed_with_certify=confirmed,
           planned_numbers_compared=len(plan['isolates']), probabilities_compared=2 * len(plan['more']),
           self_check=page['self_check'])
json.dump(res, open(H + 'out/page_check.json', 'w', encoding='utf-8', newline='\n'), indent=1)
print(res)
