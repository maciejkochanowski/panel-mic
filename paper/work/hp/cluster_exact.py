"""Exact error of Panel-MIC's design-effect option under clustered sampling (driver).

Isolates come in clusters (states). For every structure (equal clusters on a k x m grid, and the real
NARMS state structure of the 5,731 MIC90 groups), cluster model (beta-binomial, logit-normal), intracluster
correlation rho, percentile level p, per-tail error alpha and rule variant (the D given to Panel-MIC), the
exact probabilities of a false "within the panel" (P(X <= W)) and of a false "above the panel" (P(X >= B))
are computed at the worst case theta = 1 - p, with W and B taken from Panel-MIC: W = panel_mic.wording._W(n, p, alpha,
D) and B = panel_mic.wording._B_at(n, p, alpha, D), that is n and the counts divided by the same D on both sides (the
rule before the R4b correction; see cluster_grid.py). Panel-MIC 3.0.0 takes B at D' = 1 + 1.2 (D - 1), i.e.
_B(n, p, alpha, D) = _B_at(n, p, alpha, D'); that rule is evaluated by the stage remedy2 (cluster_remedy2.py, family b,
c' = 1.2) and checked against _B by V10 (cluster_verify.py).

Run from the folder that contains work/ and data/ (data/narms_clean.parquet is built by narms_prep.py):

    python3 work/hp/cluster_exact.py --scale pilot --workers 16                     # local pilot
    python3 work/hp/cluster_exact.py --scale full --workers 192 --wheel ./panel_mic-3.1.3-py3-none-any.whl

Stages (default all, in this order): preflight, equal, narms, verify, mc, remedy, offgrid, summary, remedy2.
Outputs: work/hp/out/cluster_* (see cluster_report.md); large intermediate pmfs in ./cluster_store/.
Extended precision (cluster_grid.EXT_TRIGGER): the errors of a scenario whose float64 pmf sums to 1 only within more
than 1e-13 come from its extended-precision pmf in every output; in cluster_equal.csv and cluster_narms.csv.gz such rows
have ext_precision = True and pmf_sum_dev is the deviation from 1 of the pmf the errors come from.
Determinism: no output depends on the number of processes or on the order in which the parallel tasks finish. Rows
are sorted by a fixed key before writing, gzip files have a fixed header (cluster_grid.write_csv_gz: mtime 0, no file
name), one scenario among exactly equal maxima is named by a fixed order (cluster_grid.tie_key: smallest k and m, or
smallest group id), and no wall-clock time is written to an output (only to the log).
"""
import argparse
import json
import multiprocessing as mpc
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path('./work/hp').resolve()))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import cluster_grid as cg  # noqa: E402

STAGES = ['preflight', 'equal', 'narms', 'verify', 'mc', 'remedy', 'offgrid', 'summary', 'remedy2']
EXT_TRIGGER = cg.EXT_TRIGGER      # extended-precision trigger, applied inside cluster_grid.evaluate_set
T0 = float(os.environ.setdefault('PM_T0', str(time.time())))


def log(*a):
    print(f'[{time.time() - T0:8.1f}s]', *a, flush=True)


class Cfg:
    def __init__(self, scale):
        self.scale = scale
        full = scale == 'full'
        self.nmax = 10000 if full else 300
        self.narms_groups = None if full else 200
        self.mc_r = 4 * 10 ** 8 if full else 10 ** 6
        self.mc_r_big = 10 ** 9 if full else 10 ** 6
        self.mc_blocks = 192
        self.v5_nmax = 2000 if full else 300


def save_json(obj, path):
    with open(path, 'w', newline='\n', encoding='utf-8') as f:          # LF on every platform
        json.dump(obj, f, indent=1, default=lambda o: o.item() if hasattr(o, 'item') else str(o))


def put_check(name, rec):
    cg.STORE.mkdir(exist_ok=True)
    save_json(rec, cg.STORE / f'check_{name}.json')


def with_prov(df):
    pv = json.load(open(cg.STORE / 'provenance.json', encoding='utf-8'))
    df = df.copy()
    df['panel_mic_version'] = pv['panel_mic']
    df['wheel_sha256'] = pv['wheel_sha256']
    return df


