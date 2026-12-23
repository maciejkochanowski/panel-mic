"""Independent check of docs/fixed_concentration.md.

Recomputes from the S5 CSV tables, and partly from the raw inputs, with the separate implementation micstats.py
(not Panel-MIC and not the code of s5_applications.py or s5_biology.py):
  1. every decision in every table,
  2. the timeline changes and their confirmation,
  3. every aggregate count quoted in the S5 text,
  4. the planning probabilities and thresholds,
  5. EFSA n and A from the raw table, and the Spanish counts from the histograms,
  5b. the four biology panels, recounted from the raw NARMS file and the Spanish histograms, the source scan, and
      the panel counts against the ECOFF groups of s5_applications.py,
and, when the source of that text is given, checks that every number in its text is one of the independently
recomputed values. It reads the outputs of s5_applications.py and s5_biology.py in work/hp/out and the inputs in data/.

    python3 work/hp/s5_check.py [S5_Appendix.tex]

The last line it prints is "failed checks: N".
"""
import json
import os
import re
import sys
from collections import Counter

import numpy as np
import pandas as pd
from scipy.stats import binom

OUT, MS_DIR, EFSA_CSV, SPAIN_CSV = 'work/hp/out', './work', 'data/efsa_2018_occres_clean.csv', 'data/spain_histograms.csv'
TEX = sys.argv[1] if len(sys.argv) > 1 else None
sys.path.insert(0, MS_DIR)
import micstats as ms  # noqa: E402

P = {'mic90': 0.90, 'p95': 0.95, 'p99': 0.99}
FAIL = []


def check(name, got, want):
    ok = got == want
    print(f'{"ok  " if ok else "FAIL"} {name}: {got!r}' + ('' if ok else f' (expected {want!r})'))
    if not ok:
        FAIL.append(name)


def lab(d):
    return {'unresolved: readings above U': 'unresolved: readings above U'}.get(d, d)


TL = pd.read_csv(os.path.join(OUT, 's5_narms_timeline.csv'))
EC = pd.read_csv(os.path.join(OUT, 's5_ecoff_groups.csv'))
EF = pd.read_csv(os.path.join(OUT, 's5_efsa_groups.csv'))
CH = pd.read_csv(os.path.join(OUT, 's5_narms_changes.csv'))
PL = pd.read_csv(os.path.join(OUT, 's5_planning.csv'))
R = json.load(open(os.path.join(OUT, 's5_results.json')))
V = set()                                                  # independently recomputed values quoted in the text

# ------------------------------------------------------------------ 1. every decision
mism = 0
for tab, cols, has_m in ((TL, ('mic90', 'p95'), True), (EC, ('mic90', 'p95', 'p99'), True),
                         (EF, ('mic90', 'p95', 'p99'), False)):
    for col in cols:
        M = tab.M if has_m else np.zeros(len(tab), int)
        mine = [ms.cause(int(a), int(m), int(n), P[col]) for a, m, n in zip(tab.A, M, tab.n)]
        mism += int(sum(x != y for x, y in zip(mine, tab[col])))
check('decisions differing from micstats', mism, 0)
combos = set()
for tab, has_m in ((TL, True), (EC, True), (EF, False)):
    M = tab.M if has_m else np.zeros(len(tab), int)
    combos |= set(zip(tab.A.astype(int), np.asarray(M, int), tab.n.astype(int)))
print('distinct (A, M, n) in the three tables:', len(combos))
combos_p = set()
for tab, cols, has_m in ((TL, ('mic90', 'p95'), True), (EC, ('mic90', 'p95', 'p99'), True), (EF, ('mic90', 'p95', 'p99'), False)):
    M = tab.M if has_m else np.zeros(len(tab), int)
    combos_p |= {(a, m, n, P[c]) for c in cols for a, m, n in zip(tab.A.astype(int), np.asarray(M, int), tab.n.astype(int))}
print('distinct (A, M, n, p) decided in the three tables:', len(combos_p))
V.add(len(combos_p))
thr = set()                                                # threshold checks that s5_applications.py also decided
for p_ in (0.90, 0.95, 0.99):
    for n_ in (170, 36, 100, 368):
        w_, b_ = ms.max_possible_for_within(n_, p_), ms.min_definite_for_above(n_, p_)
        if w_ is not None:
            thr |= {(w_, 0, n_, p_)} | ({(w_ + 1, 0, n_, p_)} if n_ == 170 else set())
            assert ms.decision(w_, 0, n_, p_) == 'within' and ms.decision(w_ + 1, 0, n_, p_) != 'within'
        thr |= {(b_, 0, n_, p_)} | ({(b_ - 1, 0, n_, p_)} if n_ == 170 else set())
        assert ms.decision(b_, 0, n_, p_) == 'above' and ms.decision(b_ - 1, 0, n_, p_) != 'above'
