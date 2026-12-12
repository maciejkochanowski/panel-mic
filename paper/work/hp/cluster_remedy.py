"""Remedy evaluation and summaries of the clustered-sampling study.

Trigger: in the realistic region, (i) every real NARMS structure at rho in {0.031, 0.033} with variants `true`
and `est031`, and (ii) equal clusters with k >= 2 and rho <= 0.05 with variant `true` (both models), an exact
error above alpha by more than a relative 1e-9 makes the remedy evaluation mandatory. Remedies change only the
D given to Panel-MIC's thresholds (cluster_grid.thresholds: panel_mic.wording._W and _B_at, the same D on both
sides) or declare a group unresolved, and are evaluated with the same exact pmfs:
R1 Korn-Graubard degrees of freedom, D_df = D (t_{k-1, 1-alpha} / t_{n-1, 1-alpha})^2 (k = 1: no decision);
R2 a minimum number of clusters k_min (fewer clusters: no decision); R1 + R2; R3 a calibrated inflation c D on
c = 1.00, 1.05, ..., 3.00 (required only if none of R1, R2, R1 + R2 works; evaluated here in every case to compare
decision costs). Each remedy is applied to the D of variant `true` and,
for the NARMS structures at rho = 0.033, also to the D of variant `est031` (the D a user would actually have).
Called by cluster_exact.py (stages remedy, summary); run from the folder that contains work/ and data/.
"""
import json
import time

import numpy as np
import pandas as pd
from scipy.stats import t as tdist

import cluster_grid as cg

KMIN = [2, 3, 4, 5, 6, 8, 10, 12]
C_GRID = [round(1 + 0.05 * i, 2) for i in range(41)]
TOL = 1 + cg.RATIO_TOL


def realistic_equal(E):
    return (E.k >= 2) & (E.rho <= 0.05) & (E.variant == 'true')


def realistic_narms(Nr):
    return Nr.variant.isin(['true', 'est031'])


def d_df(d, k, n, alpha):
    return d * (tdist.ppf(1 - alpha, k - 1) / tdist.ppf(1 - alpha, n - 1)) ** 2


def _where(df, cols):
    # idxmax returns the first largest row in the order of df; the grid files are sorted (equal clusters by model, k, m,
    # rho, p, alpha, variant; NARMS by group id, ...), so exact ties go to the smallest k and m, or the smallest group id
    if not len(df):
        return None
    r = df.loc[df[['ratio_within', 'ratio_above']].max(axis=1).idxmax()]
    return {c: (r[c].item() if hasattr(r[c], 'item') else r[c]) for c in cols if c in r}


# ---------------------------------------------------------------- remedy tasks (exact tails from stored pmfs)
# ---------------------------------------------------------------- remedy tasks (exact tails from stored pmfs)
# Internal numeric layout: grid 0 equal / 1 narms; base 0 true / 1 est031; remedy 0 none, 1 R1, 2 R2, 12 R1+R2, 3 R3;
# par = k_min (R2, R1+R2) or c (R3); decided False when the remedy gives no decision.
NUM = ['grid', 'gid', 'k', 'm', 'n', 'm_tilde', 'rho', 'p', 'model', 'alpha', 'base', 'remedy', 'par', 'D_used', 'W', 'B',
       'err_within', 'err_above', 'decided']
REM_NAME = {0: 'none (variant)', 1: 'R1', 2: 'R2', 12: 'R1+R2', 3: 'R3'}


def _r1_r3(n, k, p, alpha, dbase, cs):
    """(remedy, parameter, D, W, B, decided) of R1 and of R3 for every c; the tails are added by _with_tails."""
    out = []
    if k >= 2:
        d = d_df(dbase, k, n, alpha)
        W, B = cg.thresholds(n, p, alpha, d)
        out.append((1, np.nan, d, W, B, True))
    else:
        out.append((1, np.nan, np.nan, -1, n + 1, False))
    for c in cs:
        d = c * dbase
        W, B = cg.thresholds(n, p, alpha, d)
        out.append((3, c, d, W, B, True))
    return out


def _with_tails(model, theta, rho, sizes, pmf, nodes, prov, rules):
    """rules: list of (alpha, remedy, parameter, D, W, B, decided). Exact tails from the stored float64 pmf, with the
    extended-precision trigger of the grid stage (cluster_grid.stored_tails): a scenario recomputed there in extended
    precision is recomputed here in the same way, so its R1 and R3 errors come from the same pmf as its grid rows."""
    pos = [i for i, r in enumerate(rules) if r[6]]
    tl, _ = cg.stored_tails(model, theta, rho, sizes, pmf, [(rules[i][4], rules[i][5]) for i in pos], nodes, prov)
    tails = dict(zip(pos, tl))
    return [r + tuple(tails.get(i, (0.0, 0.0))) for i, r in enumerate(rules)]


