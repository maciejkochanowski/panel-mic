"""Gates of the clustered-sampling study asserted on the STORED outputs only (no pmf store, no recomputation of pmfs).

Reads work/hp/out/cluster_*.csv(.gz) and cluster_checks.json as written by cluster_exact.py and checks, row by row:
  G1  pmf sums: every row's deviation from 1 of the pmf its errors come from is at most 1e-12 (cluster_equal.csv and
      cluster_narms.csv.gz: pmf_sum_dev; cluster_offgrid.csv.gz: sum_dev; cluster_pmfchecks.csv.gz: sum_dev, or
      ext_sum_dev for the scenarios recomputed in extended precision); the ext_precision flags of the grid files agree
      with the pmf checks (every scenario whose float64 pmf missed 1 by more than 1e-13 is flagged, and only those).
  G2  closed-form moments (cluster_pmfchecks.csv.gz): relative error of mean and variance <= 1e-10 (beta-binomial)
      and <= 1e-9 (logit-normal).
  G3  binomial limit: every row with clusters of one isolate (m = 1) in cluster_equal.csv, cluster_remedy.csv.gz and
      cluster_remedy2.csv.gz equals the exact binomial error P(X <= W), P(X >= B) at theta = 1 - p to a relative 1e-12,
      against 40-digit mpmath and against SciPy; (c) with D = 1 and m = 1 no error exceeds alpha.
  G4  thresholds: W < B in cluster_thresholds.csv.gz without inconsistent duplicates; 2,000 stored thresholds of each
      threshold file recomputed with the installed Panel-MIC (W from _W, B from _B_at at the stored design effect).
  G5  convergence of the logit-normal quadrature: every row converged.
  G6  worst case at theta = 1 - p (cluster_monotonicity.csv): no error larger off theta = 1 - p on its own side.
  G7  Monte Carlo (cluster_mc.csv): |MC - exact| <= 4 se for every comparison, z recomputed from the stored columns;
      the stored exact values agree with the grid rows of the same scenario (relative 1e-9).
  G8  consistency: the errors of a scenario are the same in every file that holds them (remedy rows 'none (variant)'
      and R3 c = 1.00, remedy2 rows with g = identity, against cluster_equal.csv and cluster_narms.csv.gz: exactly
      equal); ratio columns equal error / alpha; one Panel-MIC version and wheel SHA-256 across the files.
  G9  cluster_checks.json: gates V0 to V9 passed; V9 and V10 recomputed with the installed Panel-MIC (V10 only when it
      implements the R4b correction).
Writes work/hp/out/cluster_gates.json and exits with status 1 if any gate fails. Run from the folder that contains
work/ (Panel-MIC 3.1.3, NumPy, SciPy, pandas and mpmath installed):

    python3 work/hp/cluster_gates.py --workers 8
"""
import argparse
import json
import math
import multiprocessing as mpc
import sys
from pathlib import Path

sys.path.insert(0, str(Path('./work/hp').resolve()))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.stats import binom  # noqa: E402

import cluster_grid as cg  # noqa: E402

O = cg.OUT
TOL_SUM, TOL_BIN, TOL_MC_EXACT = 1e-12, 1e-12, 1e-9


def rel(a, b):
    return abs(a - b) / abs(b) if b != 0 else abs(a)


def _binom_ref(key):
    from cluster_verify import binom_tails_mp
    n, p, W, B = key
    th = cg.eps(p)
    mw, ma = binom_tails_mp(n, th, W, B)
    sw = float(binom.cdf(W, n, th)) if W >= 0 else 0.0
    sa = float(binom.sf(B - 1, n, th)) if B <= n else 0.0
    return key, (mw, ma, sw, sa)