# ---------------------------------------------------------------- preflight
SELFTEST = [(1, 4, 29, 0.031, 0.9), (1, 10, 10, 0.031, 0.95), (1, 2, 100, 0.05, 0.99), (1, 1, 116, 0.031, 0.9),
            (1, 30, 10, 0.2, 0.9), (1, 3, 50, 0.001, 0.95), (1, 100, 2, 0.1, 0.99), (1, 5, 20, 0.033, 0.9),
            (2, 4, 29, 0.031, 0.9), (2, 10, 10, 0.031, 0.95), (2, 2, 100, 0.05, 0.99), (2, 1, 116, 0.031, 0.9),
            (2, 30, 10, 0.2, 0.9), (2, 3, 50, 0.001, 0.95), (2, 100, 2, 0.1, 0.99), (2, 5, 20, 0.033, 0.9),
            (1, 2, 150, 0.02, 0.9), (2, 2, 150, 0.02, 0.9), (1, 300, 1, 0.031, 0.9), (2, 6, 50, 0.01, 0.95)]


def _selftest_one(t):
    model, k, m, rho, p = t
    th = cg.eps(p)
    dv = cg.variant_d(float(m), rho)
    tt = [cg.thresholds(k * m, p, a, dv[v]) for v in cg.VARIANTS for a in cg.ALPHAS]
    r = cg.evaluate_set(model, th, rho, [[m] * k], [tt], cg.Provider(), ext=False)[0]   # same path as the pilot reference
    out = []
    for (v, a), (W, B), (ew, ea) in zip([(v, a) for v in cg.VARIANTS for a in cg.ALPHAS], tt, r['tails']):
        out.append(dict(model=model, k=k, m=m, rho=rho, p=p, variant=v, alpha=a, W=W, B=B, err_within=ew, err_above=ea))
    return out


def stage_preflight(cfg, pool, args):
    pv = cg.provenance(args.wheel)
    save_json(pv, cg.STORE / 'provenance.json')
    log('provenance', pv)
    S = cg.narms_structures()
    D = pd.read_csv(cg.OUT / 'design_effect_groups.csv')
    M = D.merge(S, on=cg.KEYS, how='outer', suffixes=('_paper', ''), indicator=True)
    both = M['_merge'] == 'both'
    n_bad = int((~both).sum() + (M.loc[both, 'n_paper'] != M.loc[both, 'n']).sum())
    mt_rel = (M.loc[both, 'm_tilde'] / M.loc[both, 'm_tilde_paper'] - 1).abs()
    mt_bad = int((mt_rel > 1e-9).sum())
    v0 = dict(passed=bool(len(D) == 5731 and len(S) == 5731 and n_bad == 0 and mt_bad == 0), groups_paper=len(D),
              groups_rebuilt=len(S), n_mismatches=n_bad, m_tilde_mismatches=mt_bad, max_rel_m_tilde=float(mt_rel.max()),
              k_min=int(S.k.min()), k_median=float(S.k.median()), k_max=int(S.k.max()), groups_one_state=int((S.k == 1).sum()),
              n_min=int(S.n.min()), n_max=int(S.n.max()), m_tilde_max=float(S.m_tilde.max()),
              largest_cluster=int(max(int(s.split(';')[-1]) for s in S.sizes)))
    put_check('V0', v0)
    log('V0', v0)
    if not v0['passed']:
        raise SystemExit('V0 failed: NARMS structure differs from design_effect_groups.csv')
    S.sort_values(cg.KEYS).to_csv(cg.OUT / 'cluster_narms_structure.csv', index=False, lineterminator='\n')
    # self-test against the local pilot values
    ref_path = cg.OUT / 'cluster_selftest_ref.csv'
    res = pd.DataFrame([r for rows in pool.map(_selftest_one, SELFTEST) for r in rows])
    if ref_path.exists():
        ref = pd.read_csv(ref_path)
        mm = res.merge(ref, on=['model', 'k', 'm', 'rho', 'p', 'variant', 'alpha'], suffixes=('', '_ref'))
        dw = max(cg.rel(a, b) if b > 1e-300 else abs(a - b) for a, b in zip(mm.err_within, mm.err_within_ref))
        da = max(cg.rel(a, b) if b > 1e-300 else abs(a - b) for a, b in zip(mm.err_above, mm.err_above_ref))
        thr_same = bool((mm.W == mm.W_ref).all() and (mm.B == mm.B_ref).all())
        st = dict(passed=bool(len(mm) == len(ref) == len(res) and thr_same and max(dw, da) <= 1e-10), rows=len(mm),
                  thresholds_identical=thr_same, max_rel_diff=float(max(dw, da)), tolerance=1e-10)
        put_check('selftest', st)
        log('self-test', st)
        if not st['passed']:
            raise SystemExit('self-test against the local pilot values failed')
    elif cfg.scale == 'pilot':
        res.to_csv(ref_path, index=False, lineterminator='\n', float_format='%.17g')
        put_check('selftest', dict(passed=True, written_reference=str(ref_path), rows=len(res)))
        log('self-test reference written', ref_path)
    else:
        raise SystemExit('missing work/hp/out/cluster_selftest_ref.csv (run the local pilot first)')