def equal_remedy_task(t):
    model, m, ks, rho, p, cs = t
    z = np.load(cg.STORE / 'equal' / f'M{model}_m{m}_r{rho}_p{p}.npz')
    nodes = int(z['nodes'])
    th, prov = cg.eps(p), cg.Provider()
    rows = []
    for k in ks:
        n = k * m
        pmf = z[f'k{k}']
        dt = 1 + (m - 1) * rho
        rules = [(a,) + x for a in cg.ALPHAS for x in _r1_r3(n, k, p, a, dt, cs)]
        for a, rem, par, d, W, B, dec, ew, ea in _with_tails(model, th, rho, [m] * k, pmf, nodes, prov, rules):
            rows.append((0, np.nan, k, m, n, float(m), rho, p, model, a, 0, rem, par, d, W, B, ew, ea, dec))
    return pd.DataFrame(rows, columns=NUM)


def narms_remedy_task(t):
    model, chunk, ginfo, cs = t
    idx = pd.read_csv(cg.STORE / 'narms' / f'M{model}_c{chunk}.csv')
    arr = np.load(cg.STORE / 'narms' / f'M{model}_c{chunk}.npy')
    prov = cg.Provider()
    rows = []
    for r in idx.itertuples():
        g = ginfo[int(r.gid)]
        pmf = arr[r.offset:r.offset + r.length]
        n, k, mt = g['n'], g['k'], g['m_tilde']
        bases = [(0, 1 + (mt - 1) * r.rho)] + ([(1, 1 + (mt - 1) * 0.031)] if r.rho == 0.033 else [])
        rules = [(bv, a) + x for bv, dbase in bases for a in cg.ALPHAS for x in _r1_r3(n, k, r.p, a, dbase, cs)]
        tl = _with_tails(model, cg.eps(r.p), r.rho, g['sizes'], pmf, int(r.nodes), prov,
                         [x[1:] for x in rules])
        for (bv, *_), (a, rem, par, d, W, B, dec, ew, ea) in zip(rules, tl):
            rows.append((1, int(r.gid), k, np.nan, n, mt, r.rho, r.p, model, a, bv, rem, par, d, W, B, ew, ea, dec))
    return pd.DataFrame(rows, columns=NUM)


def _tasks(E, Nr, cs):
    eq = E[['model', 'm', 'k', 'rho', 'p']].drop_duplicates()
    et = [(int(model), int(m), tuple(sorted(int(x) for x in g.k.unique())), float(rho), float(p), cs)
          for (model, m, rho, p), g in eq.groupby(['model', 'm', 'rho', 'p'])]
    gi = Nr[['gid', 'n', 'k', 'm_tilde']].drop_duplicates('gid')
    S = pd.read_csv(cg.OUT / 'cluster_narms_structure.csv', dtype={'sizes': str}).sort_values(cg.KEYS).reset_index(drop=True)
    sizes = {i: [int(x) for x in v.split(';')] for i, v in enumerate(S.sizes)}      # gid = row of the sorted structure file
    ginfo = {int(r.gid): dict(n=int(r.n), k=int(r.k), m_tilde=float(r.m_tilde), sizes=sizes[int(r.gid)]) for r in gi.itertuples()}
    nt = []
    for f in sorted((cg.STORE / 'narms').glob('M*_c*.npy')):
        model, chunk = f.stem.split('_')
        nt.append((int(model[1:]), int(chunk[1:]), ginfo, cs))
    return et, nt


def base_rows(E, Nr):
    """Rows of the unremedied variants (true; est031 for NARMS at rho = 0.033) in the numeric layout."""
    bE = E[E.variant == 'true']
    bE = pd.DataFrame(dict(grid=0, gid=np.nan, k=bE.k, m=bE.m.astype(float), n=bE.n, m_tilde=bE.m.astype(float), rho=bE.rho,
                           p=bE.p, model=bE.model, alpha=bE.alpha, base=0, remedy=0, par=np.nan, D_used=bE.D, W=bE.W, B=bE.B,
                           err_within=bE.err_within, err_above=bE.err_above, decided=True))
    bN = Nr[Nr.variant.isin(['true', 'est031'])]
    bN = pd.DataFrame(dict(grid=1, gid=bN.gid.astype(float), k=bN.k, m=np.nan, n=bN.n, m_tilde=bN.m_tilde, rho=bN.rho, p=bN.p,
                           model=bN.model, alpha=bN.alpha, base=(bN.variant == 'est031').astype(int), remedy=0, par=np.nan,
                           D_used=bN.D, W=bN.W, B=bN.B, err_within=bN.err_within, err_above=bN.err_above, decided=True))
    return pd.concat([bE, bN], ignore_index=True)[NUM]


def _derive_r2(base, r1):
    """R2 (k < k_min: no decision) and R1 + R2 rows from the base rows and the R1 rows."""
    out = []
    for km in KMIN:
        for src, code in ((base, 2), (r1, 12)):
            d = src.copy()
            low = (d.k < km).to_numpy()
            d['remedy'], d['par'] = code, float(km)
            d.loc[low, ['err_within', 'err_above']] = 0.0
            d.loc[low, 'W'] = -1
            d.loc[low, 'B'] = d.loc[low, 'n'] + 1
            d.loc[low, 'D_used'] = np.nan
            d.loc[low, 'decided'] = False
            out.append(d)
    return pd.concat(out, ignore_index=True)