print('distinct (A, M, n, p) with the threshold checks:', len(combos_p | thr))
V.add(len(combos_p | thr))

# ------------------------------------------------------------------ 2. timelines
check('series', TL.groupby(['drug', 'taxon', 'source']).ngroups, R['tl_series'])
check('series-years', len(TL), R['tl_series_years'])
check('years', [int(TL.year.min()), int(TL.year.max()), int((TL.year == 2015).sum())], [2002, 2020, 0])
V |= {TL.groupby(['drug', 'taxon', 'source']).ngroups, len(TL), 2002, 2020, 2015}
c90 = Counter(TL.mic90)
dec = c90['within'] + c90['above']
V |= {dec, c90['within'], c90['above'], round(100 * dec / len(TL), 1)}
# every series must have one c across its years
check('series with more than one c', int((TL.groupby(['drug', 'taxon', 'source']).c.nunique() > 1).sum()), 0)


def changes(col):
    out = []
    for key, g in TL.sort_values('year').groupby(['drug', 'taxon', 'source']):
        d = g[g[col].isin(['within', 'above'])].reset_index(drop=True)
        for i in range(1, len(d)):
            if d.loc[i, col] != d.loc[i - 1, col]:
                conf = i + 1 < len(d) and d.loc[i + 1, col] == d.loc[i, col]
                out.append(dict(key=key, year=int(d.loc[i, 'year']), to=d.loc[i, col], confirmed=conf,
                                plate_change=set(str(d.loc[i - 1, 'plates']).split('+')) !=
                                set(str(d.loc[i, 'plates']).split('+'))))
    return pd.DataFrame(out)


for col, pre in (('mic90', 'tl_mic90'), ('p95', 'tl_p95')):
    c = changes(col)
    cc = c[c.confirmed]
    check(f'{col} changes', len(c), R[f'{pre}_changes'])
    check(f'{col} confirmed', len(cc), R[f'{pre}_changes_confirmed'])
    check(f'{col} confirmed up', int((cc.to == 'above').sum()), R[f'{pre}_up_confirmed'])
    check(f'{col} confirmed down', int((cc.to == 'within').sum()), R.get(f'{pre}_down_confirmed', len(cc) - R[f'{pre}_up_confirmed']))
    V |= {len(c), len(cc), int((cc.to == 'above').sum()), int((cc.to == 'within').sum()),
          int(cc.plate_change.sum()), int(cc[cc.to == 'within'].plate_change.sum())}
    if col == 'mic90':
        check('mic90 series with a change', c.key.nunique(), R['tl_mic90_series_with_change'])
        V.add(c.key.nunique())
        mine = {(k[1], k[0], k[2], y, t, pc) for k, y, t, pc in zip(cc.key, cc.year, cc.to, cc.plate_change)}
        theirs = {(t_, d_, s_, y_, to_, pc_) for t_, d_, s_, y_, to_, pc_ in
                  CH[(CH.percentile == 'mic90') & CH.confirmed][['taxon', 'drug', 'source', 'year', 'to', 'plate_change']]
                  .itertuples(index=False)}
        check('mic90 confirmed changes identical, with plate flags', mine == theirs, True)
        print('   rises:', sorted((k, y) for k, y, t in zip(cc.key, cc.year, cc.to) if t == 'above'))
    else:
        check('p95 confirmed with plate change', int(cc.plate_change.sum()), R['tl_p95_confirmed_with_plate_change'])

# ------------------------------------------------------------------ 3. ECOFF groups
for prog in ('NARMS', 'Spain'):
    g = EC[EC.programme == prog]
    V |= {len(g), g[['taxon', 'drug']].drop_duplicates().shape[0]}
    for col in ('mic90', 'p99'):
        cn = Counter(g[col])
        V |= set(cn.values()) | {cn['unresolved: too few isolates'] + cn['unresolved: readings above U']}
        if prog == 'NARMS' and col == 'mic90':
            V |= {round(100 * cn['within'] / len(g), 1), round(100 * cn['above'] / len(g), 1)}
            print('   NARMS ECOFF MIC90:', dict(cn))
    if prog == 'NARMS':
        V.add(int((g.n >= 368).sum()))
        check('NARMS ECOFF groups with P99 within all have n >= 368', bool((g[g.p99 == 'within'].n >= 368).all()), True)
        # each group's ECOFF must be the one of Decision 2020/1729 used for its taxon and drug (one value per pair)
        check('one ECOFF per taxon and drug', int((g.groupby(['taxon', 'drug']).ecoff.nunique() > 1).sum()), 0)

