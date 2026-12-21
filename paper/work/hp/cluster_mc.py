"""Monte Carlo spot checks (gate V8) of the exact clustered-sampling errors.

Independent of the exact code: the data-generating model is simulated directly (cluster effects drawn from
Beta(a, b) for model 1 and from expit(mu + sigma Z) with continuous normal Z for model 2, then binomial
counts per cluster), and both errors are estimated with the same Panel-MIC thresholds W, B of every
rule variant and alpha (cluster_grid.thresholds: panel_mic.wording._W and _B_at, the same D on both sides).
Each scenario is split into 192 blocks with independent PCG64 streams from
numpy.random.SeedSequence(20261207): scenario i, block b uses SeedSequence(20261207, spawn_key=(i, b)),
so the result does not depend on the number of processes. A comparison passes when
|MC - exact| <= 4 sqrt(e (1 - e) / R) with e the exact value; a failing scenario is repeated with 4 R and
the independent streams spawn_key=(1000 + i, b), and both runs are reported.
Called by cluster_exact.py (stage mc); run from the folder that contains work/ and data/.
"""
import math
import time

import numpy as np
import pandas as pd
from scipy.special import expit

import cluster_grid as cg

MASTER = 20261207
EQUAL_LIST = [(4, 29, 0.031, 0.90), (10, 10, 0.031, 0.90), (20, 50, 0.031, 0.90), (2, 100, 0.031, 0.95),
              (5, 200, 0.05, 0.90), (50, 20, 0.031, 0.99), (100, 10, 0.1, 0.95), (1, 116, 0.031, 0.90),
              (8, 125, 0.2, 0.90), (3, 300, 0.01, 0.99), (200, 5, 0.031, 0.95), (100, 100, 0.031, 0.90)]
NARMS_K = [1, 2, 3, 4, 10, 19]