def _par_label(rem, par):
    if rem in (2, 12):
        return f'k_min={int(par)}'
    if rem == 3:
        return f'c={par:.2f}'
    return 'df' if rem == 1 else ''


def to_layout(X):
    """Numeric layout -> the written layout (one row per structure, rho, p, model, alpha, remedy, parameter)."""
    out = pd.DataFrame(dict(
        grid=np.where(X.grid == 0, 'equal', 'narms'),
        structure=np.where(X.grid == 0, 'k' + X.k.astype(int).astype(str) + '_m' + X.m.fillna(0).astype(int).astype(str),
                           'g' + X.gid.fillna(-1).astype(int).astype(str)),
        gid=X.gid, k=X.k, m=X.m, n=X.n, m_tilde=X.m_tilde, rho=X.rho, p=X.p, model=X.model, alpha=X.alpha,
        base_variant=np.where(X.base == 0, 'true', 'est031'),
        remedy=X.remedy.map(REM_NAME), parameter=[_par_label(r, q) for r, q in zip(X.remedy, X.par)],
        D_used=X.D_used, W=X.W.astype(int), B=X.B.astype(int), err_within=X.err_within, err_above=X.err_above,
        decision=np.where(X.decided, 'rule', 'no decision')))
    return out


def _assess(X):
    """Max ratio and violations over the realistic region for every remedy and parameter."""
    X = X.assign(ratio=np.maximum(X.err_within, X.err_above) / X.alpha)
    real = (X.grid == 1) | ((X.grid == 0) & (X.k >= 2) & (X.rho <= 0.05))
    out = []
    for (rem, par), g in X[real].groupby(['remedy', X.par.fillna(-1)], sort=True):
        par = None if par == -1 else par
        rec = dict(remedy=REM_NAME[rem], parameter=_par_label(rem, par if par is not None else np.nan), scenarios=len(g),
                   violations=int((g.ratio > TOL).sum()), max_ratio=float(g.ratio.max()),
                   no_decision=int((~g.decided.astype(bool)).sum()))
        for model in (1, 2):
            gm = g[g.model == model]
            rec[f'violations_model{model}'] = int((gm.ratio > TOL).sum())
            rec[f'max_ratio_model{model}'] = float(gm.ratio.max()) if len(gm) else None
        for gc, grid in ((0, 'equal'), (1, 'narms')):
            gg = g[g.grid == gc]
            rec[f'violations_{grid}'] = int((gg.ratio > TOL).sum())
            rec[f'max_ratio_{grid}'] = float(gg.ratio.max()) if len(gg) else None
        # equal clusters whose unremedied D (variant true) lies in Panel-MIC's accepted range [1, 100]
        ge = g[(g.grid == 0) & (1 + (g.m - 1) * g.rho <= 100)]
        rec['violations_equal_D_le_100'] = int((ge.ratio > TOL).sum())
        rec['max_ratio_equal_D_le_100'] = float(ge.ratio.max()) if len(ge) else None
        w = g.loc[g.ratio.idxmax()]
        rec['worst'] = dict(grid='equal' if w.grid == 0 else 'narms', k=int(w.k), m=None if np.isnan(w.m) else int(w.m),
                            gid=None if np.isnan(w.gid) else int(w.gid), n=int(w.n), m_tilde=float(w.m_tilde), rho=float(w.rho),
                            p=float(w.p), model=int(w.model), alpha=float(w.alpha), base_variant='true' if w.base == 0 else 'est031',
                            D_used=float(w.D_used), err_within=float(w.err_within), err_above=float(w.err_above))
        if rec['violations']:
            v = g[g.ratio > TOL]
            rec['violating_k'] = {int(k): int(c) for k, c in v.k.value_counts().sort_index().items()}
        rec['restores'] = rec['violations'] == 0
        out.append(rec)
    return out


