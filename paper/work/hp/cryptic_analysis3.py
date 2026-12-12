"""Analysis 3 of the CRyPTIC plan (ANALYSIS_PLAN_CRyPTIC.md, sha256 b817f648...), reported in full.

Plan, analysis 3, "Previous design predicts next design (different isolates)": for sites that tested a drug on both
plates, the UKMYC5 decision at the UKMYC5 ceiling versus the UKMYC6 decision at the UKMYC6 ceiling. Every disagreement
is listed with n on each plate and the share above the old ceiling. Units with n ratio between plates outside 0.5-2 are
flagged in advance as not comparable.

Units, counts and decisions are those of cryptic_analysis.py (out/cryptic_prior.csv), whose data loading
(cryptic_load.load), long table, counting function and ceilings are imported here. Decisions are Panel-MIC 3.1.0
(rule.py) at alpha = 0.025 per tail for MIC90, P95 and P99. A unit is a site x drug tested on both plates; all 13 drugs
(unchanged, extended and contracted ceilings). Agreement compares the decision (within, above, unresolved); the type of
an unresolved result is given but does not enter agreement, as in results.py (unchanged_ceiling_agreement). The n ratio
is n(UKMYC6) / n(UKMYC5); a unit is comparable if 0.5 <= ratio <= 2.

Share above a ceiling: a reading is known to be above a concentration U only if U is at or below the ceiling of its
plate. The share above the UKMYC5 (old) ceiling is therefore given on UKMYC6 for unchanged and extended ceilings and left
empty for contracted ones, where it cannot be observed; the share above the UKMYC6 ceiling is given on UKMYC5 for
unchanged and contracted ceilings. Shares use all released readings (primary counting).

Primary counting (all released MICs, M = 0) gives the per-unit table. The sensitivity countings S1 and S2 (S2:
low-quality readings at U or above U unclear, S3 Appendix) are summarised in the JSON file only.

Checks; any failure stops the script:
 - the plan and the raw CRyPTIC files have their recorded SHA-256 checksums;
 - every unit, count, flag and decision equals out/cryptic_prior.csv (all three countings);
 - the unchanged-ceiling agreement equals /unchanged_ceiling_agreement of out/results.json (the paper);
 - every decision and unresolved type equals panel_mic.certify called on the counts at the actual ceiling, and every
   decision equals micstats.decision (the separate implementation);
 - n and the counts above each ceiling are recounted from the raw CSV strings without the loading code, and n and A
   at each plate's own ceiling also equal out/recount.json (analysis 4 of the plan).
Writes out/cryptic_analysis3.csv (one row per unit and percentile, primary counting) and out/cryptic_analysis3.json."""
import csv
import hashlib
import json
import re
import sys

import pandas as pd

sys.path.insert(0, './work')
sys.path.insert(0, './work/hp')
import micstats  # noqa: E402
from panel_mic import Reference, certify  # noqa: E402
from rule import ALPHA, PANEL_MIC_VERSION, cause  # noqa: E402
from cryptic_load import DRUGS, load  # noqa: E402
from cryptic_analysis import CON, EXT, PS, U5, U6, counts, long_table  # noqa: E402

H = './work/hp/'
O = H + 'out/'
RAW = './data/cryptic/'
PLAN = (H + 'ANALYSIS_PLAN_CRyPTIC.md', 'b817f648d715bbf73ea6a8f63b6be3c7f1b446be8dfc3cabcb6e09d6eb4239f6')
INPUTS = {'CRyPTIC_reuse_table_20240917.csv': 'f785ae87f2bfb7f39f08d2ca2618a1925a290c39bfdfd5a535995b1827541c1b',
          'cryptic-index_20231027.json': '08d72d7c70f9ee778cd98621b87ca60b6f4947d006a5020541c02b8c37f71845'}
