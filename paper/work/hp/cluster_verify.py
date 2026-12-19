"""Verification gates V1-V7, V9 and V10 of the clustered-sampling study (V0 in the preflight, V8 in cluster_mc.py).

V1 pmf sums, V2 closed-form moments, V3 binomial limit, V4 thresholds from Panel-MIC (fresh-process re-evaluation),
V5 independent mpmath convolution and squaring against sequential chain, V6 quadrature convergence of model 2,
V7 monotonicity in theta (worst case at theta = 1 - p), V9 reproduction of the paper's design-effect counts,
V10 the R4b rule of Panel-MIC (wording._B) equals the study's remedy R4 family b with c' = 1.2.
V1-V7 and V9 are called by cluster_exact.py (stage verify); run from the folder that contains work/ and data/.
V10 reads cluster_remedy2.csv.gz, which the last stage (remedy2) writes, so it is not part of stage verify: after all
stages (or on stored outputs, without the pmf store) the stored thresholds and V10 are checked by

    python3 work/hp/cluster_verify.py --stored-only work/hp/out/cluster_check_r4b.json

V1 gates the pmfs the stored errors come from (the extended-precision pmf for the scenarios recomputed by the trigger
of cluster_grid.evaluate_set) and reports the float64 deviations that triggered the recomputation. V2 is measured on
the float64 pmfs (before any extended-precision recomputation), the larger of the two errors. V3(b), V5 and the
self-test test the float64 chain itself (evaluate_set with ext=False); V7 uses the study path (ext=True).
"""
import json
import math
import subprocess
import sys

import mpmath as mp
import numpy as np
import pandas as pd
from scipy.stats import binom

import cluster_grid as cg
import cluster_pmf as cp


def _put(name, rec):
    from cluster_exact import put_check, log
    put_check(name, rec)
    log(name, {k: v for k, v in rec.items() if not isinstance(v, list)})


def _vrows(rows):
    path = cg.STORE / 'verification_rows.csv'
    df = pd.DataFrame(rows)
    df.to_csv(path, mode='a', header=not path.exists(), index=False, lineterminator='\n', float_format='%.17g')


# ---------------------------------------------------------------- exact binomial tails in mpmath
def binom_tails_mp(n, theta, W, B, dps=40):
    with mp.workdps(dps):
        th = mp.mpf(theta)
        q = 1 - th

        def term(x):
            return mp.binomial(n, x) * th ** x * q ** (n - x)
        ew = mp.mpf(0)
        if W >= 0:
            t = q ** n
            ew = t
            for x in range(W):
                t = t * (n - x) / (x + 1) * th / q
                ew += t
        ea = mp.mpf(0)
        if B <= n:
            t = term(B)
            ea = t
            for x in range(B, n):
                t = t * (n - x) / (x + 1) * th / q
                ea += t
                if t < ea * mp.mpf(10) ** (-dps):
                    break
        return float(ew), float(ea)


def _v3b_task(t):
    k, m, p = t
    th = cg.eps(p)
    rho = 1e-9 / m
    n = k * m
    tt = [cg.thresholds(n, p, a, 1.0) for a in cg.ALPHAS]
    r = cg.evaluate_set(1, th, rho, [[m] * k], [tt], cg.Provider(), ext=False)[0]     # the float64 chain itself
    out = []
    for a, (W, B), (ew, ea) in zip(cg.ALPHAS, tt, r['tails']):
        bw, ba = binom_tails_mp(n, th, W, B)
        out.append(dict(gate='V3b', case=f'k{k}_m{m}_p{p}_a{a}_rho{rho:.3g}', W=W, B=B, err_within=ew, err_above=ea,
                        ref_within=bw, ref_above=ba, rel_within=cg.rel(ew, bw) if bw > 0 else abs(ew),
                        rel_above=cg.rel(ea, ba) if ba > 0 else abs(ea)))
    return out


def _v3a_task(t):
    n, p, W, B = t
    th = cg.eps(p)
    sw = float(binom.cdf(W, n, th)) if W >= 0 else 0.0
    sa = float(binom.sf(B - 1, n, th)) if B <= n else 0.0
    mw, ma = binom_tails_mp(n, th, W, B)
    return (n, p, W, B, sw, sa, mw, ma)