# ---------------------------------------------------------------- decision costs on the NARMS MIC90 groups
def decision_costs(remedies):
    """Within / above / unresolved MIC90 decisions (p = 0.9, alpha = 0.025) of the NARMS groups for each remedy."""
    D = pd.read_csv(cg.OUT / 'design_effect_groups.csv')
    S = pd.read_csv(cg.OUT / 'cluster_narms_structure.csv', dtype={'sizes': str})
    D = D.merge(S[cg.KEYS + ['k']], on=cg.KEYS)

    def dec(n, A, M, d):
        if d is None:
            return 'unresolved'
        W, B = cg.thresholds(n, 0.9, 0.025, d)
        return 'within' if A + M <= W else ('above' if A >= B else 'unresolved')
    one = [dec(n, a, m, 1.0) for n, a, m in zip(D.n, D.A, D.M)]
    out = []
    for rho in cg.RHO_NARMS:
        bases = [('true', None)] + ([('est031', 0.031)] if rho == 0.033 else [])
        for bv, r_used in bases:
            rr = rho if r_used is None else r_used
            dbase = [1 + (mt - 1) * rr for mt in D.m_tilde]
            truth = [dec(n, a, m, d) for n, a, m, d in zip(D.n, D.A, D.M, dbase)]
            cand = [('none (D = 1)', '', one), (f'variant {bv}', '', truth)]
            for rem, par in remedies:
                if rem == 'R1':
                    ds = [d_df(d, k, n, 0.025) if k >= 2 else None for d, k, n in zip(dbase, D.k, D.n)]
                elif rem == 'R2':
                    km = int(par.split('=')[1])
                    ds = [d if k >= km else None for d, k in zip(dbase, D.k)]
                elif rem == 'R1+R2':
                    km = int(par.split('=')[1])
                    ds = [d_df(d, k, n, 0.025) if k >= km else None for d, k, n in zip(dbase, D.k, D.n)]
                else:
                    c = float(par.split('=')[1])
                    ds = [c * d for d in dbase]
                if rem in ('R2',):
                    dd = [t if d is not None else 'unresolved' for t, d in zip(truth, ds)]
                else:
                    dd = [dec(n, a, m, d) for n, a, m, d in zip(D.n, D.A, D.M, ds)]
                cand.append((rem, par, dd))
            for rem, par, dd in cand:
                out.append(dict(rho=rho, base_variant=bv, remedy=rem, parameter=par,
                                within=dd.count('within'), above=dd.count('above'), unresolved=dd.count('unresolved'),
                                changed_vs_D1=sum(x != y for x, y in zip(dd, one)),
                                within_lost_vs_D1=sum(y == 'within' and x != 'within' for x, y in zip(dd, one)),
                                above_lost_vs_D1=sum(y == 'above' and x != 'above' for x, y in zip(dd, one)),
                                changed_vs_variant=sum(x != y for x, y in zip(dd, truth)),
                                within_lost_vs_variant=sum(y == 'within' and x != 'within' for x, y in zip(dd, truth)),
                                above_lost_vs_variant=sum(y == 'above' and x != 'above' for x, y in zip(dd, truth)),
                                reversals_vs_D1=sum({x, y} == {'within', 'above'} for x, y in zip(dd, one))))
    return out


# ---------------------------------------------------------------- trigger
def trigger_info(E, Nr):
    re_, rn = E[realistic_equal(E)], Nr[realistic_narms(Nr)]
    info = dict(region='(i) every NARMS structure at rho 0.031 and 0.033 with variants true and est031; '
                       '(ii) equal clusters with k >= 2 and rho <= 0.05 with variant true; both models',
                tolerance_relative=cg.RATIO_TOL)
    for name, df, cols in (('equal', re_, ['model', 'k', 'm', 'n', 'rho', 'p', 'alpha', 'variant', 'err_within', 'err_above']),
                           ('narms', rn, cg.KEYS + ['gid', 'model', 'k', 'n', 'm_tilde', 'rho', 'p', 'alpha', 'variant',
                                                    'err_within', 'err_above'])):
        r = np.maximum(df.ratio_within, df.ratio_above)
        info[name] = dict(scenarios=len(df), violations=int((r > TOL).sum()),
                          violations_within=int((df.ratio_within > TOL).sum()), violations_above=int((df.ratio_above > TOL).sum()),
                          max_ratio=float(r.max()), worst=_where(df, cols))
        for model in (1, 2):
            rm = r[df.model == model]
            info[name][f'violations_model{model}'] = int((rm > TOL).sum())
            info[name][f'max_ratio_model{model}'] = float(rm.max())
    info['triggered'] = bool(info['equal']['violations'] + info['narms']['violations'] > 0)
    return info