# Spain recounted from the histograms
S = pd.read_csv(SPAIN_CSV)
sp = EC[EC.programme == 'Spain']
bad = 0
for r in sp.itertuples():
    h = S[(S.species == r.taxon.split()[-1]) & (S.year == int(r.group)) & (S.drug == r.drug)]
    n = int(h['count'].sum())
    A = int(h[(h.sign == '>') & (h.mic >= r.ecoff) | (h.sign != '>') & (h.sign != '<=') & (h.mic > r.ecoff)]['count'].sum())
    bad += (n != r.n) or (A != r.A)
check('Spanish rounds with n or A differing from the histograms', bad, 0)

# ------------------------------------------------------------------ 4. EFSA groups
dup = int(EF.duplicated(['country', 'matrix', 'matrix_det', 'drug', 'organism']).sum())
check('duplicated EFSA groups', dup, 0)
V |= {len(EF), EF.country.nunique(), int(EF.n.median()), int((EF.n >= 368).sum())}
for org, g in EF.groupby('organism'):
    V |= {len(g), int(g.n.median())} | set(Counter(g.mic90).values()) | set(Counter(g.p99).values())
check('EFSA P99 within: organisms', sorted(set(EF[EF.p99 == 'within'].organism)), ['E. coli'])
V.add(int((EF.p99 == 'within').sum()))
# raw recount of n and A
E = pd.read_csv(EFSA_CSV)
E = E[(E.programme == 'AMR MON') & E.sheet.str.startswith('Occ Res')]
org = {'Escherichia coli, non-pathogenic, unspecified': 'E. coli', 'Campylobacter jejuni': 'C. jejuni',
       'Campylobacter coli': 'C. coli'}
raw = E[E.agent.isin(org)].assign(organism=lambda d: d.agent.map(org))
raw = pd.concat([raw, E[(E.file == 'Salmonella') & (E.agent == 'Total')].assign(organism='Salmonella')])
raw = raw[raw.Ntest > 0]
k = ['country', 'matrix', 'matrix_det', 'drug', 'organism']
m = raw.groupby(k, as_index=False)[['Ntest', 'nres']].sum().merge(EF[k + ['n', 'A']], on=k, how='outer', indicator=True)
check('EFSA groups only on one side', int((m._merge != 'both').sum()), 0)
check('EFSA groups with n or A differing from the raw table', int(((m.Ntest != m.n) | (m.nres != m.A)).sum()), 0)
big_raw = E[E.Ntest >= 368]
print('   raw AMR MON Occ Res rows with Ntest >= 368, by file and agent:',
      big_raw.groupby(['file', 'agent']).size().to_dict())

# ------------------------------------------------------------------ 5. planning
worst = 0.0
for r in PL.itertuples():
    w, b = ms.max_possible_for_within(r.n, r.p), ms.min_definite_for_above(r.n, r.p)
    pr = (binom.cdf(w, r.n, r.share) if w is not None else 0.0) if r.share < 1 - r.p else \
        (binom.sf(b - 1, r.n, r.share) if b is not None else 0.0)
    worst = max(worst, abs(pr - r.prob_decision))
check('largest difference of planning probabilities from micstats + scipy below 1e-9', worst < 1e-9, True)


def envelope_n(p, fac, q):
    g = PL[(PL.p == p) & (PL.factor == fac)].sort_values('n')
    env = np.minimum.accumulate(g.prob_decision.to_numpy()[::-1])[::-1]
    ok = np.nonzero(env >= q)[0]
    return int(g.n.to_numpy()[ok[0]]) if len(ok) else None


env = {(p, f, q): envelope_n(p, f, q) for p in (0.9, 0.95, 0.99) for f in (0.2, 0.5, 0.8, 1.2, 2.0) for q in (0.5, 0.9)}
V |= {v for v in env.values() if v}
p5 = binom.cdf(ms.max_possible_for_within(170, 0.9), 170, 0.05)
V.add(round(p5, 2))
check('n_min', [ms.n_min(p) for p in (0.9, 0.95, 0.99)], [36, 72, 368])
t170 = {p: (ms.max_possible_for_within(170, p), ms.min_definite_for_above(170, p)) for p in (0.9, 0.95, 0.99)}
print('   170 isolates (within, above):', t170, ' P(decide | 5% above, n=170) =', round(p5, 4))
V |= {x for t in t170.values() for x in t if x is not None} | {36, 72, 368, 170}