# ---------------------------------------------------------------- V5: independent mpmath path
def _mp_total(cl, sizes):
    res = None
    for s in sizes:
        res = cl[s] if res is None else np.convolve(res, cl[s])
    return res


def _v5_task(t):
    label, model, sizes, rho, p, mt = t
    th = cg.eps(p)
    n = sum(sizes)
    dv = cg.variant_d(mt, rho)
    tt = [cg.thresholds(n, p, a, dv[v]) for v in cg.VARIANTS for a in cg.ALPHAS]
    r = cg.evaluate_set(model, th, rho, [sizes], [tt], cg.Provider(), ext=False)[0]   # the float64 chain itself
    uniq = sorted(set(sizes))
    with mp.workdps(50):
        if model == 1:
            cl = {s: np.array(cp.betabin_mp_closed(s, th, rho), dtype=object) for s in uniq}
        else:
            mu, sg = cp.logitnormal_params_mp(th, rho)
            cl = {s: np.array(cp.logitnormal_mp(s, mu, sg), dtype=object) for s in uniq}
        tot = _mp_total(cl, list(sizes))
        out = []
        for (v, a), (W, B), (ew, ea) in zip([(v, a) for v in cg.VARIANTS for a in cg.ALPHAS], tt, r['tails']):
            rw = float(mp.fsum(tot[:W + 1])) if W >= 0 else 0.0
            ra = float(mp.fsum(tot[B:])) if B <= n else 0.0
            out.append(dict(gate='V5a', case=f'{label}_M{model}_rho{rho}_p{p}_{v}_a{a}', W=W, B=B, err_within=ew,
                            err_above=ea, ref_within=rw, ref_above=ra,
                            rel_within=cg.rel(ew, rw) if rw > 1e-300 else abs(ew - rw),
                            rel_above=cg.rel(ea, ra) if ra > 1e-300 else abs(ea - ra)))
        out.append(dict(gate='V5a_sum', case=f'{label}_M{model}_rho{rho}_p{p}', err_within=float(mp.fsum(tot) - 1)))
    return out


def _v5b_task(t):
    label, model, sizes, rho, p, mt = t
    th = cg.eps(p)
    n = sum(sizes)
    dv = cg.variant_d(mt, rho)
    tt = [cg.thresholds(n, p, a, dv[v]) for v in cg.VARIANTS for a in cg.ALPHAS]
    prov = cg.Provider()
    r = cg.evaluate_set(model, th, rho, [sizes], [tt], prov, ext=False)[0]
    level = int(round(math.log2(r['nodes'] / cp.N_START))) if model == 2 else 0
    cl = {s: (prov.model1(s, th, rho) if model == 1 else prov.model2(s, th, rho, level)) for s in set(sizes)}
    sq = cp.total_pmf(cl, sizes)[0]
    order = list(sizes)
    seq = cp.sequential_pmf(cl, order)[0]
    out = []
    for (v, a), (W, B) in zip([(v, a) for v in cg.VARIANTS for a in cg.ALPHAS], tt):
        ew, ea = cp.tails(sq, W, B)
        sw, sa = cp.tails(seq, W, B)
        out.append(dict(gate='V5b', case=f'{label}_M{model}_rho{rho}_p{p}_{v}_a{a}', W=W, B=B, err_within=ew, err_above=ea,
                        ref_within=sw, ref_above=sa, rel_within=cg.rel(ew, sw) if sw > 1e-300 else abs(ew - sw),
                        rel_above=cg.rel(ea, sa) if sa > 1e-300 else abs(ea - sa)))
    return out


# ---------------------------------------------------------------- V7: monotonicity in theta
FACTORS = [0.25, 0.5, 0.8, 0.9, 1.0, 1.1, 1.25, 2.0]