VARIANTS = ('primary', 'S1', 'S2')
CHANGES = ('unchanged', 'extension', 'contraction')
NAME = {0.9: 'MIC90', 0.95: 'P95', 0.99: 'P99'}
RATIO_MIN, RATIO_MAX = 0.5, 2  # plan: n ratio between plates outside 0.5-2 flagged as not comparable
WORD = {'within the panel': 'within', 'above the panel': 'above', 'unresolved': 'unresolved'}
CEILING = {'UKMYC5': U5, 'UKMYC6': U6}
TOL = 1e-9  # concentration comparisons, as in cryptic_analysis.counts


def sha256(path):
    with open(path, 'rb') as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def change_of(g):
    return 'extension' if g in EXT else 'contraction' if g in CON else 'unchanged'


def split(label):
    """'unresolved: readings above U' -> ('unresolved', 'readings above U'); 'within' -> ('within', '')."""
    d, _, kind = label.partition(': ')
    return d, kind


def above(df, U, ceiling):
    """Readings known to be above U (all released readings) on a plate with this ceiling; None if U is above it."""
    return None if U > ceiling + TOL else counts(df, U, 'primary')[1]


def share(k, n):
    return None if k is None else k / n


def units(L, variant):
    """One row per site x drug tested on both plates and percentile, as in cryptic_analysis.py (analysis 3)."""
    rows = []
    for g in DRUGS:
        on5, on6 = L[(L.drug == g) & (L.plate == 'UKMYC5')], L[(L.drug == g) & (L.plate == 'UKMYC6')]
        for site in sorted(set(on5.site) & set(on6.site)):
            d5, d6 = on5[on5.site == site], on6[on6.site == site]
            n5, A5, M5 = counts(d5, U5[g], variant)
            n6, A6, M6 = counts(d6, U6[g], variant)
            if n5 == 0 or n6 == 0:
                continue
            unit = dict(change=change_of(g), drug=g, site=site, U5=U5[g], U6=U6[g], n5=n5, A5=A5, M5=M5, n6=n6, A6=A6, M6=M6,
                        n_ratio=n6 / n5, comparable=n5 <= 2 * n6 and n6 <= 2 * n5)
            assert unit['comparable'] == (RATIO_MIN <= n6 / n5 <= RATIO_MAX)
            if variant == 'primary':
                n5p, n6p = len(d5), len(d6)
                assert (n5p, n6p) == (n5, n6)
                k = {'A5_at_U6': above(d5, U6[g], U5[g]), 'A6_at_U5': above(d6, U5[g], U6[g])}
                unit.update(k, share5_above_U5=A5 / n5, share6_above_U5=share(k['A6_at_U5'], n6),
                            share5_above_U6=share(k['A5_at_U6'], n5), share6_above_U6=A6 / n6)
            for p in PS:
                (d5_, t5), (d6_, t6) = split(cause(A5, M5, n5, p)), split(cause(A6, M6, n6, p))
                rows.append(dict(unit, percentile=NAME[p], p=p, decision5=d5_, type5=t5, decision6=d6_, type6=t6,
                                 agree=d5_ == d6_))
    order = {c: i for i, c in enumerate(CHANGES)}
    rows.sort(key=lambda r: (order[r['change']], r['drug'], r['site'], r['p']))
    return rows


def tally(rows):
    return dict(agree=sum(r['agree'] for r in rows), units=len(rows))


def summary(rows):
    """Agreement by ceiling change and percentile: all units, comparable units (n ratio 0.5-2) and flagged units."""
    out = {}
    for chg in CHANGES + ('all',):
        out[chg] = {}
        for p in PS:
            sel = [r for r in rows if r['p'] == p and chg in ('all', r['change'])]
            out[chg][NAME[p]] = dict(all_units=tally(sel), comparable_units=tally([r for r in sel if r['comparable']]),
                                     flagged_units=tally([r for r in sel if not r['comparable']]))
    return out


