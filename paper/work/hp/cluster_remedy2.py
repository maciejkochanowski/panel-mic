"""Remedy R4 of the clustered-sampling study: W from D (unchanged), B from g(D).

Every exact error above alpha found with D = true design effect is a false "above the panel"; R4 therefore leaves the
"within" threshold W(n, p, alpha, D) as it is and takes only the "above" threshold from an inflated design effect:
  family a: g(D) = c D,            c  = 1.00, 1.01, ..., 1.30   (not continuous at D = 1: g(1) = c)
  family b: g(D) = 1 + c (D - 1),  c' = 1.0, 1.1, ..., 8.0     (continuous at D = 1: g(1) = 1, the exact rule)
W and B come from Panel-MIC (panel_mic.wording._W and _B_at, the threshold with n and the counts divided by the given
design effect; family b with c' = 1.2 is the rule R4b that Panel-MIC 3.0.0 implements as _B(n, p, alpha, D), checked by
V10 in cluster_verify.py). The exact errors are evaluated with the stored pmfs of the
grid (equal clusters and the NARMS structures, bases `true` and, for NARMS at rho = 0.033, `est031`), and with pmfs
recomputed for the out-of-grid set of the offgrid stage. The stage also gives the paper-level effects with the exact
rho of work/hp/out/design_effect.json: MIC90 decisions of the 5,347 NARMS groups, the critical design effects of
work/hp/out/critical_deff_groups.csv (medians per programme) and the CRyPTIC decisions with the NARMS median and 90th
percentile design effects.

Outputs: work/hp/out/cluster_remedy2.json and cluster_remedy2.csv.gz (rows for the identity and for the selected
parameters only; every parameter is assessed in the JSON).
Called by cluster_exact.py (stage remedy2); run from the folder that contains work/ and data/.
"""
import json
import math
import subprocess
import sys
import time

import numpy as np
import pandas as pd

import cluster_grid as cg
import cluster_remedy as crm

A_GRID = [round(1 + 0.01 * i, 2) for i in range(31)]          # 1.00 ... 1.30
B_GRID = [round(1 + 0.1 * i, 1) for i in range(71)]           # 1.0 ... 8.0
TOL = crm.TOL
SETS = ['realistic_equal', 'realistic_narms', 'outside_equal', 'offgrid_equal', 'offgrid_narms']


def g(fam, c, d):
    return c * d if fam == 'a' else 1 + c * (d - 1)


def rules():
    return [('a', c) for c in A_GRID] + [('b', c) for c in B_GRID]


def b_threshold(n, p, alpha, d):
    """'Above' threshold of Panel-MIC with n and the counts divided by d (d = g(D) here): _B_at (cluster_grid.b_at)."""
    return int(cg.b_at()(int(n), float(p), float(alpha), float(d)))


def _better(ratio, where, best, best_where):
    """True when (ratio, where) replaces the current maximum: a larger ratio, or an exactly equal ratio at a scenario that
    comes first in cluster_grid.tie_key order (smallest k and m, or smallest group id, then rho, p, alpha, base variant),
    so that the scenario named for a maximum does not depend on the order in which the parallel tasks finish."""
    return ratio > best or (ratio == best and cg.tie_key(*where) < cg.tie_key(*best_where))


class Agg:
    """Per (set, model, alpha, family, parameter): scenarios, violations, max ratio and where it occurs."""

    def __init__(self):
        self.d = {}

    def add(self, key, ratio, where):
        r = self.d.get(key)
        if r is None:
            self.d[key] = [1, int(ratio > TOL), ratio, where]
        else:
            r[0] += 1
            r[1] += int(ratio > TOL)
            if _better(ratio, where, r[2], r[3]):
                r[2], r[3] = ratio, where

    def merge(self, other):
        for k, (n, v, mx, w) in other.d.items():
            r = self.d.get(k)
            if r is None:
                self.d[k] = [n, v, mx, w]
            else:
                r[0] += n
                r[1] += v
                if _better(mx, w, r[2], r[3]):
                    r[2], r[3] = mx, w


