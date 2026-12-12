"""Definitions of unclear readings for the CRyPTIC sensitivity analysis S2, compared (S3 Appendix, section 5).

For every CRyPTIC group (drug, plate design, laboratory) the readings are counted as B (at or below U), A (above U)
or M (unclear) under five definitions; readings that are not of low quality are counted as reported in all five:
 - primary: every reading as reported (no unclear readings);
 - plan: low-quality readings reported at U/2, U or above U unclear (the definition named in the analysis plan);
 - S2: low-quality readings reported at U or above U unclear (the definition of the sensitivity analysis S2);
 - methods_all: each low-quality reading placed within the range of the reads of the three reading methods
   (Vizion, AMyGDA, BashTheBug), unclear if that range holds U and a concentration above U;
 - methods_vizion_amygda: the same with the reads of Vizion and AMyGDA only.
The decisions use the counting rule of the paper (rule.py) for MIC90, P95 and P99.

The reads of the three methods come from the third raw CRyPTIC file, UKMYC_PHENOTYPES.csv.gz (CRyPTIC June 2022
release, reproducibility/data_tables/cryptic-analysis-group/), joined to the analysis readings on UNIQUEID and drug.
The well index of U is found from the data: for each drug and plate, the dilution code of the readings reported
above U, minus 1. The counting of this script shares no code with cryptic_analysis.counts(); the primary and S2
counts of every group must equal out/cryptic_audit.csv.

Checks; any failure stops the script:
 - the three raw CRyPTIC files have their recorded SHA-256 checksums;
 - every analysis reading is joined to exactly one row of the per-method table, with the same plate design, MIC
   string and quality; the released reading of every low-quality reading is the Vizion read;
 - one well index of U per drug and plate; the readings at that index are at U; only readings reported above U
   lie above it;
 - n, A, M and the decision of every group and percentile under primary and S2 equal out/cryptic_audit.csv.
Writes out/cryptic_unclear_definitions.json and out/cryptic_unclear_definitions.csv."""
import hashlib
import json
import math
import sys

import pandas as pd

sys.path.insert(0, './work')
from rule import decision  # noqa: E402
from cryptic_load import load, parse, DRUGS  # noqa: E402
from cryptic_analysis import U5, U6, PS  # noqa: E402

RAW = './data/cryptic/'
OUT = './work/hp/out/'
INPUTS = [('CRyPTIC_reuse_table_20240917.csv', 'f785ae87f2bfb7f39f08d2ca2618a1925a290c39bfdfd5a535995b1827541c1b'),
          ('cryptic-index_20231027.json', '08d72d7c70f9ee778cd98621b87ca60b6f4947d006a5020541c02b8c37f71845'),
          ('UKMYC_PHENOTYPES.csv.gz', 'c03b0d6ce7f9b97b9942ca341729ece4fbf3a5fad5b3596806d7f7a1f3ac0bc0')]