def decision_pairs(rows):
    """UKMYC5 -> UKMYC6 decision pairs by ceiling change and percentile, all units."""
    out = {}
    for chg in CHANGES:
        for p in PS:
            c = {}
            for r in rows:
                if r['change'] == chg and r['p'] == p:
                    key = f"{r['decision5']} -> {r['decision6']}"
                    c[key] = c.get(key, 0) + 1
            out[f'{chg}|{NAME[p]}'] = dict(sorted(c.items()))
    return out


def label(d, t):
    return f'{d}: {t}' if t else d


def r4(x):
    return None if x is None else round(x, 4)


def disagreements(rows, full):
    out = []
    for r in rows:
        if r['agree']:
            continue
        x = dict(change=r['change'], drug=r['drug'], site=r['site'], percentile=r['percentile'], n5=r['n5'], n6=r['n6'],
                 n_ratio=round(r['n_ratio'], 3), comparable=r['comparable'], A5=r['A5'], M5=r['M5'], A6=r['A6'],
                 M6=r['M6'], decision5=label(r['decision5'], r['type5']), decision6=label(r['decision6'], r['type6']))
        if full:
            x.update(A6_at_U5=r['A6_at_U5'], share5_above_U5=r4(r['share5_above_U5']), share6_above_U5=r4(r['share6_above_U5']),
                     A5_at_U6=r['A5_at_U6'], share5_above_U6=r4(r['share5_above_U6']), share6_above_U6=r4(r['share6_above_U6']))
        out.append(x)
    return out


# ---------------------------------------------------------------- checks

def check_stored(rows, variant, stored):
    """Units, counts, flags and decisions against out/cryptic_prior.csv (cryptic_analysis.py)."""
    S = stored[stored.variant == variant]
    mine = {(r['drug'], r['site'], r['p']): r for r in rows}
    theirs = {(r.drug, r.site, r.p): r for r in S.itertuples()}
    assert set(mine) == set(theirs) and len(mine) == len(rows) == len(S), variant
    for key, r in mine.items():
        s = theirs[key]
        assert (r['change'], r['n5'], r['A5'], r['M5'], r['n6'], r['A6'], r['M6'], r['comparable']) == \
            (s.change, s.n5, s.A5, s.M5, s.n6, s.A6, s.M6, bool(s.comparable)), (variant, key)
        assert (r['decision5'], r['decision6']) == (split(s.pred)[0], s.outcome), (variant, key)
        if variant == 'primary':
            assert r['share5_above_U5'] == s.share5_above_U5, key
            if r['change'] == 'contraction':  # not observable on UKMYC6: empty in both files
                assert r['share6_above_U5'] is None and pd.isna(s.share6_above_U5), key
            else:
                assert r['share6_above_U5'] == s.share6_above_U5, key
    return len(rows)


def certify_counts(A, M, n, U, p):
    """Panel-MIC decision from n, A and M placed at the actual ceiling U (M readings known only to be above U/2)."""
    rows = [dict(lower=None, upper=U, count=n - A - M), dict(lower=U / 2, upper=None, count=M), dict(lower=U, upper=None, count=A)]
    c = certify(Reference.from_intervals([r for r in rows if r['count'] > 0], iid=True), U, p, alpha=ALPHA)
    assert (c['n'], c['A'], c['M']) == (n, A, M)
    return WORD[c['decision']], c['unresolved_type'] or ''


def check_decisions(rows):
    compared = 0
    for r in rows:
        for pl, U in (('5', r['U5']), ('6', r['U6'])):
            A, M, n = r['A' + pl], r['M' + pl], r['n' + pl]
            assert certify_counts(A, M, n, U, r['p']) == (r['decision' + pl], r['type' + pl]), (r['drug'], r['site'], pl, r['p'])
            assert micstats.decision(A, M, n, r['p'], ALPHA) == r['decision' + pl], (r['drug'], r['site'], pl, r['p'])
            compared += 1
    return compared