def _v7_task(t):
    label, model, sizes, rho, p, mt = t
    e = cg.eps(p)
    n = sum(sizes)
    dv = cg.variant_d(mt, rho)
    vl = [(v, a) for v in cg.VARIANTS for a in cg.ALPHAS]
    tt = [cg.thresholds(n, p, a, dv[v]) for v, a in vl]
    prov = cg.Provider()
    rows = []
    for f in FACTORS:
        th = e * f
        r = cg.evaluate_set(model, th, rho, [sizes], [tt], prov)[0]       # study path: extended precision when triggered
        for (v, a), (W, B), (ew, ea) in zip(vl, tt, r['tails']):
            rows.append(dict(structure=label, model=model, n=n, k=len(sizes), m_tilde=mt, rho=rho, p=p, variant=v, alpha=a, D=dv[v],
                             theta_factor=f, theta=th, W=W, B=B, err_within=ew, err_above=ea, converged=r['converged'],
                             nodes=r['nodes']))
    return rows


def check_structures(cfg):
    """The check list: the 12 equal-cluster tuples and the 12 NARMS groups of the Monte Carlo spot checks."""
    import cluster_mc as cmc
    eq = [(f'k{k}_m{m}', [m] * k, float(m)) for (k, m, rho, p) in cmc.EQUAL_LIST]
    nar = [(f'g{g["gid"]}', [int(s) for s in g['sizes'].split(';')], float(g['m_tilde'])) for g in cmc.narms_choice()]
    return eq, nar


# ---------------------------------------------------------------- fresh-process threshold re-evaluation
def recheck_thresholds_child(path):
    from panel_mic.wording import _W   # the study's rule: the same D on both sides (cluster_grid.thresholds)
    _B_at = cg.b_at()
    df = pd.read_csv(path)
    df['W2'] = [int(_W(int(n), float(p), float(a), float(d))) for n, p, a, d in zip(df.n, df.p, df.alpha, df.D)]
    df['B2'] = [int(_B_at(int(n), float(p), float(a), float(d))) for n, p, a, d in zip(df.n, df.p, df.alpha, df.D)]
    df.to_csv(path.replace('.csv', '_rechecked.csv'), index=False, lineterminator='\n', float_format='%.17g')