def _evaluate(pmf_or_tails, n, p, a, D, W, ew, setname, model, where, agg, keep, rows, base_row):
    """pmf_or_tails: the total pmf (grid) or a dict B -> P(X >= B) (off-grid, from evaluate_set)."""
    cache = {}
    for fam, c in rules():
        d = g(fam, c, D)
        B = b_threshold(n, p, a, d)
        if B not in cache:
            if isinstance(pmf_or_tails, dict):
                cache[B] = pmf_or_tails[B]
            else:
                cache[B] = math.fsum(pmf_or_tails[B:]) if B <= n else 0.0
        ea = cache[B]
        ratio = max(ew, ea) / a
        agg.add((setname, model, a, fam, c), ratio, where)
        if (fam, c) in keep:
            rows.append(dict(base_row, family=fam, parameter=c, D=D, D_for_B=d, W=W, B=B, err_within=ew, err_above=ea,
                             ratio_within=ew / a, ratio_above=ea / a))


def _stored(model, th, rho, sizes, pmf, n, p, D, nodes, prov):
    """Per alpha: (W, false-within error, the pmf or a dict B -> P(X >= B)) from a stored float64 pmf, with the
    extended-precision trigger of the grid stage (cluster_grid.triggered, stored_tails): a scenario recomputed there in
    extended precision is recomputed here in the same way for every B of every rule, so that its errors come from the
    same pmf as its grid rows."""
    out = {}
    if not cg.triggered(pmf):
        for a in cg.ALPHAS:
            W = cg.thresholds(n, p, a, D)[0]
            out[a] = (W, math.fsum(pmf[:W + 1]) if W >= 0 else 0.0, pmf)
        return out
    tt, meta = [], []
    for a in cg.ALPHAS:
        W = cg.thresholds(n, p, a, D)[0]
        for B in sorted({b_threshold(n, p, a, g(fam, c, D)) for fam, c in rules()}):
            tt.append((W, B))
            meta.append((a, W, B))
    tl, _ = cg.stored_tails(model, th, rho, sizes, pmf, tt, nodes, prov)
    for (a, W, B), (ew, ea) in zip(meta, tl):
        out.setdefault(a, (W, ew, {}))[2][B] = ea
    return out


def equal_task(t):
    model, m, ks, rho, p, keep = t
    z = np.load(cg.STORE / 'equal' / f'M{model}_m{m}_r{rho}_p{p}.npz')
    nodes = int(z['nodes'])
    th, prov = cg.eps(p), cg.Provider()
    agg, rows = Agg(), []
    for k in ks:
        n = k * m
        pmf = z[f'k{k}']
        D = 1 + (m - 1) * rho
        setname = 'realistic_equal' if (k >= 2 and rho <= 0.05) else 'outside_equal'
        st = _stored(model, th, rho, [m] * k, pmf, n, p, D, nodes, prov)
        for a in cg.ALPHAS:
            W, ew, src = st[a]
            base = dict(grid='equal', set=setname, structure=f'k{k}_m{m}', gid=np.nan, k=k, m=m, n=n, m_tilde=float(m), rho=rho,
                        p=p, model=model, alpha=a, base_variant='true')
            _evaluate(src, n, p, a, D, W, ew, setname, model, (f'k{k}_m{m}', rho, p, a, 'true'), agg, keep, rows, base)
    return agg, pd.DataFrame(rows)


def narms_task(t):
    model, chunk, ginfo, keep = t
    idx = pd.read_csv(cg.STORE / 'narms' / f'M{model}_c{chunk}.csv')
    arr = np.load(cg.STORE / 'narms' / f'M{model}_c{chunk}.npy')
    prov = cg.Provider()
    agg, rows = Agg(), []
    for r in idx.itertuples():
        gi = ginfo[int(r.gid)]
        pmf = arr[r.offset:r.offset + r.length]
        n, k, mt = gi['n'], gi['k'], gi['m_tilde']
        bases = [('true', 1 + (mt - 1) * r.rho)] + ([('est031', 1 + (mt - 1) * 0.031)] if r.rho == 0.033 else [])
        for bv, D in bases:
            st = _stored(model, cg.eps(r.p), r.rho, gi['sizes'], pmf, n, r.p, D, int(r.nodes), prov)
            for a in cg.ALPHAS:
                W, ew, src = st[a]
                base = dict(grid='narms', set='realistic_narms', structure=f'g{int(r.gid)}', gid=int(r.gid), k=k, m=np.nan, n=n,
                            m_tilde=mt, rho=r.rho, p=r.p, model=model, alpha=a, base_variant=bv)
                _evaluate(src, n, r.p, a, D, W, ew, 'realistic_narms', model, (f'g{int(r.gid)}', r.rho, r.p, a, bv), agg, keep, rows, base)
    return agg, pd.DataFrame(rows)