def raw_recount():
    """n and readings above each plate's own ceiling and above the other plate's ceiling (where observable), from the
    raw CSV strings; shares no code with cryptic_load.py or cryptic_analysis.py."""
    plate_of = {}
    with open(RAW + 'cryptic-index_20231027.json', encoding='utf-8') as fh:
        for rec in json.load(fh).values():
            m = re.search(r'UKMYC[56]', rec.get('plate_image') or '')
            if m:
                plate_of[rec['filename']] = m.group(0)
    tally_ = {}
    with open(RAW + 'CRyPTIC_reuse_table_20240917.csv', newline='', encoding='utf-8') as fh:
        for row in csv.DictReader(fh):
            plate = plate_of.get(row['VCF'][len('../reproducibility/'):])
            if plate is None:
                continue
            site = row['UNIQUEID'].split('.subj')[0]
            for drug in DRUGS:
                s = row[drug + '_MIC'].strip()
                if s in ('', 'NA'):
                    continue
                t = tally_.setdefault((drug, plate, site), dict(n=0, U5=0, U6=0))
                t['n'] += 1
                top = CEILING[plate][drug]
                for name, U in (('U5', U5[drug]), ('U6', U6[drug])):
                    if U <= top + TOL:  # observable on this plate
                        t[name] += s.startswith('>') or (not s.startswith('<=') and float(s) > U + TOL)
                    else:
                        t[name] = None
    return tally_


def check_recount(rows):
    raw = raw_recount()
    with open(O + 'recount.json', encoding='utf-8') as fh:
        shipped = json.load(fh)
    compared = set()
    for r in rows:
        t5, t6 = raw[(r['drug'], 'UKMYC5', r['site'])], raw[(r['drug'], 'UKMYC6', r['site'])]
        assert (t5['n'], t5['U5'], t5['U6']) == (r['n5'], r['A5'], r['A5_at_U6']), (r['drug'], r['site'])
        assert (t6['n'], t6['U6'], t6['U5']) == (r['n6'], r['A6'], r['A6_at_U5']), (r['drug'], r['site'])
        assert shipped[f"{r['drug']}|UKMYC5|{r['site']}"] == [r['n5'], r['A5']], (r['drug'], r['site'])
        assert shipped[f"{r['drug']}|UKMYC6|{r['site']}"] == [r['n6'], r['A6']], (r['drug'], r['site'])
        compared.add((r['drug'], r['site']))
    return len(compared)


def plan_text():
    with open(PLAN[0], encoding='utf-8') as fh:
        lines = fh.read().split('\n')
    i = next(k for k, s in enumerate(lines) if s.startswith('3. Previous design'))
    j = next(k for k in range(i + 1, len(lines)) if lines[k].startswith('4. '))
    return ' '.join(s.strip() for s in lines[i:j])


def save_json(obj, path):
    with open(path, 'w', encoding='utf-8', newline='\n') as fh:
        json.dump(obj, fh, indent=1, allow_nan=False)
        fh.write('\n')


CSV_COLUMNS = ['change', 'drug', 'site', 'percentile', 'p', 'U5', 'U6', 'n5', 'A5', 'M5', 'n6', 'A6', 'M6', 'n_ratio',
               'comparable', 'decision5', 'type5', 'decision6', 'type6', 'agree', 'A6_at_U5', 'share5_above_U5',
               'share6_above_U5', 'A5_at_U6', 'share5_above_U6', 'share6_above_U6']


def write_csv(rows, path):
    df = pd.DataFrame(rows)[CSV_COLUMNS]
    for c in ('U5', 'U6'):
        df[c] = [format(float(v), 'g') for v in df[c]]
    for c in ('A6_at_U5', 'A5_at_U6'):
        df[c] = df[c].astype('Int64')
    with open(path, 'w', encoding='utf-8', newline='\n') as fh:
        df.to_csv(fh, index=False, lineterminator='\n')