AUDIT = OUT + 'cryptic_audit.csv'
DEFINITIONS = ['primary', 'plan', 'S2', 'methods_all', 'methods_vizion_amygda']
SENTENCES = {
    'primary': 'Every reading counted as reported; no reading is unclear (the primary analysis).',
    'plan': 'Low-quality readings reported at U/2, U or above U counted as unclear (the definition named in the '
            'analysis plan).',
    'S2': 'Low-quality readings reported at U or above U counted as unclear (the sensitivity analysis S2).',
    'methods_all': 'Each low-quality reading placed within the range of its reads by Vizion, AMyGDA and BashTheBug, '
                   'and counted as unclear if that range holds U and a concentration above U.',
    'methods_vizion_amygda': 'Each low-quality reading placed within the range of its reads by Vizion and AMyGDA, '
                             'and counted as unclear if that range holds U and a concentration above U.',
}
METHODS = {'methods_all': ['vizion', 'amygda', 'bashthebug'], 'methods_vizion_amygda': ['vizion', 'amygda']}
PCT = {0.90: 'MIC90', 0.95: 'P95', 0.99: 'P99'}
TOL = 1e-9


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for block in iter(lambda: fh.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def share(k, n):
    return round(k / n, 4) if n else None


def position_label(j):
    return 'above U' if j == -1 else 'U' if j == 0 else f'U/{2 ** j}'


def readings():
    """Step 1: every analysis reading (isolates with a plate design, drugs with a MIC)."""
    d = load()
    rows = []
    for g in DRUGS:
        sub = d.loc[d.PLATE.notna() & d[g + '_MIC'].notna(), ['UNIQUEID', 'PLATE', g + '_MIC', g + '_PHENOTYPE_QUALITY']]
        for uid, pl, s, q in sub.itertuples(index=False):
            sg, v = parse(s)
            rows.append((uid, uid.split('.subj')[0], pl, g, sg, v, q, str(s).strip()))
    return pd.DataFrame(rows, columns=['UNIQUEID', 'site', 'plate', 'drug', 'sign', 'mic', 'quality', 'mic_text'])


def join_methods(R):
    """Step 2: one row of the per-method table for every reading."""
    M = pd.read_csv(RAW + 'UKMYC_PHENOTYPES.csv.gz', dtype=str, keep_default_na=False,
                    usecols=['UNIQUEID', 'DRUG', 'PLATEDESIGN', 'DILUTION', 'PHENOTYPE_QUALITY', 'PRIMARY_DILUTION',
                             'AMYGDA_DILUTION', 'BASHTHEBUG_DILUTION', 'MIC'])
    M = M.rename(columns={'DRUG': 'drug'})
    keys = R[['UNIQUEID', 'drug']]
    dup = M.merge(keys, on=['UNIQUEID', 'drug']).duplicated(['UNIQUEID', 'drug'])
    assert not dup.any(), f'{int(dup.sum())} readings have more than one row in the per-method table'
    J = R.merge(M, on=['UNIQUEID', 'drug'], how='left', validate='one_to_one', indicator=True)
    unmatched = int((J['_merge'] != 'both').sum())
    assert unmatched == 0, f'{unmatched} readings without a row in the per-method table'
    assert (J.plate == J.PLATEDESIGN).all(), 'plate design differs between the two tables'
    assert (J.mic_text == J.MIC.str.strip()).all(), 'MIC string differs between the two tables'
    assert (J.quality == J.PHENOTYPE_QUALITY).all(), 'quality differs between the two tables'

    def code(col):
        v = pd.to_numeric(J[col].replace('', None), errors='raise')
        assert ((v.isna()) | (v == v.round())).all(), f'{col}: a dilution code that is not a whole number'
        return v.where(v >= 1).astype('Int64')       # a code below 1 means no read
    J['dilution'] = code('DILUTION')
    J['vizion'] = code('PRIMARY_DILUTION')
    J['amygda'] = code('AMYGDA_DILUTION')
    J['bashthebug'] = code('BASHTHEBUG_DILUTION')
    assert J.dilution.notna().all(), 'a reading without a dilution code'
    return J.drop(columns=['_merge'])


def well_scale(J):
    """Step 3: the well index k of U for each drug and plate, and the position of every reading (k minus code)."""
    k_of = {}
    for (g, pl), df in J.groupby(['drug', 'plate']):
        U = U5[g] if pl == 'UKMYC5' else U6[g]
        codes = set(int(c) for c in df.loc[df['sign'] == '>', 'dilution'])
        assert len(codes) == 1, (g, pl, sorted(codes))
        k = codes.pop() - 1
        at = df[df.dilution == k]
        assert len(at) and (at['sign'] == '=').all() and ((at.mic - U).abs() < TOL).all(), (g, pl, 'readings at k are not at U')
        k_of[(g, pl)] = (k, U)
    J['k'] = [k_of[(g, pl)][0] for g, pl in zip(J.drug, J.plate)]
    J['U'] = [k_of[(g, pl)][1] for g, pl in zip(J.drug, J.plate)]
    J['position'] = (J.k - J.dilution).astype(int)
    assert ((J.position == -1) == (J['sign'] == '>')).all(), 'a position above U that is not a reading reported above U'
    assert (J.position >= -1).all()
    return J


def check_vizion(J):
    """Step 4: the released reading of every low-quality reading is the Vizion read."""
    low = J[J.quality == 'LOW']
    assert low.vizion.notna().all(), 'a low-quality reading without a Vizion read'
    assert (low.dilution == low.vizion).all(), 'a low-quality reading whose released reading is not the Vizion read'


def method_class(row_reads, k):
    """B, A or M for a low-quality reading from the reads of the methods (dilution codes; None = no read)."""
    lo, hi = math.inf, -math.inf
    for x in row_reads:
        if x is None:
            continue
        a = -math.inf if x == 1 else x
        b = math.inf if x == k + 1 else x
        lo, hi = min(lo, a), max(hi, b)
    assert lo <= hi, 'a low-quality reading without any read'
    if hi <= k:
        return 'B'
    if lo > k:
        return 'A'
    return 'M'


def classes(J):
    """Step 5: B, A or M of every reading under each definition."""
    base = pd.Series('B', index=J.index)
    base[J['sign'] == '>'] = 'A'
    low = J.quality == 'LOW'
    out = {'primary': base.copy()}
    for name, positions in (('plan', (-1, 0, 1)), ('S2', (-1, 0))):
        c = base.copy()
        c[low & J.position.isin(positions)] = 'M'
        out[name] = c
    for name, cols in METHODS.items():
        c = base.copy()
        L = J[low]
        reads = zip(*[[None if pd.isna(x) else int(x) for x in L[col]] for col in cols])
        c[L.index] = [method_class(r, k) for r, k in zip(reads, L.k)]
        out[name] = c
    return out


def groups(J, cls):
    """Step 6: n, A, M and the decisions of every group under each definition."""
    rows = []
    for name in DEFINITIONS:
        t = J.assign(c=cls[name]).groupby(['drug', 'plate', 'site', 'U']).c
        cnt = t.value_counts().unstack(fill_value=0)
        for (g, pl, site, U), r in cnt.iterrows():
            A, M = int(r.get('A', 0)), int(r.get('M', 0))
            n = int(r.sum())
            for p in PS:
                rows.append(dict(definition=name, drug=g, plate=pl, site=site, U=U, n=n, A=A, M=M, p=p,
                                 decision=decision(A, M, n, p)))
    G = pd.DataFrame(rows)
    G['order'] = G.definition.map(DEFINITIONS.index)
    return G.sort_values(['order', 'drug', 'plate', 'site', 'p']).drop(columns='order').reset_index(drop=True)


def check_audit(G):
    """Step 7: primary and S2 equal out/cryptic_audit.csv in every group and percentile."""
    A = pd.read_csv(AUDIT)
    compared = 0
    for name in ('primary', 'S2'):
        a = A[A.variant == name].set_index(['drug', 'plate', 'site', 'p'])[['n', 'A', 'M', 'status']]
        g = G[G.definition == name].set_index(['drug', 'plate', 'site', 'p'])[['n', 'A', 'M', 'decision']]
        g = g.rename(columns={'decision': 'status'})
        assert len(a) == len(g) and set(a.index) == set(g.index), f'{name}: the groups differ from cryptic_audit.csv'
        diff = (a.loc[g.index] != g).any(axis=1)
        assert not diff.any(), f'{name}: {int(diff.sum())} rows differ from cryptic_audit.csv, first {g.index[diff][0]}'
        compared += len(g)
    return dict(groups=int(G[['drug', 'plate', 'site']].drop_duplicates().shape[0]), rows_compared=compared,
                differences=0)


def key_text(t):
    g, pl, site = t
    return f'{g} {pl} laboratory {site.replace("site.", "")}'


def summaries(J, cls, G):
    """Step 8."""
    low = J.quality == 'LOW'
    prim = G[G.definition == 'primary'].set_index(['drug', 'plate', 'site', 'p']).decision
    out = {}
    for name in DEFINITIONS:
        c = cls[name]
        s = dict(definition=SENTENCES[name], readings_unclear=int((c == 'M').sum()))
        if name in ('plan', 'S2'):
            s['readings_unclear_by_position'] = {position_label(j): int(((c == 'M') & (J.position == j)).sum())
                                                 for j in (1, 0, -1) if name == 'plan' or j != 1}
        s['readings_above_U'] = int((c == 'A').sum())
        s['low_quality_readings_above_U'] = int(((c == 'A') & low).sum())
        d = G[G.definition == name].set_index(['drug', 'plate', 'site', 'p']).decision
        s['groups'] = {}
        for p in PS:
            v = d.xs(p, level='p').value_counts()
            s['groups'][PCT[p]] = dict(within=int(v.get('within', 0)), above=int(v.get('above', 0)),
                                       unresolved=int(v.get('unresolved', 0)))
        if name != 'primary':
            s['against_primary'] = {}
            for p in PS:
                a, b = prim.xs(p, level='p'), d.xs(p, level='p').loc[prim.xs(p, level='p').index]
                lost = sorted(a.index[(a == 'within') & (b != 'within')])
                gained = sorted(a.index[(a != 'within') & (b == 'within')])
                left_above = sorted(a.index[(a == 'above') & (b != 'above')])
                s['against_primary'][PCT[p]] = dict(
                    within_to_not_within=len(lost), within_to_not_within_groups=[key_text(t) for t in lost],
                    not_within_to_within=len(gained),
                    above_to_not_above=len(left_above), above_to_not_above_groups=[key_text(t) for t in left_above],
                    within_to_above=int(((a == 'within') & (b == 'above')).sum()),
                    above_to_within=int(((a == 'above') & (b == 'within')).sum()))
        out[name] = s
    return out


def reading_methods(J):
    """Step 9."""
    full = J.bashthebug == J.k + 1                       # BashTheBug: growth in every well
    have = J.vizion.notna() & J.bashthebug.notna()
    out = {}
    q = {}
    for quality in ('LOW', 'HIGH'):
        sel = have & (J.quality == quality)
        q[quality] = dict(growth_in_every_well=int((full & sel).sum()), readings=int(sel.sum()),
                          share=share(int((full & sel).sum()), int(sel.sum())))
    out['bashthebug_growth_in_every_well_by_quality'] = q
    low_b = (J.quality == 'LOW') & J.bashthebug.notna()
    pos = {}
    for j in sorted(J.loc[low_b, 'position'].unique()):
        sel = low_b & (J.position == j)
        pos[position_label(int(j))] = dict(growth_in_every_well=int((full & sel).sum()), readings=int(sel.sum()),
                                           share=share(int((full & sel).sum()), int(sel.sum())))
    out['bashthebug_growth_in_every_well_low_quality_by_position'] = pos
    site = {}
    for s in sorted(J.loc[low_b, 'site'].unique()):
        sel = low_b & (J.site == s)
        site[s.replace('site.', 'laboratory ')] = dict(growth_in_every_well=int((full & sel).sum()),
                                                       readings=int(sel.sum()),
                                                       share=share(int((full & sel).sum()), int(sel.sum())))
    out['bashthebug_growth_in_every_well_low_quality_by_laboratory'] = site
    both = (J.quality == 'LOW') & J.vizion.notna() & J.amygda.notna()
    below = both & (J.amygda < J.vizion)
    out['amygda_below_vizion_low_quality'] = dict(readings_amygda_below_vizion=int(below.sum()),
                                                  readings=int(both.sum()), share=share(int(below.sum()), int(both.sum())))
    return out


def main():
    hashes = {}
    for name, h in INPUTS:
        got = sha256(RAW + name)
        assert got == h, f'{name}: SHA-256 {got}, expected {h}'
        hashes[name] = got
    R = readings()
    J = well_scale(join_methods(R))
    check_vizion(J)
    cls = classes(J)
    G = groups(J, cls)
    checks = check_audit(G)
    res = dict(
        inputs=[dict(file='data/cryptic/' + n, sha256=hashes[n]) for n, _ in INPUTS]
        + [dict(file='work/hp/out/cryptic_audit.csv', sha256=sha256(AUDIT))],
        definitions={n: SENTENCES[n] for n in DEFINITIONS},
        join=dict(readings=len(R), joined=len(J),
                  by_quality={q: int((J.quality == q).sum()) for q in ('HIGH', 'MEDIUM', 'LOW')},
                  low_quality_released_reading_is_vizion=True),
        well_index_of_U={f'{g} {pl}': int(k) for (g, pl), k in J.groupby(['drug', 'plate']).k.first().items()},
        summaries=summaries(J, cls, G),
        reading_methods=reading_methods(J),
        checks=dict(against_cryptic_audit=checks),
    )
    with open(OUT + 'cryptic_unclear_definitions.json', 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(json.dumps(res, indent=1, allow_nan=False) + '\n')
    C = G.copy()
    C['U'] = [format(float(v), 'g') for v in C.U]
    C['p'] = [format(float(v), 'g') for v in C.p]
    C[['definition', 'drug', 'plate', 'site', 'U', 'n', 'A', 'M', 'p', 'decision']].to_csv(
        OUT + 'cryptic_unclear_definitions.csv', index=False, lineterminator='\n')
    print('groups with MIC90 within the panel: ' + ', '.join(
        f'{n} {res["summaries"][n]["groups"]["MIC90"]["within"]}' for n in DEFINITIONS))


if __name__ == '__main__':
    main()