def stage_remedy(cfg, pool, args):
    from cluster_exact import log, save_json, with_prov
    E = pd.read_csv(cg.OUT / 'cluster_equal.csv')
    Nr = pd.read_csv(cg.OUT / 'cluster_narms.csv.gz')
    info = trigger_info(E, Nr)
    log('trigger', info['triggered'], 'violations equal', info['equal']['violations'], 'narms', info['narms']['violations'])
    res = dict(trigger=info)
    if not info['triggered']:
        res['skipped'] = 'the D correction holds every exact error at or below alpha in the realistic region'
        save_json(res, cg.OUT / 'cluster_remedy.json')
        # empty outputs, so that no remedy rows or thresholds of an earlier run can be read by the later stages
        cg.write_csv_gz(with_prov(to_layout(pd.DataFrame(columns=NUM))), cg.OUT / 'cluster_remedy.csv.gz')
        pd.DataFrame(columns=['n', 'p', 'alpha', 'D', 'W', 'B']).to_csv(cg.STORE / 'thr_remedy.csv', index=False, lineterminator='\n')
        return
    t0 = time.time()
    # R1 and the whole R3 grid in one pass (R3 is evaluated even when R1 restores the error, to compare costs)
    et, nt = _tasks(E, Nr, C_GRID)
    parts = list(pool.imap_unordered(equal_remedy_task, et)) + list(pool.imap_unordered(narms_remedy_task, nt))
    X = pd.concat(parts, ignore_index=True)
    del parts
    R1, R3 = X[X.remedy == 1].reset_index(drop=True), X[X.remedy == 3].reset_index(drop=True)
    base = base_rows(E, Nr)
    r2 = _derive_r2(base, R1)
    ALL = pd.concat([base, R1, r2, R3], ignore_index=True)
    # fixed row order (the remedy tasks finish in any order); the key is unique. idxmax in _assess then names, among
    # exactly equal largest ratios, the first row of this order: equal clusters before NARMS, smallest group id, k, m, ...
    ALL = ALL.sort_values(['grid', 'gid', 'k', 'm', 'rho', 'p', 'model', 'alpha', 'base', 'remedy', 'par'],
                          kind='mergesort').reset_index(drop=True)
    assess = _assess(ALL)
    log('remedy assessment', [(a['remedy'], a['parameter'], a['violations'], round(a['max_ratio'], 4)) for a in assess
                              if a['remedy'] != 'R3' or a['parameter'] in ('c=1.10', 'c=1.20', 'c=1.30', 'c=1.50', 'c=2.00')])
    r3ok = [a for a in assess if a['remedy'] == 'R3' and a['restores']]
    cstar = min(float(a['parameter'].split('=')[1]) for a in r3ok) if r3ok else None
    # restoring for every larger c as well?
    r3_mono = bool(cstar is not None and all(a['restores'] for a in assess if a['remedy'] == 'R3' and float(a['parameter'].split('=')[1]) >= cstar))

    def cmin(*keys):
        ok = [float(a['parameter'].split('=')[1]) for a in assess if a['remedy'] == 'R3' and all(a[k] == 0 for k in keys)]
        return min(ok) if ok else None
    c_sub = dict(narms_only=cmin('violations_narms'), narms_and_equal_D_le_100=cmin('violations_narms', 'violations_equal_D_le_100'),
                 model1_only=cmin('violations_model1'))
    thr = ALL[ALL.decided.astype(bool) & ALL.remedy.isin([1, 3])][['n', 'p', 'alpha', 'D_used', 'W', 'B']].rename(columns={'D_used': 'D'})
    thr.drop_duplicates().to_csv(cg.STORE / 'thr_remedy.csv', index=False, lineterminator='\n', float_format='%.17g')
    # written rows: all remedies; R3 for c up to the smallest restoring c (or c = 1.5, 2, 2.5, 3 when none restores)
    keep_c = [c for c in C_GRID if c <= cstar + 1e-9] if cstar is not None else [1.5, 2.0, 2.5, 3.0]
    W_ = ALL[(ALL.remedy != 3) | ALL.par.round(2).isin(keep_c)]
    cg.write_csv_gz((with_prov(to_layout(W_.iloc[i:i + 500_000])) for i in range(0, len(W_), 500_000)),
                    cg.OUT / 'cluster_remedy.csv.gz', float_format='%.17g')
    rem_list = [('R1', 'df')] + [('R2', f'k_min={k}') for k in KMIN] + [('R1+R2', f'k_min={k}') for k in KMIN]
    for c in sorted({c for c in [cstar] + list(c_sub.values()) if c is not None}):
        rem_list.append(('R3', f'c={c:.2f}'))
    costs = decision_costs(rem_list)
    res.update(assessment=assess, decision_costs=costs, r3_smallest_c=cstar, r3_smallest_c_subsets=c_sub,
               r3_restores_for_all_larger_c=r3_mono,
               r3_rows_written_for_c=keep_c,
               note='R3 is evaluated in the same pass as R1 even when R1 restores the error, to compare decision costs.')
    restoring = [(a['remedy'], a['parameter']) for a in assess if a['restores'] and a['remedy'] != 'none (variant)'
                 and (a['remedy'] != 'R3' or a['parameter'] == f'c={cstar:.2f}')]
    lost = {}
    for c in costs:
        key = (c['remedy'], c['parameter'])
        if key in restoring:
            lost[key] = lost.get(key, 0) + c['within_lost_vs_variant'] + c['above_lost_vs_variant']
    res['restoring'] = [dict(remedy=k[0], parameter=k[1], decisions_lost_vs_variant_total=v)
                        for k, v in sorted(lost.items(), key=lambda kv: kv[1])]
    res['least_costly'] = res['restoring'][0] if res['restoring'] else None
    save_json(res, cg.OUT / 'cluster_remedy.json')
    log('remedy done in %.0fs; smallest restoring c = %s; least costly %s' % (time.time() - t0, cstar, res['least_costly']))


# ---------------------------------------------------------------- out-of-grid check of the remedies
# R3's c is calibrated on the grid; it is checked here on structures and rho values that are not on the grid.
OFF_K = [2, 3, 7, 12, 25, 40, 70, 150, 300, 700, 1500]
OFF_M = [4, 7, 15, 30, 75, 150, 300, 700, 1500, 3000]
OFF_RHO = [0.015, 0.025, 0.04, 0.045]
OFF_RHO_NARMS = [0.02, 0.04, 0.05]
OFF_C = [round(1 + 0.05 * i, 2) for i in range(1, 11)]          # 1.05 ... 1.50


def _off_rules(dt, k, n, alpha):
    rules = [('true', '', dt)]
    if k >= 2:
        rules.append(('R1', 'df', d_df(dt, k, n, alpha)))
    rules += [('R3', f'c={c:.2f}', c * dt) for c in OFF_C]
    return rules