# ------------------------------------------------------------------ 5b. biology panels
DATA = os.path.dirname(SPAIN_CSV)
EC_ = {'Salmonella': {'CIP': 0.06, 'AMP': 8, 'CHL': 16, 'GEN': 2, 'MER': 0.125, 'NAL': 8, 'TET': 8, 'AMI': 4,
                      'CTX': 0.5, 'CAZ': 2},
       'E. coli': {'GEN': 2, 'AMI': 8, 'AMP': 8, 'CTX': 0.25, 'CAZ': 0.5, 'CHL': 16, 'CIP': 0.06, 'COL': 2,
                   'MER': 0.125, 'NAL': 8, 'SMX': 64, 'TET': 8},
       'C. jejuni': {'ERY': 4, 'CHL': 16, 'CIP': 0.5, 'GEN': 2, 'TET': 1},
       'C. coli': {'ERY': 8, 'CHL': 16, 'CIP': 0.5, 'GEN': 2, 'TET': 2},
       'E. faecalis': dict(AMP=4, CHL=32, CIP=4, DAP=4, ERY=4, GEN=64, LZD=4, TET=4, TGC=0.25, VAN=4),
       'E. faecium': dict(AMP=4, CHL=32, CIP=4, DAP=8, ERY=4, GEN=32, LZD=4, TET=4, TGC=0.25, VAN=4)}
raw = pd.read_csv(os.path.join(DATA, 'narms_fda_long.csv.gz'), dtype=str)
rg = pd.read_csv(os.path.join(DATA, 'narms_plate_registry.csv')).rename(columns={'plate': 'PLATE'})
raw = raw[raw.PLATE.notna()].copy()
raw.loc[raw.PLATE == 'CVM3AGPF', 'PLATE'] = 'CMV3AGPF'
raw = raw[~raw.drug.isin(['CIP2', 'SUF'])].merge(rg[['PLATE', 'drug', 'L', 'U']], on=['PLATE', 'drug'], how='inner')
g_, s_ = raw.GENUS_NAME.fillna(''), raw.SPECIES.fillna('')
raw['taxon'] = np.select([g_ == 'Salmonella', (g_ == 'Escherichia') & (s_ == 'coli'),
                          (g_ == 'Enterococcus') & s_.isin(['faecalis', 'faecium', 'hirae']),
                          (g_ == 'Campylobacter') & s_.isin(['jejuni', 'coli'])],
                         ['Salmonella', 'E. coli', 'E. ' + s_, 'C. ' + s_], default='')
raw['v'] = pd.to_numeric(raw.mic, errors='coerce')
raw = raw[(raw.taxon != '') & raw.SOURCE.notna() & raw.v.notna() & raw.sign.isin(['=', '<=', '>'])
          & (raw.ISOLATE_ID.fillna('').str.strip() != '')]
combos = raw[['ISOLATE_ID', 'taxon', 'SOURCE', 'YEAR', 'STATE']].drop_duplicates().ISOLATE_ID.value_counts()
raw = raw[raw.ISOLATE_ID.isin(combos[combos == 1].index)].drop_duplicates(['ISOLATE_ID', 'drug', 'PLATE', 'sign', 'v'])
raw = raw[raw.groupby(['ISOLATE_ID', 'drug']).drug.transform('size') == 1].copy()
raw['YEAR'] = raw.YEAR.astype(int)
raw['vk'] = np.round(np.log2(raw.v)).astype(int)
raw['Lk'] = np.round(np.log2(raw.L.astype(float))).astype(int)
raw['Uk'] = np.round(np.log2(raw.U.astype(float))).astype(int)
check('NARMS isolates rebuilt independently', int(raw.ISOLATE_ID.nunique()), 57853)


def recount(g, e):
    ck = int(round(np.log2(e)))
    assert ((g.Lk <= ck) & (g.Uk >= ck)).all()
    s, v = g.sign.to_numpy(), g.vk.to_numpy()
    return (len(g), int((((s == '>') & (v >= ck)) | ((s == '=') & (v > ck))).sum()),
            int((((s == '>') & (v < ck)) | ((s == '<=') & (v > ck))).sum()))