def _offgrid_structs(model, th, rho, p, structs, prov, setname, keep):
    """structs: list of (base dict, sizes, n, k, D). Thresholds of every rule are part of the convergence criterion."""
    agg, rows = Agg(), []
    tts, metas = [], []
    for base, sizes, n, k, D in structs:
        tt, meta = [], []
        for a in cg.ALPHAS:
            W = cg.thresholds(n, p, a, D)[0]
            Bs = sorted({b_threshold(n, p, a, g(fam, c, D)) for fam, c in rules()})
            for B in Bs:
                tt.append((W, B))
                meta.append((a, W, B))
        tts.append(tt)
        metas.append(meta)
    res = cg.evaluate_set(model, th, rho, [s[1] for s in structs], tts, prov)     # extended precision when triggered
    for (base, sizes, n, k, D), tt, meta, r in zip(structs, tts, metas, res):
        tails = r['tails']
        for a in cg.ALPHAS:
            above = {B: ea for (aa, W, B), (ew, ea) in zip(meta, tails) if aa == a}
            W = next(W for (aa, W, B) in meta if aa == a)
            ew = next(ew for (aa, W_, B), (ew, ea) in zip(meta, tails) if aa == a)
            b = dict(base, set=setname, n=n, k=k, rho=rho, p=p, model=model, alpha=a, base_variant='true')
            _evaluate(above, n, p, a, D, W, ew, setname, model, (b['structure'], rho, p, a, 'true'), agg, keep, rows, b)
    return agg, pd.DataFrame(rows)


def offgrid_equal_task(t):
    model, m, ks, rho, p, keep = t
    th = cg.eps(p)
    D = 1 + (m - 1) * rho
    structs = [(dict(grid='equal_offgrid', structure=f'k{k}_m{m}', gid=np.nan, m=m, m_tilde=float(m)), [m] * k, k * m, k, D) for k in ks]
    return _offgrid_structs(model, th, rho, p, structs, cg.Provider(), 'offgrid_equal', keep)


def offgrid_narms_task(t):
    model, groups, keep = t
    prov = cg.Provider()
    agg, rows = Agg(), []
    for rho in crm.OFF_RHO_NARMS:
        for p in cg.P_GRID:
            th = cg.eps(p)
            for gr in groups:
                sizes = [int(s) for s in gr['sizes'].split(';')]
                s = (dict(grid='narms_offrho', structure=f'g{gr["gid"]}', gid=int(gr['gid']), m=np.nan, m_tilde=float(gr['m_tilde'])),
                     sizes, int(gr['n']), int(gr['k']), 1 + (float(gr['m_tilde']) - 1) * rho)
                a2, r2 = _offgrid_structs(model, th, rho, p, [s], prov, 'offgrid_narms', keep)
                agg.merge(a2)
                rows.append(r2)
    return agg, (pd.concat(rows, ignore_index=True) if rows else pd.DataFrame())


def _tasks(cfg, keep):
    from cluster_exact import load_structures
    E = pd.read_csv(cg.OUT / 'cluster_equal.csv', usecols=['model', 'm', 'k', 'rho', 'p'])
    eq = E.drop_duplicates()
    et = [(int(model), int(m), tuple(sorted(int(x) for x in gr.k.unique())), float(rho), float(p), keep)
          for (model, m, rho, p), gr in eq.groupby(['model', 'm', 'rho', 'p'])]
    S = load_structures(cfg)
    ginfo = {int(r.gid): dict(n=int(r.n), k=int(r.k), m_tilde=float(r.m_tilde), sizes=[int(x) for x in r.sizes.split(';')])
             for r in S.itertuples()}
    nt = []
    for f in sorted((cg.STORE / 'narms').glob('M*_c*.npy')):
        model, chunk = f.stem.split('_')
        nt.append((int(model[1:]), int(chunk[1:]), ginfo, keep))
    pairs = [(k, m) for m in crm.OFF_M for k in crm.OFF_K if 10 <= k * m <= cfg.nmax]
    bym = {}
    for k, m in pairs:
        bym.setdefault(m, []).append(k)
    ot = [(model, m, tuple(sorted(ks)), rho, p, keep) for model in (2, 1) for m, ks in bym.items() for rho in crm.OFF_RHO for p in cg.P_GRID]
    ot.sort(key=lambda t: -t[1] * (10 if t[0] == 2 else 1))
    recs = S.to_dict('records')
    nch = 192 if cfg.scale == 'full' else 8
    on = [(model, recs[i::nch], keep) for model in (2, 1) for i in range(nch) if recs[i::nch]]
    return et, nt, ot, on