def _off_eval(model, th, rho, p, structs, prov):
    """structs: list of (base dict, sizes, n, k, D_true). Returns rows with errors for every rule and alpha."""
    tts, keys = [], []
    for base, sizes, n, k, dt in structs:
        tt, kk = [], []
        for a in cg.ALPHAS:
            for rule, par, d in _off_rules(dt, k, n, a):
                tt.append(cg.thresholds(n, p, a, d))
                kk.append((a, rule, par, d))
        tts.append(tt)
        keys.append(kk)
    res = cg.evaluate_set(model, th, rho, [s[1] for s in structs], tts, prov)     # extended precision when triggered
    rows = []
    for (base, sizes, n, k, dt), tt, kk, r in zip(structs, tts, keys, res):
        # sum_dev: deviation from 1 of the pmf the errors come from (the extended-precision pmf when ext)
        for (a, rule, par, d), (W, B), (ew, ea) in zip(kk, tt, r['tails']):
            rows.append(dict(base, n=n, k=k, rho=rho, p=p, model=model, alpha=a, rule=rule, parameter=par, D=d, W=W, B=B,
                             err_within=ew, err_above=ea, ratio=max(ew, ea) / a, sum_dev=r['sum_dev'], ext=r['ext'],
                             converged=r['converged'], nodes=r['nodes']))
    return rows


def offgrid_equal_task(t):
    model, m, ks, rho, p = t
    th = cg.eps(p)
    dt = 1 + (m - 1) * rho
    structs = [(dict(grid='equal_offgrid', structure=f'k{k}_m{m}', m=m, gid=np.nan), [m] * k, k * m, k, dt) for k in ks]
    return pd.DataFrame(_off_eval(model, th, rho, p, structs, cg.Provider()))


def offgrid_narms_task(t):
    model, groups = t
    prov = cg.Provider()
    out = []
    for rho in OFF_RHO_NARMS:
        for p in cg.P_GRID:
            th = cg.eps(p)
            structs = []
            for g in groups:
                sizes = [int(s) for s in g['sizes'].split(';')]
                structs.append((dict(grid='narms_offrho', structure=f'g{g["gid"]}', m=np.nan, gid=int(g['gid'])), sizes,
                                int(g['n']), int(g['k']), 1 + (float(g['m_tilde']) - 1) * rho))
            for s in structs:      # one structure at a time: each group converges on its own
                out += _off_eval(model, th, rho, p, [s], prov)
    return pd.DataFrame(out)


def stage_offgrid(cfg, pool, args):
    from cluster_exact import load_structures, log, save_json, with_prov
    t0 = time.time()
    nmax = cfg.nmax
    pairs = [(k, m) for m in OFF_M for k in OFF_K if 10 <= k * m <= nmax]
    bym = {}
    for k, m in pairs:
        bym.setdefault(m, []).append(k)
    et = [(model, m, tuple(sorted(ks)), rho, p) for model in (2, 1) for m, ks in bym.items() for rho in OFF_RHO for p in cg.P_GRID]
    et.sort(key=lambda t: -t[1] * (10 if t[0] == 2 else 1))
    S = load_structures(cfg)
    recs = S.to_dict('records')
    nch = 192 if cfg.scale == 'full' else 8
    chunks = [recs[i::nch] for i in range(nch)]
    nt = [(model, c) for model in (2, 1) for c in chunks if c]
    parts = list(pool.imap_unordered(offgrid_equal_task, et)) + list(pool.imap_unordered(offgrid_narms_task, nt))
    X = pd.concat(parts, ignore_index=True)
    X = X.sort_values(['grid', 'model', 'structure', 'rho', 'p', 'alpha', 'rule', 'parameter']).reset_index(drop=True)
    cg.write_csv_gz(with_prov(X), cg.OUT / 'cluster_offgrid.csv.gz', float_format='%.17g')
    X[['n', 'p', 'alpha', 'D', 'W', 'B']].drop_duplicates().to_csv(cg.STORE / 'thr_offgrid.csv', index=False, lineterminator='\n', float_format='%.17g')
    summ = []
    for (grid, rule, par), g in X.groupby(['grid', 'rule', 'parameter']):
        for model in (1, 2):
            gm = g[g.model == model]
            w = gm.loc[gm.ratio.idxmax()]
            summ.append(dict(grid=grid, rule=rule, parameter=par, model=model, scenarios=len(gm),
                             violations=int((gm.ratio > TOL).sum()), max_ratio=float(gm.ratio.max()),
                             worst=dict(structure=w.structure, n=int(w.n), k=int(w.k), rho=float(w.rho), p=float(w.p),
                                        alpha=float(w.alpha))))
    RJ = json.load(open(cg.OUT / 'cluster_remedy.json', encoding='utf-8'))          # stage remedy precedes offgrid: required
    cstar = RJ.get('r3_smallest_c')
    holds = {}
    for c in OFF_C:
        g = X[(X.rule == 'R3') & (X.parameter == f'c={c:.2f}')]
        holds[f'{c:.2f}'] = dict(violations=int((g.ratio > TOL).sum()), max_ratio=float(g.ratio.max()))
    both = [c for c in OFF_C if holds[f'{c:.2f}']['violations'] == 0 and (cstar is not None and c >= cstar - 1e-9)]
    off = dict(equal_pairs=len(pairs), k=OFF_K, m=OFF_M, rho_equal=OFF_RHO, rho_narms=OFF_RHO_NARMS, rows=len(X),
               ext_recomputed=int(X.drop_duplicates(['grid', 'structure', 'rho', 'p', 'model']).ext.sum()),
               not_converged=int((~X.converged.astype(bool)).sum()),
               max_abs_sum_dev=float(X.sum_dev.abs().max()), summary=summ, r3_by_c=holds,
               r3_grid_c=cstar, r3_grid_c_holds_offgrid=bool(cstar is not None and holds.get(f'{cstar:.2f}', {}).get('violations', 1) == 0),
               r3_smallest_c_grid_and_offgrid=min(both) if both else None)
    log(f'off-grid stage: {time.time() - t0:.1f} s')
    RJ['offgrid'] = off
    save_json(RJ, cg.OUT / 'cluster_remedy.json')
    log('off-grid check:', {k: off[k] for k in ('rows', 'r3_grid_c', 'r3_grid_c_holds_offgrid', 'r3_smallest_c_grid_and_offgrid', 'ext_recomputed', 'not_converged')})
    log('off-grid violations by rule:', [(s['grid'], s['rule'], s['parameter'], s['model'], s['violations'], round(s['max_ratio'], 4))
                                         for s in summ if s['rule'] != 'R3' or s['parameter'] in ('c=1.10', 'c=1.15', 'c=1.20')])