def compare(name, rows, pick, e_of, p):
    bad = 0
    for r in rows.itertuples():
        n, A, M = recount(pick(r), e_of(r))
        bad += (n, A, M) != (r.n, r.A, r.M) or ms.cause(A, M, n, p) != r.decision
    check(name + ': cells differing from the raw recount or from micstats', bad, 0)


BA = pd.read_csv(os.path.join(OUT, 's5_bio_a_infantis.csv'))
BB = pd.read_csv(os.path.join(OUT, 's5_bio_b_serovars.csv'))
BC = pd.read_csv(os.path.join(OUT, 's5_bio_c_hosts.csv'))
BD = pd.read_csv(os.path.join(OUT, 's5_bio_d_species.csv'))
salc = raw[(raw.taxon == 'Salmonella') & (raw.drug == 'CIP') & (raw.SOURCE == 'Retail Chickens')]
compare('a', BA, lambda r: salc[(salc.YEAR == r.year) & {'All serovars': True, 'Infantis': salc.SEROTYPE == 'Infantis',
                                'Other serovars': salc.SEROTYPE != 'Infantis'}[r.row]], lambda r: 0.06, 0.90)
s16 = raw[(raw.taxon == 'Salmonella') & (raw.YEAR >= 2016)]
compare('b', BB, lambda r: s16[(s16.SEROTYPE == r.serovar) & (s16.drug == r.drug)], lambda r: EC_['Salmonella'][r.drug], 0.90)
ecg = raw[(raw.taxon == 'E. coli') & (raw.drug == 'GEN')]
compare('c', BC, lambda r: ecg[(ecg.SOURCE == r.source) & (ecg.YEAR == r.year)], lambda r: 2, 0.90)
ery = raw[(raw.drug == 'ERY') & (raw.SOURCE == 'Retail Chickens')]
compare('d, NARMS', BD[BD.programme == 'NARMS'], lambda r: ery[(ery.taxon == r.species) & (ery.YEAR == r.year)],
        lambda r: EC_[r.species]['ERY'], 0.95)
S_ = pd.read_csv(SPAIN_CSV)
bad = 0
for r in BD[BD.programme == 'Spain'].itertuples():
    h = S_[(S_.species == r.species.split()[-1]) & (S_.year == r.year) & (S_.drug == 'ERY')]
    e = EC_[r.species]['ERY']
    A = int(h[((h.sign == '>') & (h.mic >= e)) | ((h.sign == '=') & (h.mic > e))]['count'].sum())
    M = int(h[((h.sign == '>') & (h.mic < e)) | ((h.sign == '<=') & (h.mic > e))]['count'].sum())
    n = int(h['count'].sum())
    bad += (n, A, M) != (r.n, r.A, r.M) or ms.cause(A, M, n, 0.95) != r.decision
check('d, Spain: rounds differing from the histograms or from micstats', bad, 0)
# panels c and d against the ECOFF groups of s5_applications.py (groups by plate, summed over plates)
ecn = EC[EC.programme == 'NARMS'].copy()
ecn[['source', 'year', 'plate']] = ecn.group.str.split('|', expand=True)
ecn['year'] = ecn.year.astype(int)
sumc = ecn[(ecn.taxon == 'E. coli') & (ecn.drug == 'GEN')].groupby(['source', 'year'])[['n', 'A', 'M']].sum()
mc = BC.set_index(['source', 'year'])[['n', 'A', 'M']]
check('c equals the summed ECOFF groups of s5_applications.py', bool(sumc.reindex(mc.index).equals(mc)), True)
sumd = ecn[(ecn.drug == 'ERY') & (ecn.source == 'Retail Chickens')].groupby(['taxon', 'year'])[['n', 'A', 'M']].sum()
md = BD[BD.programme == 'NARMS'].set_index(['species', 'year'])[['n', 'A', 'M']]
md.index.names = ['taxon', 'year']
check('d (NARMS) equals the summed ECOFF groups of s5_applications.py', bool(sumd.reindex(md.index).equals(md)), True)
# the claims of the text and the figure titles
pa = BA.pivot(index='row', columns='year', values='decision')
first = {r: min(y for y in pa.columns if pa.loc[r, y] == 'above') for r in ('All serovars', 'Infantis')}
check('a: first year above (all, Infantis)', (first['All serovars'], first['Infantis']), (2018, 2016))
check('a: other serovars within in every year', int((pa.loc['Other serovars'] == 'within').sum()), int(pa.shape[1]))
a19 = BA[BA.year == 2019].set_index('row')
check('a: Infantis isolates above the ECOFF in 2019, of all', (int(a19.loc['Infantis', 'A']), int(a19.loc['All serovars', 'A'])),
      (391, 439))