# ---------------------------------------------------------------- equal clusters
def equal_tasks(cfg):
    bym = {}
    for k, m in cg.equal_pairs(cfg.nmax):
        bym.setdefault(m, []).append(k)
    tasks = [(model, m, tuple(sorted(ks)), rho, p) for model in (1, 2) for m, ks in bym.items()
             for rho in cg.RHO_GRID for p in cg.P_GRID]
    tasks.sort(key=lambda t: -(t[1] * (10 if t[0] == 2 else 1) + max(t[2]) * t[1] / 100))
    return tasks


def _rows_for(base, n, p, dvals, vlist, tt, tails, sumdev, nodes, conv, ext):
    rows, thr = [], []
    i = 0
    for v in vlist:
        for a in cg.ALPHAS:
            W, B = tt[i]
            ew, ea = tails[i]
            i += 1
            d = dvals[v]
            rows.append(dict(base, alpha=a, variant=v, D=d, D_in_1_100=bool(1 <= d <= 100), W=W, B=B,
                             err_within=ew, err_above=ea, ratio_within=ew / a, ratio_above=ea / a,
                             pmf_sum_dev=sumdev, nodes=nodes, converged=conv, ext_precision=bool(ext)))
            thr.append((n, p, a, d, W, B))
    return rows, thr


def equal_task(t):
    model, m, ks, rho, p = t
    t0 = time.time()
    th = cg.eps(p)
    dv = cg.variant_d(float(m), rho)
    thr = [[cg.thresholds(k * m, p, a, dv[v]) for v in cg.VARIANTS for a in cg.ALPHAS] for k in ks]
    prov = cg.Provider()
    res = cg.evaluate_set(model, th, rho, [[m] * k for k in ks], thr, prov, keep=True)
    rows, checks, thrrows, store = [], [], [], {}
    for k, tt, r in zip(ks, thr, res):
        n = k * m
        mc_, vc_ = cg.closed_moments(n, m, th, rho)
        # sum_dev of the check record: the float64 pmf (the trigger quantity); ext_sum_dev: the extended-precision pmf
        checks.append(dict(grid='equal', model=model, structure=f'k{k}_m{m}', k=k, m=m, n=n, m_tilde=float(m), rho=rho, p=p,
                           sum_dev=r['sum'] - 1, mean_rel=cg.rel(r['mean'], mc_), var_rel=cg.rel(r['var'], vc_),
                           bound=r['bound'], nodes=r['nodes'], change=r['change'], converged=r['converged'],
                           ext=r['ext'], ext_sum_dev=r['ext_sum_dev']))
        base = dict(model=model, k=k, m=m, n=n, rho=rho, p=p, theta=th)
        rr, tr = _rows_for(base, n, p, dv, cg.VARIANTS, tt, r['tails'], r['sum_dev'], r['nodes'], r['converged'], r['ext'])
        rows += rr
        thrrows += tr
        store[f'k{k}'] = r['pmf']          # the float64 pmf; cluster_grid.stored_tails re-applies the trigger
    store['nodes'] = np.array(res[0]['nodes'] if res else 0)      # one trapezoid resolution per task (joint refinement)
    d = cg.STORE / 'equal'
    d.mkdir(parents=True, exist_ok=True)
    np.savez(d / f'M{model}_m{m}_r{rho}_p{p}.npz', **store)
    return rows, checks, thrrows, (t, time.time() - t0)