def _run(pool, cfg, keep):
    et, nt, ot, on = _tasks(cfg, keep)
    agg, rows = Agg(), []
    for fn, tasks in ((offgrid_equal_task, ot), (offgrid_narms_task, on), (equal_task, et), (narms_task, nt)):
        for a, r in pool.imap_unordered(fn, tasks):
            agg.merge(a)
            if len(r):
                rows.append(r)
    return agg, (pd.concat(rows, ignore_index=True) if rows else pd.DataFrame())


def _assessment(agg):
    out = []
    for (setname, model, a, fam, c), (n, v, mx, w) in sorted(agg.d.items(), key=lambda kv: (kv[0][3], kv[0][4], kv[0][0], kv[0][1], kv[0][2])):
        out.append(dict(set=setname, model=model, alpha=a, family=fam, parameter=c, scenarios=n, violations=v, max_ratio=mx,
                        worst=dict(structure=w[0], rho=w[1], p=w[2], alpha=w[3], base_variant=w[4])))
    return out


def _smallest(assess, fam, sets, alphas=(0.025, 0.05), models=(1, 2)):
    """Smallest parameter of a family from which every larger parameter has no violation in the given sets."""
    grid = A_GRID if fam == 'a' else B_GRID
    bad = {c: 0 for c in grid}
    mx = {c: 0.0 for c in grid}
    for r in assess:
        if r['family'] == fam and r['set'] in sets and r['alpha'] in alphas and r['model'] in models:
            bad[r['parameter']] += r['violations']
            mx[r['parameter']] = max(mx[r['parameter']], r['max_ratio'])
    best = None
    for c in reversed(grid):
        if bad[c] == 0:
            best = c
        else:
            break
    clean_below = [c for c in grid if best is not None and c < best and bad[c] == 0]
    return dict(parameter=best, max_ratio=mx[best] if best is not None else None,
                smaller_parameters_without_violation=clean_below,
                violations_by_parameter={str(c): bad[c] for c in grid}, max_ratio_by_parameter={str(c): mx[c] for c in grid})


# ---------------------------------------------------------------- paper-level effects (no pmfs needed)
def _dec(n, A, M, dW, dB, p=0.9, a=0.025):
    W, _ = cg.thresholds(n, p, a, dW)
    if A + M <= W:
        return 'within'
    return 'above' if A >= b_threshold(n, p, a, dB) else 'unresolved'


def _counts(dd, ref):
    return dict(within=dd.count('within'), above=dd.count('above'), unresolved=dd.count('unresolved'),
                changed=sum(x != y for x, y in zip(dd, ref)),
                within_lost=sum(y == 'within' and x != 'within' for x, y in zip(dd, ref)),
                above_lost=sum(y == 'above' and x != 'above' for x, y in zip(dd, ref)),
                reversals=sum({x, y} == {'within', 'above'} for x, y in zip(dd, ref)))


