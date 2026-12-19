"""Readings of the old plate in its last year, for the strata whose highest tested concentration was raised.

Reads data/narms_extension_strata.csv (narms_transitions.py) and data/narms_clean.parquet and writes
data/narms_extension_strata_pre.csv: the columns of narms_extension_strata.csv, then, for the same taxon, source and drug
on the old plate in its last year before the change, the number of readings (pre_n) and the readings above the old
ceiling (pre_A), and the MIC90 decisions derived from them. ceiling_check.py compares pre_A/pre_n with above_old/n
(the first year on the new plate, read at the old ceiling).
"""
import sys
import pandas as pd
sys.path.insert(0, './work')
from rule import decision, cause  # noqa: E402

R = pd.read_csv('./data/narms_extension_strata.csv')
df = pd.read_parquet('./data/narms_clean.parquet', columns=['PLATE', 'drug', 'taxon', 'SOURCE', 'YEAR', 'sign', 'micv'])


def A_at(sub, u):
    """definite exceedances at ceiling u in readings sub (as in narms_transitions.py)."""
    return int((((sub.sign == '>') & (sub.micv >= u)) | ((sub.sign != '>') & (sub.micv > u))).sum())


pre_n, pre_A = [], []
for r in R.itertuples():
    p = df[(df.PLATE == r.old) & (df.YEAR == r.old_year) & (df.drug == r.drug) & (df.taxon == r.taxon) & (df.SOURCE == r.source)]
    pre_n.append(len(p))
    pre_A.append(A_at(p, r.uo))
R['pre_n'], R['pre_A'] = pre_n, pre_A
R['pre_status'] = [decision(a, 0, n, .9) for a, n in zip(R.pre_A, R.pre_n)]
R['gain'] = R.recovered > 0
R['resolved'] = (R.mic90_old != 'within') & (R.mic90_new == 'within')
R['post_status_new'] = R.mic90_new
R['pre_cause'] = [cause(a, 0, n, .9) for a, n in zip(R.pre_A, R.pre_n)]
R['post_old_cause'] = [cause(a, 0, n, .9) for a, n in zip(R.above_old, R.n)]
R.to_csv('./data/narms_extension_strata_pre.csv', index=False, lineterminator='\n')
print('strata', len(R), 'readings on the old plate', int(R.pre_n.sum()), 'above the old ceiling', int(R.pre_A.sum()))
print('years apart', sorted(int(v) for v in (R.new_year - R.old_year).unique()))
print(R.pre_cause.value_counts().to_string())