def main():
    assert sha256(PLAN[0]) == PLAN[1], 'analysis plan changed'
    for f, h in INPUTS.items():
        assert sha256(RAW + f) == h, f
    L = long_table(load())
    stored = pd.read_csv(O + 'cryptic_prior.csv', float_precision='round_trip')   # exact floats with every pandas version
    rows = {v: units(L, v) for v in VARIANTS}
    stored_compared = sum(check_stored(rows[v], v, stored) for v in VARIANTS)
    decisions_compared = sum(check_decisions(rows[v]) for v in VARIANTS)
    recount_compared = check_recount(rows['primary'])

    P = rows['primary']
    agreement = summary(P)
    with open(O + 'results.json', encoding='utf-8') as fh:
        paper = json.load(fh)['unchanged_ceiling_agreement']
    mine = {str(p): dict(units=agreement['unchanged'][NAME[p]]['all_units']['units'],
                         agree=agreement['unchanged'][NAME[p]]['all_units']['agree']) for p in PS}
    assert mine == paper, (mine, paper)

    first = [r for r in P if r['p'] == PS[0]]
    flagged = [dict(change=r['change'], drug=r['drug'], site=r['site'], n5=r['n5'], n6=r['n6'], n_ratio=round(r['n_ratio'], 3))
               for r in first if not r['comparable']]
    res = dict(
        plan=dict(file='ANALYSIS_PLAN_CRyPTIC.md', sha256=PLAN[1], analysis_3=plan_text()),
        panel_mic_version=PANEL_MIC_VERSION, alpha_per_tail=ALPHA, percentiles={NAME[p]: p for p in PS},
        counting='primary (all released MICs, M = 0); S1 and S2 under sensitivity',
        ceilings={g: dict(change=change_of(g), UKMYC5=U5[g], UKMYC6=U6[g]) for g in DRUGS},
        units=dict({c: sum(r['change'] == c for r in first) for c in CHANGES}, all=len(first),
                   sites=len({r['site'] for r in first}), drugs=len({r['drug'] for r in first})),
        comparability=dict(rule='comparable if 0.5 <= n(UKMYC6) / n(UKMYC5) <= 2', flagged=len(flagged),
                           flagged_by_change={c: sum(f['change'] == c for f in flagged) for c in CHANGES}, flagged_units=flagged),
        agreement=agreement,
        decision_pairs=decision_pairs(P),
        disagreements=dict(count=sum(not r['agree'] for r in P),
                           by_change={c: {NAME[p]: sum(not r['agree'] for r in P if r['change'] == c and r['p'] == p) for p in PS}
                                      for c in CHANGES},
                           rows=disagreements(P, full=True)),
        sensitivity={v: dict(units=sum(r['p'] == PS[0] for r in rows[v]), agreement=summary(rows[v]),
                             disagreements=disagreements(rows[v], full=False)) for v in VARIANTS[1:]},
        paper_unchanged_ceiling_agreement=dict(results_json=paper, reproduced=True),
        checks=dict(plan_sha256=True, inputs_sha256=INPUTS,
                    stored_rows_compared=stored_compared, stored_differences=0,
                    decisions_compared_panel_mic_certify=decisions_compared, panel_mic_differences=0,
                    decisions_compared_micstats=decisions_compared, micstats_differences=0,
                    recount_units_compared=recount_compared, recount_differences=0),
        notes=['A unit is a site x drug with readings on both plates; agreement compares within, above and unresolved, '
               'the type of an unresolved result does not enter it (as in the paper).',
               'Share above the UKMYC5 ceiling on UKMYC6: not observable for contracted ceilings (empty); the share '
               'above the UKMYC6 ceiling is given on both plates there. out/cryptic_prior.csv leaves the column '
               'share6_above_U5 empty for contracted drugs as well.',
               'Type of an unresolved result: Panel-MIC (group size below the minimum for a decision within the panel).'])
    write_csv(P, O + 'cryptic_analysis3.csv')
    save_json(res, O + 'cryptic_analysis3.json')
    print('cryptic_analysis3:', res['units'], 'disagreements', res['disagreements']['count'], 'flagged', len(flagged),
          'checks', res['checks']['stored_rows_compared'], res['checks']['decisions_compared_panel_mic_certify'],
          res['checks']['recount_units_compared'])


if __name__ == '__main__':
    main()
