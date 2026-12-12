"""Independent check of the Panel-MIC decisions used in the paper.

The decisions (rule.py, Panel-MIC) are compared with a separate implementation of the rule from
Clopper-Pearson limits (micstats.py): (1) all groups of the three programmes, three percentiles, two error
levels; (2) every decision stored in the outputs of the CRyPTIC analyses and of the virtual extensions, which need
the raw CRyPTIC files to be rerun; (3) every count for n = 1 to 1,000 with no unclear readings; (4) every pair of A
and M for n = 1 to 60. Any difference stops the script. Writes out/panel_mic_check.json."""
import json
import sys

import pandas as pd

sys.path.insert(0, './work')
import micstats  # noqa: E402
import rule  # noqa: E402

O = './work/hp/out/'
PS = (0.9, 0.95, 0.99)

# (1) groups: the same counts as S1 Table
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
C = pd.read_csv(O + 'cryptic_audit.csv')
C = C[(C.variant == 'primary') & (C.p == 0.9)]
groups += [(int(n), int(a), int(m)) for n, a, m in zip(C.n, C.A, C.M)]

n_groups = len(groups)
compared = 0
for n, A, M in groups:
    for p in PS:
        for a in (0.025, 0.05):
            assert rule.cause(A, M, n, p, a) == micstats.cause(A, M, n, p, a), (n, A, M, p, a)
            compared += 1

# (2) decisions stored in the outputs of cryptic_analysis.py and virtual_extensions.py
stored = 0
D = pd.read_csv(O + 'cryptic_audit.csv')
for r in D.itertuples():
    assert rule.decision(r.A, r.M, r.n, r.p) == r.status, r
    stored += 1
plain = lambda label: label.split(':')[0]  # these two files carry the labels of the analysis plan; the decision is compared
D = pd.read_csv(O + 'cryptic_info.csv')
for r in D.itertuples():
    assert rule.decision(r.A_old, r.M_old, r.n, r.p) == plain(r.old) and rule.decision(r.A_new, r.M_new, r.n, r.p) == plain(r.new), r
    stored += 2
D = pd.read_csv(O + 'cryptic_prior.csv')
for r in D.itertuples():
    assert rule.decision(r.A5, r.M5, r.n5, r.p) == plain(r.pred) and rule.decision(r.A6, r.M6, r.n6, r.p) == plain(r.outcome), r
    stored += 2
D = pd.read_csv(O + 'virtual_extensions.csv')
for r in D.itertuples():
    assert rule.cause(r.A_old, r.M_old, r.n, 0.9) == r.old and rule.decision(r.A_new, r.M_new, r.n, 0.9) == r.new, r
    stored += 2

print('groups and stored decisions agree; exhaustive checks running', flush=True)

# (3) every count, n = 1 to 1,000, two-sided 95%
cases = 0
for n in range(1, 1001):
    for p in PS:
        for k in range(n + 1):
            assert rule.cause(k, 0, n, p) == micstats.cause(k, 0, n, p), (n, k, p)
            cases += 1

# (4) every pair of A and M, n = 1 to 60
pairs = 0
for n in range(1, 61):
    for p in PS:
        for A in range(n + 1):
            for M in range(n - A + 1):
                assert rule.cause(A, M, n, p) == micstats.cause(A, M, n, p), (n, A, M, p)
                pairs += 1

out = dict(panel_mic_version=rule.PANEL_MIC_VERSION, groups=n_groups, group_decisions_compared=compared, group_differences=0,
           exhaustive_n_max=1000, exhaustive_cases=cases, exhaustive_differences=0,
           pairs_n_max=60, pair_cases=pairs, pair_differences=0, stored_decisions=stored, stored_differences=0)
json.dump(out, open(O + 'panel_mic_check.json', 'w', encoding='utf-8', newline='\n'), indent=1)
print(out)