def narms_choice():
    """For each k in NARMS_K: (a) the group with the largest n, (b) the group with n closest to 116 (next closest if
    it is (a)); ties broken by the sorted group keys. Then p, rho and model are assigned cyclically in key order:
    p = 0.90, 0.95, 0.99 (period 3), rho = 0.031, 0.033 (period 2), model = 1, 1, 2, 2 (period 4)."""
    S = pd.read_csv(cg.OUT / 'cluster_narms_structure.csv', dtype={'sizes': str}).sort_values(cg.KEYS).reset_index(drop=True)
    S['gid'] = np.arange(len(S))
    pick = []
    for k in NARMS_K:
        g = S[S.k == k]
        a = g.sort_values(['n', 'gid'], ascending=[False, True]).iloc[0]
        g2 = g[g.gid != a.gid].assign(dist=lambda d: (d.n - 116).abs()).sort_values(['dist', 'gid'])
        b = g2.iloc[0]
        pick += [a, b]
    pick = sorted(pick, key=lambda r: r.gid)
    out = []
    for i, r in enumerate(pick):
        d = r.to_dict()
        d.update(p=cg.P_GRID[i % 3], rho=cg.RHO_NARMS[i % 2], model=1 + (i // 2) % 2)
        out.append(d)
    return out


def scenarios(cfg):
    sc = []
    for model in (1, 2):
        for j, (k, m, rho, p) in enumerate(EQUAL_LIST):
            sc.append(dict(kind='equal', label=f'k{k}_m{m}', model=model, sizes=[m] * k, m_tilde=float(m), rho=rho, p=p,
                           R=cfg.mc_r_big if j < 6 else cfg.mc_r, variants=list(cg.VARIANTS)))
    for g in narms_choice():
        sc.append(dict(kind='narms', label=f'g{g["gid"]}', model=g['model'], sizes=[int(x) for x in g['sizes'].split(';')],
                       m_tilde=float(g['m_tilde']), rho=g['rho'], p=g['p'], R=cfg.mc_r,
                       variants=list(cg.VARIANTS) + (['est031'] if g['rho'] == 0.033 else []),
                       group={key: g[key] for key in cg.KEYS}))
    for i, s in enumerate(sc):
        s['sid'] = i
    return sc


def _exact(s):
    th = cg.eps(s['p'])
    n = sum(s['sizes'])
    dv = cg.variant_d(s['m_tilde'], s['rho'], with_est='est031' in s['variants'])
    vl = [(v, a) for v in s['variants'] for a in cg.ALPHAS]
    tt = [cg.thresholds(n, s['p'], a, dv[v]) for v, a in vl]
    prov = cg.Provider()
    r = cg.evaluate_set(s['model'], th, s['rho'], [s['sizes']], [tt], prov)[0]
    par = (prov.params(th, s['rho'])[:2] if s['model'] == 2 else None)
    return s['sid'], [(v, a, dv[v], W, B, ew, ea) for (v, a), (W, B), (ew, ea) in zip(vl, tt, r['tails'])], par, r['converged']


def _block(t):
    sid, rep, b, nrep, model, sizes, par = t
    ss = np.random.SeedSequence(MASTER, spawn_key=((1000 if rep else 0) + sid, b))
    rng = np.random.Generator(np.random.PCG64(ss))
    sizes = np.asarray(sizes, dtype=np.int64)
    k, n = len(sizes), int(sizes.sum())
    hist = np.zeros(n + 1, dtype=np.int64)
    chunk = max(1, min(nrep, 4_000_000 // k))
    done = 0
    t0 = time.time()
    while done < nrep:
        c = min(chunk, nrep - done)
        if model == 1:
            pi = rng.beta(par[0], par[1], size=(c, k))
        else:
            pi = expit(par[0] + par[1] * rng.standard_normal((c, k)))
        x = rng.binomial(sizes[None, :], pi)
        hist += np.bincount(x.sum(axis=1), minlength=n + 1)
        done += c
    return sid, rep, hist, time.time() - t0


def _run(pool, sc, rep, nblocks, mult=1):
    tasks = []
    for s in sc:
        R = s['R'] * mult
        for b in range(nblocks):
            nrep = R // nblocks + (1 if b < R % nblocks else 0)
            tasks.append((s['sid'], rep, b, nrep, s['model'], s['sizes'], s['par']))
    tasks.sort(key=lambda t: -t[3] * len(t[5]))
    hists, secs = {}, 0.0
    for sid, _, h, tm in pool.imap_unordered(_block, tasks):
        hists[sid] = hists.get(sid, 0) + h
        secs += tm
    return hists, secs


def _compare(s, hist, R, rep):
    rows = []
    for (v, a, d, W, B, ew, ea) in s['exact']:
        n = len(hist) - 1
        for et, e, cnt in (('within', ew, int(hist[:W + 1].sum()) if W >= 0 else 0),
                           ('above', ea, int(hist[B:].sum()) if B <= n else 0)):
            mc = cnt / R
            se = math.sqrt(e * (1 - e) / R)
            z = (mc - e) / se if se > 0 else (0.0 if mc == e else math.inf)
            rows.append(dict(scenario=s['sid'], label=s['label'], kind=s['kind'], model=s['model'], structure=';'.join(map(str, s['sizes'])),
                             n=sum(s['sizes']), k=len(s['sizes']), m_tilde=s['m_tilde'], rho=s['rho'], p=s['p'], variant=v,
                             alpha=a, D=d, W=W, B=B, error_type=et, exact=e, mc=mc, count=cnt, R=R, se=se, z=z,
                             passed=bool(abs(z) <= 4), run='repeat_4R' if rep else 'main', seed_entropy=MASTER,
                             spawn_key_first=(1000 if rep else 0) + s['sid'], generator='PCG64'))
    return rows


def stage_mc(cfg, pool, args):
    from cluster_exact import log, put_check, with_prov
    sc = scenarios(cfg)
    ex = {sid: (rows, par, conv) for sid, rows, par, conv in pool.map(_exact, sc)}
    for s in sc:
        s['exact'], par, s['exact_converged'] = ex[s['sid']]
        th = cg.eps(s['p'])
        if s['model'] == 1:
            sfac = (1 - s['rho']) / s['rho']
            s['par'] = (th * sfac, (1 - th) * sfac)
        else:
            s['par'] = tuple(par)
    pd.DataFrame([dict(sid=s['sid'], kind=s['kind'], label=s['label'], model=s['model'], rho=s['rho'], p=s['p'], R=s['R'],
                       k=len(s['sizes']), n=sum(s['sizes']), sizes=';'.join(map(str, s['sizes'])),
                       par1=s['par'][0], par2=s['par'][1], seed_entropy=MASTER, spawn_key=f'({s["sid"]}, block)',
                       generator='PCG64', blocks=cfg.mc_blocks, **s.get('group', {})) for s in sc]
                 ).to_csv(cg.OUT / 'cluster_mc_scenarios.csv', index=False, lineterminator='\n', float_format='%.17g')
    t = time.time()
    hists, secs = _run(pool, sc, 0, cfg.mc_blocks)
    log(f'MC main run: {len(sc)} scenarios, {secs / 3600:.2f} core-hours of draws, {time.time() - t:.0f}s wall')
    rows = []
    for s in sc:
        rows += _compare(s, hists[s['sid']], s['R'], 0)
    failed = sorted({r['scenario'] for r in rows if not r['passed']})
    if failed:
        log(f'MC: scenarios with a comparison beyond 4 SE: {failed}; repeating with 4 R and independent streams')
        rs = [s for s in sc if s['sid'] in failed]
        h2, secs2 = _run(pool, rs, 1, cfg.mc_blocks, mult=4)
        secs += secs2
        for s in rs:
            rows += _compare(s, h2[s['sid']], 4 * s['R'], 1)
    M = pd.DataFrame(rows)
    np.savez_compressed(cg.STORE / 'mc_hist.npz', **{f's{k}': v for k, v in hists.items()})
    with_prov(M).to_csv(cg.OUT / 'cluster_mc.csv', index=False, lineterminator='\n', float_format='%.17g')
    main = M[M.run == 'main']
    put_check('V8', dict(passed=bool(main.passed.all()), comparisons=len(main), scenarios=len(sc),
                         exceed_4se=int((~main.passed).sum()), max_abs_z=float(main.z.abs().replace(math.inf, np.nan).max()),
                         infinite_z=int(np.isinf(main.z).sum()), repeated_scenarios=failed,
                         repeat_exceed_4se=int((~M[M.run != 'main'].passed).sum()) if failed else 0,
                         replicates_total=int(sum(s['R'] for s in sc)),
                         exact_all_converged=bool(all(s['exact_converged'] for s in sc)),
                         seed=dict(entropy=MASTER, spawn_key='(scenario, block)', repeat_spawn_key='(1000 + scenario, block)',
                                   generator='PCG64', blocks=cfg.mc_blocks)))
    # the measured CPU time of the draws goes to the log only (a rerun cannot reproduce it, so no output records it)
    log(f'MC draws in total: {secs / 3600:.2f} core-hours of CPU time')
    log('V8', dict(comparisons=len(main), exceed=int((~main.passed).sum()), max_abs_z=float(main.z.abs().max())))