# ---------------------------------------------------------------- summaries
def _boundary(E):
    """Smallest k on the grid (for each model, m, rho, p, alpha; variant true) from which every larger k keeps both errors <= alpha."""
    T = E[E.variant == 'true'].assign(r=lambda d: np.maximum(d.ratio_within, d.ratio_above))
    rows = []
    for (model, m, rho, p, a), g in T.groupby(['model', 'm', 'rho', 'p', 'alpha']):
        g = g.sort_values('k')
        ok = (g.r <= TOL).to_numpy()
        ks = g.k.to_numpy()
        kb = None
        for i in range(len(ks)):
            if ok[i:].all():
                kb = int(ks[i])
                break
        bad = g[g.r > TOL]
        rows.append(dict(model=model, m=m, rho=rho, p=p, alpha=a, k_grid_min=int(ks.min()), k_grid_max=int(ks.max()),
                         k_boundary=kb, k_violating=';'.join(str(int(k)) for k in bad.k), max_ratio=float(g.r.max()),
                         max_ratio_k=int(g.loc[g.r.idxmax(), 'k'])))
    return pd.DataFrame(rows)


def stage_summary(cfg, pool, args):
    from cluster_exact import log, save_json, with_prov
    E = pd.read_csv(cg.OUT / 'cluster_equal.csv')
    Nr = pd.read_csv(cg.OUT / 'cluster_narms.csv.gz')
    rows = []
    for grid, df in (('equal', E), ('narms', Nr)):
        df = df.assign(r=np.maximum(df.ratio_within, df.ratio_above))
        if grid == 'equal':
            reg = np.where(realistic_equal(df), 'realistic', np.where(df.k == 1, 'k=1', np.where(df.rho >= 0.1, 'rho>=0.1', 'other')))
        else:
            reg = np.where(realistic_narms(df), 'realistic', 'other variant')
        df = df.assign(region=reg)
        for key, g in df.groupby(['model', 'variant', 'rho', 'p', 'alpha', 'region']):
            w = g.loc[g.r.idxmax()]
            where = f'k={int(w.k)} m={int(w.m)} n={int(w.n)}' if grid == 'equal' else f'gid={int(w.gid)} k={int(w.k)} n={int(w.n)} m_tilde={w.m_tilde:.3f}'
            rows.append(dict(grid=grid, **dict(zip(['model', 'variant', 'rho', 'p', 'alpha', 'region'], key)), scenarios=len(g),
                             exceed_alpha=int((g.r > TOL).sum()), exceed_within=int((g.ratio_within > TOL).sum()),
                             exceed_above=int((g.ratio_above > TOL).sum()), max_ratio=float(g.r.max()),
                             max_ratio_within=float(g.ratio_within.max()), max_ratio_above=float(g.ratio_above.max()), where=where))
    Sm = pd.DataFrame(rows)
    with_prov(Sm).to_csv(cg.OUT / 'cluster_summary.csv', index=False, lineterminator='\n', float_format='%.10g')
    Bd = _boundary(E)
    with_prov(Bd).to_csv(cg.OUT / 'cluster_boundary.csv', index=False, lineterminator='\n', float_format='%.10g')
    info = trigger_info(E, Nr)
    # thresholds table: every (n, p, alpha, D) used anywhere
    # outputs of the stages that precede summary (equal, narms, verify, mc, remedy, offgrid): all required
    parts = [pd.read_csv(cg.STORE / f) for f in ('thr_equal.csv', 'thr_narms.csv', 'thr_remedy.csv', 'thr_offgrid.csv')]
    parts.append(pd.read_csv(cg.OUT / 'cluster_mc.csv')[['n', 'p', 'alpha', 'D', 'W', 'B']])
    parts.append(pd.read_csv(cg.OUT / 'cluster_monotonicity.csv')[['n', 'p', 'alpha', 'D', 'W', 'B']])
    T = pd.concat(parts).drop_duplicates().sort_values(['n', 'p', 'alpha', 'D']).reset_index(drop=True)
    cg.write_csv_gz(with_prov(T), cg.OUT / 'cluster_thresholds.csv.gz', float_format='%.17g')
    v4 = json.load(open(cg.STORE / 'check_V4.json', encoding='utf-8'))
    v4.update(final_thresholds=len(T), final_W_not_below_B=int((T.W >= T.B).sum()),
              final_inconsistent_duplicates=int(T.duplicated(['n', 'p', 'alpha', 'D']).sum()))
    v4['passed'] = bool(v4.get('passed', True) and v4['final_W_not_below_B'] == 0 and v4['final_inconsistent_duplicates'] == 0)
    save_json(v4, cg.STORE / 'check_V4.json')
    checks = dict(provenance=json.load(open(cg.STORE / 'provenance.json', encoding='utf-8')))
    for name in ['V0', 'V1', 'V2', 'V3', 'V4', 'V5', 'V6', 'V7', 'V8', 'V9', 'bound', 'selftest']:
        f = cg.STORE / f'check_{name}.json'
        checks[name] = json.load(open(f, encoding='utf-8'))        # written by preflight (V0, selftest), verify or mc (V8): required
    checks['all_gates_passed'] = bool(all(checks[g].get('passed') is True for g in ['V0', 'V1', 'V2', 'V3', 'V4', 'V5', 'V6', 'V7', 'V8', 'V9']))
    save_json(checks, cg.OUT / 'cluster_checks.json')
    rem = json.load(open(cg.OUT / 'cluster_remedy.json', encoding='utf-8'))
    out = dict(scale=cfg.scale, provenance=checks['provenance'], realistic_region=info,
               equal_rows=len(E), narms_rows=len(Nr), D_outside_1_100_rows=int((~E.D_in_1_100).sum() + (~Nr.D_in_1_100).sum()),
               all_gates_passed=checks['all_gates_passed'])
    for model in (1, 2):
        for v in cg.VARIANTS + ['est031']:
            for grid, df in (('equal', E), ('narms', Nr)):
                g = df[(df.model == model) & (df.variant == v)]
                if len(g):
                    r = np.maximum(g.ratio_within, g.ratio_above)
                    out[f'{grid}_model{model}_{v}'] = dict(scenarios=len(g), exceed_alpha=int((r > TOL).sum()), max_ratio=float(r.max()))
    # boundary in plain terms: smallest k from which D (variant true) holds both errors <= alpha for every m on the grid
    # (1: no violation at any k; None: for some m the largest k on the grid still violates)
    out['boundary_note'] = ('smallest number of clusters k such that, for every cluster size m on the grid, every grid k\' >= k '
                            'keeps both errors at or below alpha with D = true; 1 = no violation at any k; null = for some m '
                            'even the largest k on the grid (n <= 10,000) violates')
    for model in (1, 2):
        for rho in cg.RHO_GRID:
            b = Bd[(Bd.model == model) & (Bd.rho == rho)]
            viol = b[b.k_violating.fillna('').astype(str) != '']
            val = None if viol.k_boundary.isna().any() else (int(viol.k_boundary.max()) if len(viol) else 1)
            out.setdefault('boundary_k_all_m', {})[f'model{model}_rho{rho}'] = val
    T = E[(E.variant == 'true') & (E.rho <= 0.05)].assign(r=lambda d: np.maximum(d.ratio_within, d.ratio_above))
    for model in (1, 2):
        rows = {}
        for m, g in T[T.model == model].groupby('m'):
            bad = g[g.r > TOL]
            rows[int(m)] = dict(k_grid_max=int(g.k.max()), largest_violating_k=int(bad.k.max()) if len(bad) else None,
                                violations=len(bad), max_ratio=float(g.r.max()))
        out[f'model{model}_rho_le_0.05_by_m'] = rows
    if rem:
        off = rem.get('offgrid', {})
        out['remedy'] = dict(triggered=rem['trigger']['triggered'], least_costly=rem.get('least_costly'),
                             r3_smallest_c=rem.get('r3_smallest_c'), r3_smallest_c_subsets=rem.get('r3_smallest_c_subsets'),
                             offgrid_r3_by_c=off.get('r3_by_c'), offgrid_grid_c_holds=off.get('r3_grid_c_holds_offgrid'),
                             r3_smallest_c_grid_and_offgrid=off.get('r3_smallest_c_grid_and_offgrid'))
    save_json(out, cg.OUT / 'cluster_summary.json')
    log('summary written; all gates passed:', checks['all_gates_passed'])