inf_above = int((BB[BB.serovar == 'Infantis'].decision == 'above').sum())
check('b: Infantis above for six of seven drugs', (inf_above, BB.drug.nunique()), (6, 7))
hc = BC.groupby('source').decision.agg(lambda s: (int((s == 'above').sum()), int((s == 'within').sum()), len(s)))
check('c: chicken, turkey above and beef, pork within in every year',
      [hc[k] for k in ('Retail Chickens', 'Retail Ground Turkey', 'Retail Ground Beef', 'Retail Pork Chops')],
      [(17, 0, 17), (17, 0, 17), (0, 17, 17), (0, 17, 17)])
dj, dc = BD[BD.species == 'C. jejuni'], BD[BD.species == 'C. coli']
check('d: C. jejuni within in every round', int((dj.decision == 'within').sum()), len(dj))
check('d: C. coli above in 8 of 14', (int((dc.decision == 'above').sum()), len(dc)), (8, 14))
check('panel decisions', len(BA) + len(BB) + len(BC) + len(BD), 210)
# the scan of host differences, from the independent population
pairs, years_with = 0, Counter()
for (tx_, drug, y), g in raw.groupby(['taxon', 'drug', 'YEAR']):
    e = EC_.get(tx_, {}).get(drug)
    if e is None:
        continue
    ck = int(round(np.log2(e)))
    dec = []
    for src, gs in g.groupby('SOURCE'):
        if ((gs.Lk <= ck) & (gs.Uk >= ck)).all():
            n, A, M = recount(gs, e)
            dec.append(ms.decision(A, M, n, 0.90))
    k = dec.count('within') * dec.count('above')                   # pairs of sources on opposite sides
    pairs += k
    years_with[(tx_, drug)] += k > 0
check('scan: host differences (disjoint pairs)', pairs, 167)
best = max(years_with, key=years_with.get)
check('scan: most consistent taxon and drug, years', (best, years_with[best]), (('E. coli', 'GEN'), 17))
V |= {2018, 2016, 17, 391, 439, 6, 7, 8, 14, 210, 167, 12, 5}
if TEX is None:
    print('the source of docs/fixed_concentration.md was not given: the numbers of its text were not traced')
else:
    tex0 = open(TEX, encoding='utf-8').read()
    check('words in the text match the counts ("six of seven", "nine commonest")',
          ('for six of seven drugs' in tex0, 'nine commonest serovars' in tex0, BB.serovar.nunique()), (True, True, 9))

    # ------------------------------------------------------------------ 6. every number in the S5 text
    tex = open(TEX, encoding='utf-8').read()
    body = tex[tex.index('\\begin{document}'):tex.index('\\begin{thebibliography}')]
    body = re.sub(r'\\cite\{[^}]*\}|\\includegraphics(\[[^]]*\])?\{[^}]*\}|S5_Fig\w+', ' ', body)
    body = re.sub(r'(Fig|Table|Appendix|File) [A-Z0-9]\b', ' ', body)
    body = re.sub(r'CMV\w+|2020/1729|s5\\_\w+\.py', ' ', body)
    body = re.sub(r'\\renewcommand\{[^}]*\}\{[^}]*\}', ' ', body)             # layout settings, not text
    nums = re.findall(r'(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(?![\w])', body)
    # constants of the design, not results: M = 0, the planning factors 0.2 and 2 and target 0.9, 1 - p and 1%, the 2.5% and
    # 5% errors, the percentiles, the 30 isolates of CLSI M39, the planning range and the calendar years named in the text
    CONST = {0, 0.2, 0.9, 1, 2, 2.5, 5, 30, 90, 95, 99, 1000, 2015, 2018, 2019}
    Vn = {float(x) for x in V}
    unexplained = sorted({x for x in nums if float(x.replace(',', '')) not in Vn | CONST}, key=lambda s: float(s.replace(',', '')))
    print('numbers in the S5 text:', len(nums), '| not traced:', unexplained)
    check('numbers in the S5 text that no recomputed value or constant explains', unexplained, [])
print('\nFAILED:' if FAIL else '\nALL CHECKS PASSED', FAIL)
print(f'failed checks: {len(FAIL)}')
sys.exit(1 if FAIL else 0)