def paper_effects(options):
    """options: list of (label, fW, fB) with fW, fB functions of D. NARMS MIC90 decisions at the exact rho values,
    critical design effects (medians per programme) and the CRyPTIC decisions with the NARMS median and p90 D."""
    DG = pd.read_csv(cg.OUT / 'design_effect_groups.csv')
    DE = json.load(open(cg.OUT / 'design_effect.json', encoding='utf-8'))
    CG = pd.read_csv(cg.OUT / 'critical_deff_groups.csv')
    n_, A_, M_, mt_ = DG.n.astype(int).tolist(), DG.A.astype(int).tolist(), DG.M.astype(int).tolist(), DG.m_tilde.tolist()
    one = [_dec(n, a, m, 1.0, 1.0) for n, a, m in zip(n_, A_, M_)]
    out = dict(rho=dict(estimate=DE['rho'], upper95=DE['rho_upper95'], est031=0.031), narms_mic90={}, critical={}, cryptic={})
    for lab, rho in (('estimate', DE['rho']), ('upper95', DE['rho_upper95']), ('est031', 0.031)):
        D = [1 + (mt - 1) * rho for mt in mt_]
        true = [_dec(n, a, m, d, d) for n, a, m, d in zip(n_, A_, M_, D)]
        rec = {'D = true': dict(vs_D1=_counts(true, one))}
        for ol, fW, fB, *_ in options:
            dd = [_dec(n, a, m, fW(d), fB(d)) for n, a, m, d in zip(n_, A_, M_, D)]
            rec[ol] = dict(vs_D_true=_counts(dd, true), vs_D1=_counts(dd, one))
        out['narms_mic90'][lab] = rec
    # critical design effects: identity by bisection (as the paper), then B side through the inverse of g
    def crit(n, A, M, d0):
        lo, hi = 1.0, 2.0
        while _dec(n, A, M, hi, hi) == d0 and hi < 1e6:
            lo, hi = hi, hi * 2
        for _ in range(60):
            mid = (lo + hi) / 2
            if _dec(n, A, M, mid, mid) == d0:
                lo = mid
            else:
                hi = mid
        return lo
    G = CG[CG.MIC90 != 'unresolved'].reset_index(drop=True)
    G['crit'] = [crit(int(n), int(a), int(m), d) for n, a, m, d in zip(G.n, G.A, G.M, G.MIC90)]
    # the paper's critical design effects: before the R4b correction from the same D on both sides (design_effect.json
    # without 'above_slope'); with it, an 'above' decision is lost where 1 + slope (D - 1) reaches the uncorrected value
    slope = DE.get('above_slope')
    paper_crit = G.crit if slope is None else G.crit.where(G.MIC90 != 'above', 1 + (G.crit - 1) / slope)
    rel = float((paper_crit / G.critical_design_effect - 1).abs().max())
    out['critical']['reproduction_max_rel_diff_vs_paper'] = rel
    out['critical']['paper_above_slope'] = slope       # None: the paper's values follow the rule without correction
    paper = {}
    for prog, gg in G.groupby('programme'):
        paper[prog] = {k: float(gg.loc[gg.MIC90 == k, 'critical_design_effect'].median()) for k in ('within', 'above')}
    out['critical']['paper_medians'] = paper
    for ol, inv, fB in [('identity', lambda x: x, lambda d: d)] + [(o[0], o[3], o[2]) for o in options if len(o) > 3]:
        med, check = {}, 0
        for prog, gg in G.groupby('programme'):
            w = gg[gg.MIC90 == 'within']
            ab = gg[gg.MIC90 == 'above']
            ca = np.array([inv(x) for x in ab.crit])
            for (n, a, m), c in zip(zip(ab.n.astype(int), ab.A.astype(int), ab.M.astype(int)), ca):
                # the 'above' decision holds just below the transformed critical value and is lost just above it
                if c > 1 and _dec(n, a, m, 1.0, fB(c * (1 - 1e-9))) != 'above':
                    check += 1
                if _dec(n, a, m, 1.0, fB(max(c, 1.0) * (1 + 1e-6))) == 'above':
                    check += 1
            med[prog] = dict(within=float(w.crit.median()), above=float(np.median(ca)), above_decisions=int(len(ab)),
                             above_lost_for_every_D_above_1=int((ca < 1).sum()))
        out['critical'][ol] = dict(medians=med, direct_check_failures=check)
    # CRyPTIC with the NARMS median and p90 design effects
    C = CG[CG.programme == 'CRyPTIC']
    cn, ca_, cm = C.n.astype(int).tolist(), C.A.astype(int).tolist(), C.M.astype(int).tolist()
    cbase = [_dec(n, a, m, 1.0, 1.0) for n, a, m in zip(cn, ca_, cm)]
    for lab, d in (('deff_narms_median', DE['estimate']['deff_median']), ('deff_narms_p90', DE['estimate']['deff_p90'])):
        rec = dict(D=d)
        for ol, fW, fB in [('identity', lambda x: x, lambda x: x)] + [o[:3] for o in options]:
            dd = [_dec(n, a, m, fW(d), fB(d)) for n, a, m in zip(cn, ca_, cm)]
            c = _counts(dd, cbase)
            rec[ol] = dict(to_unresolved=c['changed'], within_lost=c['within_lost'], above_lost=c['above_lost'], reversals=c['reversals'])
        out['cryptic'][lab] = rec
    out['cryptic']['groups'] = len(C)
    return out