def stage_equal(cfg, pool, args):
    tasks = equal_tasks(cfg)
    log(f'equal grid: {len(tasks)} pmf tasks, {len(cg.equal_pairs(cfg.nmax))} (k, m) pairs')
    rows, checks, thr, times = [], [], [], []
    for i, (r, c, t, tm) in enumerate(pool.imap_unordered(equal_task, tasks)):
        rows += r
        checks += c
        thr += t
        times.append(tm)
        if (i + 1) % max(1, len(tasks) // 20) == 0:
            log(f'  equal {i + 1}/{len(tasks)}')
    E = pd.DataFrame(rows)
    vord = {v: i for i, v in enumerate(cg.VARIANTS)}
    E['_v'] = E.variant.map(vord)
    E = E.sort_values(['model', 'k', 'm', 'rho', 'p', 'alpha', '_v']).drop(columns='_v')
    cols = ['model', 'k', 'm', 'n', 'rho', 'p', 'theta', 'alpha', 'variant', 'D', 'D_in_1_100', 'W', 'B', 'err_within',
            'err_above', 'ratio_within', 'ratio_above', 'pmf_sum_dev', 'nodes', 'converged', 'ext_precision']
    with_prov(E[cols]).to_csv(cg.OUT / 'cluster_equal.csv', index=False, lineterminator='\n', float_format='%.17g')
    pd.DataFrame(checks).to_csv(cg.STORE / 'pmfchecks_equal.csv', index=False, lineterminator='\n', float_format='%.17g')
    pd.DataFrame(thr, columns=['n', 'p', 'alpha', 'D', 'W', 'B']).to_csv(cg.STORE / 'thr_equal.csv', index=False, lineterminator='\n', float_format='%.17g')
    tm = sorted(times, key=lambda x: -x[1])[:5]
    log(f'equal grid done: {len(E)} rows; slowest tasks {[(t[:2] + t[3:5], round(s, 1)) for t, s in tm]}')


# ---------------------------------------------------------------- NARMS structures
def load_structures(cfg):
    S = pd.read_csv(cg.OUT / 'cluster_narms_structure.csv', dtype={'sizes': str}).sort_values(cg.KEYS).reset_index(drop=True)
    S['gid'] = np.arange(len(S))
    if cfg.narms_groups:
        rng = np.random.default_rng(20261207)
        S = S.iloc[np.sort(rng.choice(len(S), cfg.narms_groups, replace=False))].reset_index(drop=True)
    return S


def narms_task(t):
    model, chunk_id, groups = t
    t0 = time.time()
    prov = cg.Provider()
    rows, checks, thrrows, pm, idx = [], [], [], [], []
    for rho in cg.RHO_NARMS:
        vlist = cg.VARIANTS + (['est031'] if rho == 0.033 else [])
        for p in cg.P_GRID:
            th = cg.eps(p)
            for g in groups:
                sizes = [int(s) for s in g['sizes'].split(';')]
                n, mt = int(g['n']), float(g['m_tilde'])
                dv = cg.variant_d(mt, rho, with_est=(rho == 0.033))
                tt = [cg.thresholds(n, p, a, dv[v]) for v in vlist for a in cg.ALPHAS]
                r = cg.evaluate_set(model, th, rho, [sizes], [tt], prov, keep=True)[0]
                mc_, vc_ = cg.closed_moments(n, mt, th, rho)
                checks.append(dict(grid='narms', model=model, structure=f'g{g["gid"]}', k=int(g['k']), m=float('nan'), n=n,
                                   m_tilde=mt, rho=rho, p=p, sum_dev=r['sum'] - 1, mean_rel=cg.rel(r['mean'], mc_),
                                   var_rel=cg.rel(r['var'], vc_), bound=r['bound'], nodes=r['nodes'], change=r['change'],
                                   converged=r['converged'], ext=r['ext'], ext_sum_dev=r['ext_sum_dev']))
                base = {key: g[key] for key in cg.KEYS}
                base.update(gid=int(g['gid']), n=n, k=int(g['k']), m_tilde=mt, model=model, rho=rho, p=p)
                rr, tr = _rows_for(base, n, p, dv, vlist, tt, r['tails'], r['sum_dev'], r['nodes'], r['converged'], r['ext'])
                rows += rr
                thrrows += tr
                idx.append((int(g['gid']), rho, p, model, sum(len(x) for x in pm), len(r['pmf']), r['nodes']))
                pm.append(r['pmf'])
    d = cg.STORE / 'narms'
    d.mkdir(parents=True, exist_ok=True)
    np.save(d / f'M{model}_c{chunk_id}.npy', np.concatenate(pm))
    pd.DataFrame(idx, columns=['gid', 'rho', 'p', 'model', 'offset', 'length', 'nodes']).to_csv(d / f'M{model}_c{chunk_id}.csv', index=False, lineterminator='\n')
    return rows, checks, thrrows, (model, chunk_id, time.time() - t0)


def stage_narms(cfg, pool, args):
    S = load_structures(cfg)
    recs = S.to_dict('records')
    # chunks balanced by sum of n^2 (convolution cost) in sorted order
    nch = 384 if cfg.scale == 'full' else 16
    cost = np.array([r['n'] ** 1.5 + 50 for r in recs])
    order = np.argsort(-cost)
    bins = [[] for _ in range(nch)]
    load = np.zeros(nch)
    for i in order:
        j = int(np.argmin(load))
        bins[j].append(recs[i])
        load[j] += cost[i]
    tasks = [(model, j, sorted(b, key=lambda r: r['gid'])) for model in (2, 1) for j, b in enumerate(bins) if b]
    # the remedy stages read every chunk file of this directory, so no chunk of an earlier run (another scale or grid)
    # may remain: remove them before the tasks write the chunks of this run
    d = cg.STORE / 'narms'
    d.mkdir(parents=True, exist_ok=True)
    for f in sorted(d.glob('M*_c*.npy')) + sorted(d.glob('M*_c*.csv')):
        f.unlink()
    log(f'NARMS: {len(S)} groups, {len(tasks)} tasks')
    rows, checks, thr = [], [], []
    for i, (r, c, t, tm) in enumerate(pool.imap_unordered(narms_task, tasks)):
        rows += r
        checks += c
        thr += t
        if (i + 1) % max(1, len(tasks) // 20) == 0:
            log(f'  narms {i + 1}/{len(tasks)}')
    Nr = pd.DataFrame(rows)
    vord = {v: i for i, v in enumerate(cg.VARIANTS + ['est031'])}
    Nr['_v'] = Nr.variant.map(vord)
    Nr = Nr.sort_values(['gid', 'model', 'rho', 'p', 'alpha', '_v']).drop(columns='_v')
    cols = cg.KEYS + ['n', 'k', 'm_tilde', 'model', 'rho', 'p', 'alpha', 'variant', 'D', 'D_in_1_100', 'W', 'B',
                      'err_within', 'err_above', 'ratio_within', 'ratio_above', 'pmf_sum_dev', 'converged', 'nodes', 'gid',
                      'ext_precision']
    cg.write_csv_gz(with_prov(Nr[cols]), cg.OUT / 'cluster_narms.csv.gz', float_format='%.17g')
    pd.DataFrame(checks).to_csv(cg.STORE / 'pmfchecks_narms.csv', index=False, lineterminator='\n', float_format='%.17g')
    pd.DataFrame(thr, columns=['n', 'p', 'alpha', 'D', 'W', 'B']).to_csv(cg.STORE / 'thr_narms.csv', index=False, lineterminator='\n', float_format='%.17g')
    log(f'NARMS done: {len(Nr)} rows')


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--scale', choices=['full', 'pilot'], default='pilot')
    ap.add_argument('--workers', type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument('--stages', default=','.join(STAGES))
    ap.add_argument('--wheel', default='./panel_mic-3.1.3-py3-none-any.whl')
    ap.add_argument('--recheck-thresholds', default=None, help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.recheck_thresholds:
        import cluster_verify as cv
        cv.recheck_thresholds_child(args.recheck_thresholds)
        return
    os.environ['PM_WHEEL'] = args.wheel
    cfg = Cfg(args.scale)
    cg.OUT.mkdir(parents=True, exist_ok=True)
    cg.STORE.mkdir(exist_ok=True)
    stages = [s.strip() for s in args.stages.split(',') if s.strip()]
    bad = [s for s in stages if s not in STAGES]
    if bad:
        raise SystemExit(f'unknown stage(s) {bad}; choose from {STAGES}')
    import cluster_mc as cmc
    import cluster_remedy as crm
    import cluster_remedy2 as crm2
    import cluster_verify as cv
    fn = dict(preflight=stage_preflight, equal=stage_equal, narms=stage_narms, verify=cv.stage_verify,
              mc=cmc.stage_mc, remedy=crm.stage_remedy, offgrid=crm.stage_offgrid, summary=crm.stage_summary,
              remedy2=crm2.stage_remedy2)
    log(f'scale={cfg.scale} workers={args.workers} stages={stages}')
    ctx = mpc.get_context('spawn')
    with ctx.Pool(args.workers) as pool:
        for s in STAGES:
            if s in stages:
                t = time.time()
                log(f'== stage {s} started')
                fn[s](cfg, pool, args)
                log(f'== stage {s} finished in {time.time() - t:.1f}s')
                with open(cg.STORE / 'stages_done.txt', 'a', newline='\n', encoding='utf-8') as f:
                    f.write(f'{s} {time.time() - t:.1f}\n')
    log('all requested stages done')


if __name__ == '__main__':
    main()