def gate(name, passed, **kw):
    rec = dict(passed=bool(passed), **kw)
    print(f'{name}: {"PASS" if passed else "FAIL"}', {k: v for k, v in kw.items() if not isinstance(v, (list, dict))})
    return rec


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--out', default=str(O / 'cluster_gates.json'))
    args = ap.parse_args()
    import panel_mic
    import cluster_verify as cv
    G = dict(panel_mic=panel_mic.__version__, tolerances=dict(sum=TOL_SUM, binomial=TOL_BIN, mc_exact=TOL_MC_EXACT,
                                                             ratio=cg.RATIO_TOL, z=4))
    E = pd.read_csv(O / 'cluster_equal.csv')
    N = pd.read_csv(O / 'cluster_narms.csv.gz')
    C = pd.read_csv(O / 'cluster_pmfchecks.csv.gz')
    Off = pd.read_csv(O / 'cluster_offgrid.csv.gz', usecols=['grid', 'model', 'structure', 'rho', 'p', 'sum_dev', 'ext',
                                                             'converged', 'nodes', 'panel_mic_version', 'wheel_sha256'])
    R1 = pd.read_csv(O / 'cluster_remedy.csv.gz', low_memory=False)
    R2 = pd.read_csv(O / 'cluster_remedy2.csv.gz', low_memory=False)
    M = pd.read_csv(O / 'cluster_mc.csv')
    V = pd.read_csv(O / 'cluster_monotonicity.csv')
    T = pd.read_csv(O / 'cluster_thresholds.csv.gz')
    CJ = json.load(open(O / 'cluster_checks.json', encoding='utf-8'))
    missing = [f for f, df in (('cluster_equal.csv', E), ('cluster_narms.csv.gz', N)) if 'ext_precision' not in df]
    for df in (E, N):
        if 'ext_precision' not in df:          # outputs written before the column existed: the flag gate fails below
            df['ext_precision'] = False

    # ---- G1 pmf sums
    stored_pc = np.where(C.ext.astype(bool), C.ext_sum_dev, C.sum_dev)
    eqx = E.groupby(['model', 'k', 'm', 'rho', 'p']).ext_precision.agg(['all', 'any']).reset_index()
    pce = C[C.grid == 'equal'][['model', 'k', 'm', 'rho', 'p', 'ext', 'sum_dev']].copy()
    pce[['k', 'm']] = pce[['k', 'm']].astype(int)
    mm = eqx.merge(pce, on=['model', 'k', 'm', 'rho', 'p'], how='outer', indicator=True)
    flag_bad = int(((mm['_merge'] != 'both') | (mm['all'] != mm['any']) | (mm['all'] != mm.ext.astype(bool))).sum())
    trig_bad = int((C.ext.astype(bool) != (C.sum_dev.abs() > cg.EXT_TRIGGER)).sum())
    g1 = dict(equal_rows=len(E), equal_max_abs_pmf_sum_dev=float(E.pmf_sum_dev.abs().max()),
              equal_rows_ext_precision=int(E.ext_precision.sum()),
              narms_rows=len(N), narms_max_abs_pmf_sum_dev=float(N.pmf_sum_dev.abs().max()),
              narms_rows_ext_precision=int(N.ext_precision.sum()),
              offgrid_rows=len(Off), offgrid_max_abs_sum_dev=float(Off.sum_dev.abs().max()),
              offgrid_rows_ext=int(Off.ext.astype(bool).sum()),
              pmfchecks=len(C), pmfchecks_max_abs_stored_dev=float(np.abs(stored_pc).max()),
              pmfchecks_ext=int(C.ext.astype(bool).sum()), pmfchecks_max_abs_float64_dev=float(C.sum_dev.abs().max()),
              ext_flag_mismatches_equal_vs_pmfchecks=flag_bad, ext_flag_vs_trigger_mismatches=trig_bad,
              files_without_ext_precision_column=missing)
    G['G1_pmf_sums'] = gate('G1 pmf sums', max(g1['equal_max_abs_pmf_sum_dev'], g1['narms_max_abs_pmf_sum_dev'],
                                               g1['offgrid_max_abs_sum_dev'], g1['pmfchecks_max_abs_stored_dev']) <= TOL_SUM
                            and flag_bad == 0 and trig_bad == 0 and not missing, tolerance=TOL_SUM, **g1)

    # ---- G2 moments
    m1, m2 = C[C.model == 1], C[C.model == 2]
    g2 = dict(cases=len(C), max_rel_model1=float(max(m1.mean_rel.max(), m1.var_rel.max())),
              max_rel_model2=float(max(m2.mean_rel.max(), m2.var_rel.max())))
    G['G2_moments'] = gate('G2 moments', g2['max_rel_model1'] <= 1e-10 and g2['max_rel_model2'] <= 1e-9,
                           tolerance_model1=1e-10, tolerance_model2=1e-9, **g2)

    # ---- G3 binomial limit on every m = 1 row of every file
    parts = {'cluster_equal.csv': E[E.m == 1][['n', 'p', 'alpha', 'W', 'B', 'err_within', 'err_above', 'D', 'variant']],
             'cluster_remedy.csv.gz': R1[(R1.grid == 'equal') & (R1.m == 1) & (R1.decision == 'rule')][
                 ['n', 'p', 'alpha', 'W', 'B', 'err_within', 'err_above']],
             'cluster_remedy2.csv.gz': R2[(R2.grid == 'equal') & (R2.m == 1)][['n', 'p', 'alpha', 'W', 'B', 'err_within', 'err_above']]}
    keys = sorted({(int(r.n), float(r.p), int(r.W), int(r.B)) for df in parts.values() for r in df.itertuples()})
    with mpc.get_context('spawn').Pool(args.workers) as pool:
        ref = dict(pool.map(_binom_ref, keys, chunksize=8))
    g3 = dict(distinct_thresholds=len(keys))
    worst_all = 0.0
    for name, df in parts.items():
        wm = ws = 0.0
        over = 0
        where = None
        for r in df.itertuples():
            mw, ma, sw, sa = ref[(int(r.n), float(r.p), int(r.W), int(r.B))]
            a = max(rel(r.err_within, mw), rel(r.err_above, ma))
            b = max(rel(r.err_within, sw), rel(r.err_above, sa))
            over += int(max(a, b) > TOL_BIN)
            if a > wm:
                wm, where = a, f'n={int(r.n)} p={r.p} alpha={r.alpha} W={int(r.W)} B={int(r.B)}'
            ws = max(ws, b)
        g3[name] = dict(rows=len(df), max_rel_vs_mpmath=wm, max_rel_vs_scipy=ws, rows_above_tolerance=over, worst=where)
        worst_all = max(worst_all, wm, ws)
    one = E[(E.m == 1) & (E.D == 1.0)]
    v3c = int(((one.err_within > one.alpha) | (one.err_above > one.alpha)).sum())
    g3['c_rows_D1_m1'] = len(one)
    g3['c_errors_above_alpha'] = v3c
    g3['c_max_ratio'] = float(np.maximum(one.ratio_within, one.ratio_above).max())
    G['G3_binomial_limit'] = gate('G3 binomial limit', worst_all <= TOL_BIN and v3c == 0, tolerance=TOL_BIN, **g3)

    # ---- G4 thresholds
    dup = int(T.duplicated(['n', 'p', 'alpha', 'D']).sum())
    wb = int((T.W >= T.B).sum())
    from panel_mic.wording import _W
    B_at = cg.b_at()
    rec = {}
    for name, df, dcol in (('cluster_thresholds.csv.gz', T, 'D'), ('cluster_remedy2.csv.gz', R2, 'D_for_B')):
        S = df.sample(n=min(2000, len(df)), random_state=20261207)
        W2 = [int(_W(int(n), float(p), float(a), float(d))) for n, p, a, d in zip(S.n, S.p, S.alpha, S.D)]
        B2 = [int(B_at(int(n), float(p), float(a), float(d))) for n, p, a, d in zip(S.n, S.p, S.alpha, S[dcol])]
        rec[name] = dict(sampled=len(S), W_mismatches=int((S.W.to_numpy() != np.array(W2)).sum()),
                         B_mismatches=int((S.B.to_numpy() != np.array(B2)).sum()))
    mis = sum(v['W_mismatches'] + v['B_mismatches'] for v in rec.values())
    G['G4_thresholds'] = gate('G4 thresholds', dup == 0 and wb == 0 and mis == 0, thresholds=len(T), W_not_below_B=wb,
                              inconsistent_duplicates=dup, recheck=rec)

    # ---- G5 convergence
    nc = dict(equal=int((~E.converged.astype(bool)).sum()), narms=int((~N.converged.astype(bool)).sum()),
              offgrid=int((~Off.converged.astype(bool)).sum()), monotonicity=int((~V.converged.astype(bool)).sum()),
              pmfchecks=int((~C.converged.astype(bool)).sum()))
    mx = int(max(E.nodes.max(), N.nodes.max(), Off.nodes.max()))
    G['G5_convergence'] = gate('G5 convergence', sum(nc.values()) == 0 and mx <= 2 ** 18, not_converged=nc, max_nodes=mx)

    # ---- G6 worst case at theta = 1 - p
    viol = 0
    for _, g in V.groupby(['structure', 'model', 'rho', 'p', 'variant', 'alpha']):
        g = g.set_index('theta_factor')
        w1, a1 = g.loc[1.0, 'err_within'], g.loc[1.0, 'err_above']
        viol += int(((g.index > 1) & (g.err_within > w1 * (1 + 1e-12) + 1e-300)).sum())
        viol += int(((g.index < 1) & (g.err_above > a1 * (1 + 1e-12) + 1e-300)).sum())
    G['G6_worst_case'] = gate('G6 worst case', viol == 0, curves=int(len(V) // 8), violations=viol)

    # ---- G7 Monte Carlo
    se = np.sqrt(M.exact * (1 - M.exact) / M.R)
    z = np.where(se > 0, (M.mc - M.exact) / np.where(se > 0, se, 1), np.where(M.mc == M.exact, 0.0, np.inf))
    eqm = M[M.kind == 'equal'].copy()
    eqm['k'] = eqm.label.str.extract(r'k(\d+)_')[0].astype(int)
    eqm['m'] = eqm.label.str.extract(r'_m(\d+)')[0].astype(int)
    eqm['err'] = np.where(eqm.error_type == 'within', 'err_within', 'err_above')
    j = eqm.merge(E, on=['model', 'k', 'm', 'rho', 'p', 'variant', 'alpha'], suffixes=('', '_grid'))
    gv = np.where(j.error_type == 'within', j.err_within, j.err_above)
    d_eq = float(max(rel(a, b) for a, b in zip(j.exact, gv))) if len(j) else None
    nm = M[M.kind == 'narms'].copy()
    nm['gid'] = nm.label.str[1:].astype(int)
    jn = nm.merge(N, on=['gid', 'model', 'rho', 'p', 'variant', 'alpha'])
    gn = np.where(jn.error_type == 'within', jn.err_within, jn.err_above)
    d_n = float(max(rel(a, b) for a, b in zip(jn.exact, gn))) if len(jn) else None
    g7 = dict(comparisons=len(M), beyond_4_se=int((np.abs(z) > 4).sum()), max_abs_z=float(np.abs(z).max()),
              stored_z_max_diff=float(np.nanmax(np.abs(z - M.z))), passed_flags_false=int((~M.passed.astype(bool)).sum()),
              exact_vs_grid_rows=dict(equal_matched=len(j), equal_max_rel=d_eq, narms_matched=len(jn), narms_max_rel=d_n))
    G['G7_monte_carlo'] = gate('G7 Monte Carlo', g7['beyond_4_se'] == 0 and g7['passed_flags_false'] == 0
                               and (d_eq or 0) <= TOL_MC_EXACT and (d_n or 0) <= TOL_MC_EXACT, **g7)

    # ---- G8 consistency between files
    key_e = ['model', 'k', 'm', 'rho', 'p', 'alpha']
    base_e = E[E.variant == 'true'][key_e + ['W', 'B', 'err_within', 'err_above']]
    base_n = N[N.variant.isin(['true', 'est031'])].rename(columns={'variant': 'base_variant'})[
        ['gid', 'model', 'rho', 'p', 'alpha', 'base_variant', 'W', 'B', 'err_within', 'err_above']]
    out = {}

    def cmp(name, df, ref_, on):
        x = df.merge(ref_, on=on, suffixes=('', '_ref'), how='left', indicator=True)
        miss = int((x['_merge'] != 'both').sum())
        x = x[x['_merge'] == 'both']
        diff = int(((x.W != x.W_ref) | (x.B != x.B_ref) | (x.err_within != x.err_within_ref) | (x.err_above != x.err_above_ref)).sum())
        out[name] = dict(rows=len(df), unmatched=miss, differing=diff)
        return miss + diff

    bad = 0
    R1e = R1[(R1.grid == 'equal') & R1.remedy.isin(['none (variant)', 'R3'])]
    R1e = R1e[(R1e.remedy == 'none (variant)') | (R1e.parameter == 'c=1.00')].copy()
    R1e[['k', 'm']] = R1e[['k', 'm']].astype(int)
    for rem, g in R1e.groupby('remedy'):
        bad += cmp(f'remedy equal {rem}', g[key_e + ['W', 'B', 'err_within', 'err_above']], base_e, key_e)
    R1n = R1[(R1.grid == 'narms') & ((R1.remedy == 'none (variant)') | ((R1.remedy == 'R3') & (R1.parameter == 'c=1.00')))].copy()
    R1n['gid'] = R1n.gid.astype(int)
    for rem, g in R1n.groupby('remedy'):
        bad += cmp(f'remedy narms {rem}', g[['gid', 'model', 'rho', 'p', 'alpha', 'base_variant', 'W', 'B', 'err_within', 'err_above']],
                   base_n, ['gid', 'model', 'rho', 'p', 'alpha', 'base_variant'])
    for fam in ('a', 'b'):
        ge = R2[(R2.grid == 'equal') & (R2.family == fam) & (R2.parameter == 1.0)].copy()
        ge[['k', 'm']] = ge[['k', 'm']].astype(int)
        bad += cmp(f'remedy2 equal identity {fam}', ge[key_e + ['W', 'B', 'err_within', 'err_above']], base_e, key_e)
        gn_ = R2[(R2.grid == 'narms') & (R2.family == fam) & (R2.parameter == 1.0)].copy()
        gn_['gid'] = gn_.gid.astype(int)
        bad += cmp(f'remedy2 narms identity {fam}', gn_[['gid', 'model', 'rho', 'p', 'alpha', 'base_variant', 'W', 'B',
                                                         'err_within', 'err_above']],
                   base_n, ['gid', 'model', 'rho', 'p', 'alpha', 'base_variant'])
    # the 'within' error of every remedy2 row equals that of its grid row (W from D is unchanged by R4)
    we = R2[R2.grid == 'equal'].copy()
    we[['k', 'm']] = we[['k', 'm']].astype(int)
    x = we.merge(base_e, on=key_e, suffixes=('', '_ref'))
    w_diff = int((x.err_within != x.err_within_ref).sum()) + int((x.W != x.W_ref).sum())
    out['remedy2 equal within error'] = dict(rows=len(we), matched=len(x), differing=w_diff)
    bad += w_diff + (len(we) - len(x))
    ratio_bad = 0
    for df in (E, N, R2):
        ratio_bad += int(((df.ratio_within != df.err_within / df.alpha) | (df.ratio_above != df.err_above / df.alpha)).sum())
    prov = set()
    for df in (E, N, C, Off, R1, R2, M, V, T):
        prov |= set(zip(df.panel_mic_version.astype(str), df.wheel_sha256.astype(str)))
    G['G8_consistency'] = gate('G8 consistency', bad == 0 and ratio_bad == 0 and len(prov) == 1, comparisons=out,
                               ratio_column_mismatches=ratio_bad, provenance=sorted(prov))

    # ---- G9 recorded gates, V9 and V10 with the installed Panel-MIC
    rec_gates = {g: CJ[g].get('passed') for g in ['V0', 'V1', 'V2', 'V3', 'V4', 'V5', 'V6', 'V7', 'V8', 'V9']}
    v9 = cv.v9()
    from panel_mic import wording
    v10 = cv.v10() if hasattr(wording, '_B_at') else dict(passed=None, note='the installed Panel-MIC has no R4b correction')
    G['G9_recorded_and_paper'] = gate('G9 recorded gates, V9, V10', all(v is True for v in rec_gates.values())
                                      and CJ['V1'].get('max_abs_sum_dev_stored', 1.0) <= TOL_SUM and v9['passed']
                                      and v10['passed'] is not False, recorded=rec_gates,
                                      V1_max_abs_sum_dev_stored=CJ['V1'].get('max_abs_sum_dev_stored'), V9=v9, V10=v10)
    G['all_passed'] = bool(all(v['passed'] for k, v in G.items() if k.startswith('G')))
    json.dump(G, open(args.out, 'w', newline=chr(10), encoding='utf-8'), indent=1, default=lambda o: o.item() if hasattr(o, 'item') else str(o))
    print('all gates passed:', G['all_passed'], '->', args.out)
    return 0 if G['all_passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