# ---------------------------------------------------------------- stage
def stage_verify(cfg, pool, args):
    from cluster_exact import with_prov
    vpath = cg.STORE / 'verification_rows.csv'
    if vpath.exists():
        vpath.unlink()
    # outputs of the stages equal and narms, which precede this stage: required
    parts = [pd.read_csv(cg.STORE / f) for f in ('pmfchecks_equal.csv', 'pmfchecks_narms.csv')]
    C = pd.concat(parts, ignore_index=True)
    # fixed row order: the grid stages append their checks in the order in which the parallel tasks finish
    C['_g'] = [int(s[1:]) if g == 'narms' else -1 for g, s in zip(C.grid, C.structure)]
    C = C.sort_values(['grid', 'model', '_g', 'k', 'm', 'rho', 'p'], kind='mergesort').drop(columns='_g').reset_index(drop=True)
    cg.write_csv_gz(with_prov(C), cg.OUT / 'cluster_pmfchecks.csv.gz', float_format='%.17g')

    # V1: sum_dev is the float64 pmf (the trigger quantity), ext_sum_dev the extended-precision pmf of the recomputed
    # scenarios; the gate is on the pmf each scenario's stored errors come from (stored = pmf_sum_dev of the grid CSVs)
    dev = C.sum_dev.abs()
    bad = C[dev > 1e-12]
    ext = C[C.ext.astype(bool)]
    stored = pd.Series(np.where(C.ext.astype(bool), C.ext_sum_dev, C.sum_dev)).abs()
    ext_ok = bool((bad.ext & (bad.ext_sum_dev.abs() <= 1e-12)).all()) if len(bad) else True
    ext_ok &= bool((ext.ext_sum_dev.abs() <= 1e-12).all())
    ext_ok &= bool(stored.max() <= 1e-12)
    _put('V1', dict(passed=bool(ext_ok), tolerance=1e-12, cases=len(C),
                    max_abs_sum_dev_stored=float(stored.max()), n_above_tol_stored=int((stored > 1e-12).sum()),
                    stored_note='deviation from 1 of the pmf from which the stored errors of each scenario come (pmf_sum_dev)',
                    max_abs_sum_dev=float(dev.max()),
                    max_abs_sum_dev_model1=float(dev[C.model == 1].max()), max_abs_sum_dev_model2=float(dev[C.model == 2].max()),
                    n_above_tol_float64=len(bad), n_recomputed_extended=len(ext),
                    extended_trigger='abs(sum - 1) > 1e-13 in float64',
                    max_abs_sum_dev_extended=float(ext.ext_sum_dev.abs().max()) if len(ext) else None,
                    recomputed=[f'{r.grid} M{r.model} {r.structure} rho={r.rho} p={r.p} dev={r.sum_dev:.3e} ext_dev={r.ext_sum_dev:.3e}'
                                for r in ext.itertuples()]))
    # V2
    m1, m2 = C[C.model == 1], C[C.model == 2]
    v2 = dict(tolerance_model1=1e-10, tolerance_model2=1e-9, cases=len(C),
              max_mean_rel_model1=float(m1.mean_rel.max()), max_var_rel_model1=float(m1.var_rel.max()),
              max_mean_rel_model2=float(m2.mean_rel.max()) if len(m2) else None,
              max_var_rel_model2=float(m2.var_rel.max()) if len(m2) else None)
    v2['passed'] = bool(m1.mean_rel.max() <= 1e-10 and m1.var_rel.max() <= 1e-10 and m2.mean_rel.max() <= 1e-9 and m2.var_rel.max() <= 1e-9)
    v2['failures'] = [f'{r.grid} M{r.model} {r.structure} rho={r.rho} p={r.p} mean={r.mean_rel:.2e} var={r.var_rel:.2e}'
                      for r in C.itertuples() if (r.mean_rel > (1e-10 if r.model == 1 else 1e-9)) or (r.var_rel > (1e-10 if r.model == 1 else 1e-9))][:50]
    _put('V2', v2)
    # a priori bound (model 1: rounding of the cluster pmf and of every convolution step)
    _put('bound', dict(max_relative_bound_model1=float(m1.bound.max()), max_relative_bound_model2_rounding=float(m2.bound.max()) if len(m2) else None,
                       worst_model1=str(m1.loc[m1.bound.idxmax(), ['grid', 'structure', 'n']].to_dict()), unit_roundoff=cp.U))
    # V6
    if len(m2):
        nc = m2[~m2.converged.astype(bool)]
        _put('V6', dict(passed=bool(len(nc) == 0), cases=len(m2), max_nodes=int(m2.nodes.max()), min_nodes=int(m2.nodes.min()),
                        nodes_counts={int(k): int(v) for k, v in m2.nodes.value_counts().sort_index().items()},
                        max_last_change=float(m2.change.max()), tolerance=cp.CONV_TOL,
                        not_converged=[f'{r.grid} {r.structure} rho={r.rho} p={r.p}' for r in nc.itertuples()]))

    E = pd.read_csv(cg.OUT / 'cluster_equal.csv')
    # V3a, V3c
    E1 = E[E.m == 1]
    keys = sorted({(int(r.n), float(r.p), int(r.W), int(r.B)) for r in E1.itertuples()})
    ref = {(a, b, c, d): v for (a, b, c, d, *v) in pool.map(_v3a_task, keys)}
    worst_s, worst_m, rows = 0.0, 0.0, []
    for r in E1.itertuples():
        sw, sa, mw, ma = ref[(int(r.n), float(r.p), int(r.W), int(r.B))]
        rs = max(cg.rel(r.err_within, sw) if sw > 0 else abs(r.err_within), cg.rel(r.err_above, sa) if sa > 0 else abs(r.err_above))
        rm = max(cg.rel(r.err_within, mw) if mw > 0 else abs(r.err_within), cg.rel(r.err_above, ma) if ma > 0 else abs(r.err_above))
        worst_s, worst_m = max(worst_s, rs), max(worst_m, rm)
        rows.append(dict(gate='V3a', case=f'M{r.model}_n{r.n}_rho{r.rho}_p{r.p}_{r.variant}_a{r.alpha}', W=r.W, B=r.B,
                         err_within=r.err_within, err_above=r.err_above, ref_within=sw, ref_above=sa,
                         ref_within_mp=mw, ref_above_mp=ma, rel_scipy=rs, rel_mpmath=rm))
    _vrows(rows)
    sp_vs_mp = max(max(cg.rel(sw, mw) if mw > 0 else abs(sw), cg.rel(sa, ma) if ma > 0 else abs(sa)) for (sw, sa, mw, ma) in ref.values())
    one = E1[E1.variant == 'one']
    v3c_bad = one[(one.err_within > one.alpha) | (one.err_above > one.alpha)]
    rows_b = [x for out in pool.map(_v3b_task, _v3b_cases(cfg)) for x in out]
    _vrows(rows_b)
    v3b = max(max(r['rel_within'], r['rel_above']) for r in rows_b)
    _put('V3', dict(passed=bool(worst_s <= 1e-12 and v3b <= 1e-6 and len(v3c_bad) == 0),
                    a_rows=len(E1), a_max_rel_vs_scipy=worst_s, a_max_rel_vs_mpmath=worst_m, a_scipy_vs_mpmath=sp_vs_mp,
                    a_tolerance=1e-12, b_structures=len(rows_b) // len(cg.ALPHAS), b_max_rel=v3b, b_tolerance=1e-6,
                    c_rows=len(one), c_violations=len(v3c_bad), c_max_ratio=float(max(one.ratio_within.max(), one.ratio_above.max()))))
    # V4
    # only the thresholds of the stages that precede verify (equal, narms), read unconditionally; the thresholds of the
    # later stages (remedy, offgrid, mc, monotonicity) are added and checked by stage summary (final_* fields of V4)
    T = pd.concat([pd.read_csv(cg.STORE / f) for f in ('thr_equal.csv', 'thr_narms.csv')])
    T = T.drop_duplicates().sort_values(['n', 'p', 'alpha', 'D']).reset_index(drop=True)
    dup = T.duplicated(['n', 'p', 'alpha', 'D']).sum()
    cg.write_csv_gz(with_prov(T), cg.OUT / 'cluster_thresholds.csv.gz', float_format='%.17g')
    samp = T.sample(n=min(2000, len(T)), random_state=20261207)
    sp = cg.STORE / 'thr_sample.csv'
    samp.to_csv(sp, index=False, lineterminator='\n', float_format='%.17g')
    subprocess.run([sys.executable, 'work/hp/cluster_exact.py', '--recheck-thresholds', str(sp)], check=True)
    R = pd.read_csv(str(sp).replace('.csv', '_rechecked.csv'))
    mism = int(((R.W != R.W2) | (R.B != R.B2)).sum())
    wb = int((T.W >= T.B).sum())
    _put('V4', dict(passed=bool(wb == 0 and mism == 0 and dup == 0), thresholds=len(T), W_not_below_B=wb,
                    inconsistent_duplicates=int(dup), rechecked=len(R), recheck_mismatches=mism,
                    D_outside_1_100=int(((T.D < 1) | (T.D > 100)).sum()), D_max=float(T.D.max())))
    # V5
    a_cases, b_cases = _v5_cases(cfg)
    rows_a = [x for out in pool.imap_unordered(_v5_task, a_cases) for x in out]
    rows_b5 = [x for out in pool.imap_unordered(_v5b_task, b_cases) for x in out]
    _vrows(rows_a + rows_b5)
    ra = [r for r in rows_a if r['gate'] == 'V5a']
    sums = [abs(r['err_within']) for r in rows_a if r['gate'] == 'V5a_sum']
    ma_ = max(max(r['rel_within'], r['rel_above']) for r in ra)
    mb_ = max(max(r['rel_within'], r['rel_above']) for r in rows_b5)
    _put('V5', dict(passed=bool(ma_ <= 1e-9 and mb_ <= 1e-9), tolerance=1e-9, a_scenarios=len(a_cases), a_comparisons=len(ra),
                    a_max_rel=ma_, a_models={1: sum(c[1] == 1 for c in a_cases), 2: sum(c[1] == 2 for c in a_cases)},
                    a_max_abs_mp_sum_dev=max(sums), b_scenarios=len(b_cases), b_comparisons=len(rows_b5), b_max_rel=mb_,
                    a_cases=[c[0] + f' M{c[1]} rho={c[3]} p={c[4]} n={sum(c[2])} k={len(c[2])}' for c in a_cases],
                    b_cases=[c[0] + f' M{c[1]} rho={c[3]} p={c[4]} n={sum(c[2])} k={len(c[2])}' for c in b_cases]))
    # V7
    eq, nar = check_structures(cfg)
    tasks = [(lab, model, sz, rho, p, mt) for (lab, sz, mt) in eq if sum(sz) <= cfg.nmax or cfg.scale == 'full'
             for model in (1, 2) for rho in cg.RHO_GRID for p in cg.P_GRID]
    tasks += [(lab, model, sz, rho, p, mt) for (lab, sz, mt) in nar for model in (1, 2) for rho in cg.RHO_NARMS for p in cg.P_GRID]
    tasks.sort(key=lambda t: -sum(t[2]) * (3 if t[1] == 2 else 1))
    V = pd.DataFrame([x for out in pool.imap_unordered(_v7_task, tasks) for x in out])
    V = V.sort_values(['structure', 'model', 'rho', 'p', 'variant', 'alpha', 'theta_factor'])
    with_prov(V).to_csv(cg.OUT / 'cluster_monotonicity.csv', index=False, lineterminator='\n', float_format='%.17g')
    viol = []
    for key, g in V.groupby(['structure', 'model', 'rho', 'p', 'variant', 'alpha']):
        g = g.set_index('theta_factor')
        w1, a1 = g.loc[1.0, 'err_within'], g.loc[1.0, 'err_above']
        for f, r in g.iterrows():
            if f > 1 and r.err_within > w1 * (1 + 1e-12) + 1e-300:
                viol.append(dict(zip(['structure', 'model', 'rho', 'p', 'variant', 'alpha'], key), type='within', theta_factor=f,
                                 err=r.err_within, err_at_eps=w1))
            if f < 1 and r.err_above > a1 * (1 + 1e-12) + 1e-300:
                viol.append(dict(zip(['structure', 'model', 'rho', 'p', 'variant', 'alpha'], key), type='above', theta_factor=f,
                                 err=r.err_above, err_at_eps=a1))
    vm1 = [v for v in viol if v['model'] == 1]
    _put('V7', dict(passed=bool(len(viol) == 0), structures=len(eq) + len(nar), scenarios=len(tasks),
                    comparisons=int(len(V) // len(FACTORS)), violations_model1=len(vm1), violations_model2=len(viol) - len(vm1),
                    not_converged=int((~V.converged.astype(bool)).sum()), violations=viol[:200]))
    # V9 (V10 needs the output of stage remedy2: cluster_verify.py --stored-only, after all stages)
    _put('V9', v9())


def _v3b_cases(cfg):
    pairs = [(k, m) for (k, m) in cg.equal_pairs(cfg.nmax) if m >= 2]
    pairs.sort(key=lambda t: (t[0] * t[1], t[1]))
    idx = np.unique(np.round(np.linspace(0, len(pairs) - 1, 30)).astype(int))
    return [(pairs[i][0], pairs[i][1], cg.P_GRID[j % 3]) for j, i in enumerate(idx)]


def _v5_cases(cfg):
    rng = np.random.default_rng(20261207)
    S = pd.read_csv(cg.OUT / 'cluster_narms_structure.csv', dtype={'sizes': str}).sort_values(cg.KEYS).reset_index(drop=True)
    S['gid'] = np.arange(len(S))
    a = []
    pairs1 = [(k, m) for (k, m) in cg.equal_pairs(cfg.v5_nmax) if k >= 2]
    pairs2 = [(k, m) for (k, m) in pairs1 if m <= 50]
    for model, pairs, nmax_size in ((1, pairs1, 10 ** 9), (2, pairs2, 50)):
        sel = rng.choice(len(pairs), 14, replace=False)
        for j, i in enumerate(sorted(sel)):
            k, m = pairs[i]
            a.append((f'k{k}_m{m}', model, [m] * k, cg.RHO_GRID[(j * 4 + model) % 9], cg.P_GRID[j % 3], float(m)))
        ok = S[(S.n <= cfg.v5_nmax) & (S.k >= 2) & S.sizes.map(lambda s: max(int(x) for x in s.split(';')) <= nmax_size)]
        for j, i in enumerate(sorted(rng.choice(len(ok), 6, replace=False))):
            g = ok.iloc[i]
            a.append((f'g{g.gid}', model, [int(x) for x in g.sizes.split(';')], cg.RHO_NARMS[j % 2], cg.P_GRID[j % 3], float(g.m_tilde)))
    b = []
    for model in (1, 2):
        for j, (k, m) in enumerate([(10000, 1), (5000, 2), (1000, 10), (100, 100), (10, 1000), (2, 5000)]):
            if k * m <= cfg.nmax or cfg.scale == 'full':
                b.append((f'k{k}_m{m}', model, [m] * k, cg.RHO_GRID[(2 * j + model) % 9], cg.P_GRID[j % 3], float(m)))
        big = S.sort_values('n', ascending=False).head(4)
        for j, g in enumerate(big.itertuples()):
            sizes = [int(x) for x in g.sizes.split(';')]
            b.append((f'g{g.gid}', model, sizes[::-1] if j % 2 else sizes, cg.RHO_NARMS[j % 2], cg.P_GRID[j % 3], float(g.m_tilde)))
    return a, b


def v9():
    """The paper's design-effect counts (design_effect.json) from Panel-MIC thresholds. Before the R4b correction the
    paper divided by D on both sides (no 'above_slope' in design_effect.json): B = _B_at(D) as in the study. With the
    correction ('above_slope' recorded) the paper uses the rule of Panel-MIC 3.0.0: B = _B(D) = _B_at(1 + 1.2 (D - 1)),
    computed here as _B_at at D' = 1.0 + slope (D - 1.0), the same expression as wording.above_design_effect, so that it
    also runs with the study's wheel (cluster_grid.b_at: there the same function is called _B)."""
    D = pd.read_csv(cg.OUT / 'design_effect_groups.csv')
    ref = json.load(open(cg.OUT / 'design_effect.json', encoding='utf-8'))
    slope = ref.get('above_slope')
    if slope is not None:
        from panel_mic import wording
        if hasattr(wording, 'ABOVE_SLOPE'):
            assert slope == wording.ABOVE_SLOPE, (slope, wording.ABOVE_SLOPE)
    B_at = cg.b_at()

    def dec(n, A, M, d):
        W, B = cg.thresholds(n, 0.9, 0.025, d)
        if slope is not None:
            B = int(B_at(int(n), 0.9, 0.025, 1.0 + slope * (float(d) - 1.0)))
        return 'within' if A + M <= W else ('above' if A >= B else 'unresolved')
    base = [dec(n, a, m, 1.0) for n, a, m in zip(D.n, D.A, D.M)]
    out, ok = {}, True
    for lab, rho in (('estimate', ref['rho']), ('upper95', ref['rho_upper95'])):
        new = [dec(n, a, m, 1 + (mt - 1) * rho) for n, a, m, mt in zip(D.n, D.A, D.M, D.m_tilde)]
        res = dict(rho=rho, changed=sum(b != x for b, x in zip(base, new)),
                   reversals=sum({b, x} == {'within', 'above'} for b, x in zip(base, new)),
                   within_lost=sum(b == 'within' and x != 'within' for b, x in zip(base, new)),
                   above_lost=sum(b == 'above' and x != 'above' for b, x in zip(base, new)),
                   paper=dict(changed=ref[lab]['changed'], reversals=ref[lab]['reversals'],
                              within_lost=ref[lab]['within_lost'], above_lost=ref[lab]['above_lost']))
        res['match'] = all(res[k] == res['paper'][k] for k in ('changed', 'reversals', 'within_lost', 'above_lost'))
        ok &= res['match']
        prim = (D.MIC90_primary == pd.Series(base)).all()
        res['primary_decisions_identical'] = bool(prim)
        ok &= bool(prim)
        out[lab] = res
    out['passed'] = bool(ok)
    if slope is not None:
        out['above_slope'] = slope
    return out


def v10(path=None, rows=5000, seed=20261207):
    """V10: the 'above' threshold of Panel-MIC with the R4b correction, wording._B(n, p, alpha, D), equals the stored B of
    the study's remedy R4 family b with c' = 1.2 (B from 1 + 1.2 (D - 1)) for `rows` random rows of
    cluster_remedy2.csv.gz, D being the study's design effect; and the stored D_for_B equals Panel-MIC's D_above(D)."""
    import panel_mic
    from panel_mic.wording import ABOVE_SLOPE, _B, above_design_effect
    path = path or cg.OUT / 'cluster_remedy2.csv.gz'
    # round_trip: the default float parser of pandas can return a stored value one unit in the last place off,
    # depending on the pandas build, which made the exact comparison below fail on some machines
    X = pd.read_csv(path, usecols=['family', 'parameter', 'n', 'p', 'alpha', 'D', 'D_for_B', 'B'],
                    float_precision='round_trip')
    X = X[(X.family == 'b') & (X.parameter == ABOVE_SLOPE)]
    S = X.sample(n=min(rows, len(X)), random_state=seed)
    B2 = np.array([int(_B(int(n), float(p), float(a), float(d))) for n, p, a, d in zip(S.n, S.p, S.alpha, S.D)])
    bm = int((S.B.to_numpy() != B2).sum())
    dm = int(sum(above_design_effect(float(d)) != float(db) for d, db in zip(S.D, S.D_for_B)))
    return dict(passed=bool(len(S) == rows and bm == 0 and dm == 0), panel_mic=panel_mic.__version__, above_slope=ABOVE_SLOPE,
                rows_family_b_slope=len(X), sampled=len(S), seed=seed, B_mismatches=bm, D_above_mismatches=dm,
                distinct_thresholds=int(S[['n', 'p', 'alpha', 'D']].drop_duplicates().shape[0]),
                D_max=float(S.D.max()), n_max=int(S.n.max()))


def stored_only(report):
    """Checks that need no pmf store: 2,000 stored thresholds of cluster_thresholds.csv.gz (W from _W, B from _B_at at
    the stored D), 2,000 stored rows of cluster_remedy2.csv.gz (W from _W at D, B from _B_at at D_for_B), and V10."""
    import hashlib
    import panel_mic
    from panel_mic.wording import _W
    _B_at = cg.b_at()
    out = dict(panel_mic=panel_mic.__version__)
    for name, cols, dcol in (('cluster_thresholds.csv.gz', ['n', 'p', 'alpha', 'D', 'W', 'B'], 'D'),
                             ('cluster_remedy2.csv.gz', ['n', 'p', 'alpha', 'D', 'D_for_B', 'W', 'B'], 'D_for_B')):
        T = pd.read_csv(cg.OUT / name, usecols=cols, float_precision='round_trip')
        S = T.sample(n=min(2000, len(T)), random_state=20261207)
        W2 = [int(_W(int(n), float(p), float(a), float(d))) for n, p, a, d in zip(S.n, S.p, S.alpha, S.D)]
        B2 = [int(_B_at(int(n), float(p), float(a), float(d))) for n, p, a, d in zip(S.n, S.p, S.alpha, S[dcol])]
        out[name] = dict(sha256=hashlib.sha256(open(cg.OUT / name, 'rb').read()).hexdigest(), rows=len(T), sampled=len(S),
                         W_mismatches=int((S.W.to_numpy() != np.array(W2)).sum()),
                         B_mismatches=int((S.B.to_numpy() != np.array(B2)).sum()))
    out['V10'] = v10()
    out['passed'] = bool(all(out[k]['W_mismatches'] == 0 and out[k]['B_mismatches'] == 0
                             for k in ('cluster_thresholds.csv.gz', 'cluster_remedy2.csv.gz')) and out['V10']['passed'])
    json.dump(out, open(report, 'w', newline=chr(10), encoding='utf-8'), indent=1)      # LF on every platform
    print(json.dumps(out, indent=1))
    return out


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--stored-only':
        sys.exit(0 if stored_only(sys.argv[2])['passed'] else 1)
    raise SystemExit('usage: python work/hp/cluster_verify.py --stored-only <report.json>')