# ---------------------------------------------------------------- stage
def stage_remedy2(cfg, pool, args):
    from cluster_exact import log, save_json, with_prov
    t0 = time.time()
    agg, _ = _run(pool, cfg, frozenset())
    assess = _assessment(agg)
    real = ['realistic_equal', 'realistic_narms']
    # 'thresholds' names the functions as they were at the time of the study; _B then is _B_at now (see cluster_grid)
    res = dict(definition=dict(W='W(n, p, alpha, D), unchanged', B='B(n, p, alpha, g(D))', family_a='g(D) = c D, c = 1.00..1.30',
                               family_b="g(D) = 1 + c' (D - 1), c' = 1.0..8.0", thresholds='panel_mic.wording._W and _B',
                               sets=SETS, tolerance_relative=cg.RATIO_TOL),
               assessment=assess, smallest={})
    for fam in ('a', 'b'):
        res['smallest'][fam] = dict(
            realistic_grid=_smallest(assess, fam, real),
            realistic_grid_and_offgrid=_smallest(assess, fam, real + ['offgrid_equal', 'offgrid_narms']),
            everywhere=_smallest(assess, fam, SETS),
            everywhere_alpha_0025=_smallest(assess, fam, SETS, alphas=(0.025,)),
            everywhere_alpha_005=_smallest(assess, fam, SETS, alphas=(0.05,)),
            everywhere_model1=_smallest(assess, fam, SETS, models=(1,)),
            everywhere_model2=_smallest(assess, fam, SETS, models=(2,)))
    log('R4 smallest parameters', {f: {k: v['parameter'] for k, v in res['smallest'][f].items()} for f in ('a', 'b')})
    # rows for the identity and the selected parameters
    keep = {('a', 1.0), ('b', 1.0)}
    for fam in ('a', 'b'):
        for v in res['smallest'][fam].values():
            if v['parameter'] is not None:
                keep.add((fam, v['parameter']))
    _, X = _run(pool, cfg, frozenset(keep))
    X = X.sort_values(['grid', 'structure', 'model', 'rho', 'p', 'alpha', 'base_variant', 'family', 'parameter'])
    cg.write_csv_gz(with_prov(X), cg.OUT / 'cluster_remedy2.csv.gz', float_format='%.17g')
    T = X[['n', 'p', 'alpha', 'D_for_B', 'B']].drop_duplicates().rename(columns={'D_for_B': 'D'})
    T.to_csv(cg.STORE / 'thr_remedy2.csv', index=False, lineterminator='\n', float_format='%.17g')
    samp = T.sample(n=min(2000, len(T)), random_state=20261207).assign(W=-999)
    sp = cg.STORE / 'thr_remedy2_sample.csv'
    samp.to_csv(sp, index=False, lineterminator='\n', float_format='%.17g')
    subprocess.run([sys.executable, 'work/hp/cluster_exact.py', '--recheck-thresholds', str(sp)], check=True)
    Rk = pd.read_csv(str(sp).replace('.csv', '_rechecked.csv'))
    res['threshold_recheck'] = dict(distinct_B_thresholds=len(T), rechecked=len(Rk), mismatches=int((Rk.B != Rk.B2).sum()),
                                    inconsistent_duplicates=int(T.duplicated(['n', 'p', 'alpha', 'D']).sum()))
    res['rows_written_for'] = sorted([list(k) for k in keep])
    # paper-level effects: identity, R3 at its grid value, R4 a and b at their smallest parameters everywhere
    RJ = json.load(open(cg.OUT / 'cluster_remedy.json', encoding='utf-8'))          # stage remedy precedes remedy2: required
    c3 = RJ.get('r3_smallest_c') or 1.15
    ca = res['smallest']['a']['everywhere']['parameter']
    cb = res['smallest']['b']['everywhere']['parameter']
    opts = [(f'R3 c={c3:.2f} (W and B)', lambda d, c=c3: c * d, lambda d, c=c3: c * d)]
    if ca is not None:
        opts.append((f'R4a c={ca:.2f}', lambda d: d, lambda d, c=ca: c * d, lambda x, c=ca: x / c))
    if cb is not None:
        opts.append((f'R4b c\'={cb:.1f}', lambda d: d, lambda d, c=cb: 1 + c * (d - 1), lambda x, c=cb: 1 + (x - 1) / c))
    res['paper_effects'] = paper_effects(opts)
    save_json(res, cg.OUT / 'cluster_remedy2.json')
    log(f'remedy2 done in {time.time() - t0:.0f}s; rows written {len(X)}; R4a {ca}, R4b {cb}')
