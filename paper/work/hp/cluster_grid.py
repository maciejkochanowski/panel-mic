"""Grids, rule variants, Panel-MIC thresholds and the exact evaluation of one set of cluster structures.

Shared by cluster_exact.py, cluster_mc.py and cluster_remedy.py. The decision thresholds W and B are
always obtained from Panel-MIC (panel_mic.wording._W and _B_at); nothing of the rule is re-implemented here.
The study evaluates the design-effect rule before the R4b correction: n and the counts divided by the same D on both
sides, that is B = _B_at(n, p, alpha, D). Since Panel-MIC 3.0.0 implements R4b, its rule uses
_B(n, p, alpha, D) = _B_at(n, p, alpha, 1 + 1.2 (D - 1)); _B_at keeps every stored threshold of the study reproducible.
The 3.0.0 wheel before the correction (the wheel of the earlier Helios run of the study) has no _B_at: there the
same function is called _B (b_at()).

Extended precision: a float64 total pmf whose sum misses 1 by more than EXT_TRIGGER is recomputed in extended precision
(section 5.1 point 4 of the study design), and every error stored for that scenario comes from the extended-precision
pmf. evaluate_set applies the trigger itself, so every study path gets it; stored_tails applies it to the float64
pmfs kept in ./cluster_store (read by the remedy stages), with the same criterion, so that a scenario's errors in all
outputs come from one pmf.
Not run directly; run cluster_exact.py from the folder that contains work/ and data/.
"""
import hashlib
import math
import os
import platform
import sys
from pathlib import Path

import mpmath as mp
import numpy as np
import pandas as pd
import scipy

import cluster_pmf as cp

OUT = Path('./work/hp/out')
STORE = Path('./cluster_store')
KEYS = ['PLATE', 'drug', 'taxon', 'SOURCE', 'YEAR']

K_GRID = [1, 2, 3, 4, 5, 6, 8, 10, 15, 20, 30, 50, 100, 200, 500, 1000, 2000, 5000, 10000]
M_GRID = [1, 2, 3, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000]
RHO_GRID = [0.001, 0.005, 0.01, 0.02, 0.031, 0.033, 0.05, 0.1, 0.2]
RHO_NARMS = [0.031, 0.033]
P_GRID = [0.9, 0.95, 0.99]
ALPHAS = [0.025, 0.05]
VARIANTS = ['true', 'one', 'fixed165', 'half']
RATIO_TOL = 1e-9          # an error exceeds alpha when error / alpha > 1 + RATIO_TOL
# A float64 pmf whose sum is off by more than this is recomputed in extended precision. The V1 gate is 1e-12; the ten
# times stricter trigger also recomputes the scenarios (clusters of 1 to 20 isolates, hundreds to thousands of
# clusters) whose tails would otherwise miss the V3 tolerance of 1e-12 by a hair (first full run).
EXT_TRIGGER = 1e-13


def equal_pairs(nmax=10000):
    return [(k, m) for m in M_GRID for k in K_GRID if 10 <= k * m <= nmax]


def eps(p):
    from panel_mic.integrated import epsilon
    return epsilon(p)


def variant_d(m_tilde, rho, with_est=False):
    """D passed to the thresholds for each rule variant (unclipped)."""
    d = {'true': 1 + (m_tilde - 1) * rho, 'one': 1.0, 'fixed165': 1.65, 'half': 1 + (m_tilde - 1) * rho / 2}
    if with_est:
        d['est031'] = 1 + (m_tilde - 1) * 0.031
    return d


def b_at():
    """Panel-MIC's 'above' threshold with n and A divided by the design effect it is given: wording._B_at of Panel-MIC
    3.0.0 with the R4b correction; in the 3.0.0 wheel before the correction (the wheel of the earlier Helios run) the
    same function is wording._B, which became the corrected rule only when _B_at was introduced."""
    from panel_mic import wording
    return getattr(wording, '_B_at', None) or wording._B


def thresholds(n, p, alpha, d):
    """(W, B) from Panel-MIC for n isolates, level p, per-tail error alpha and design effect d, with n and the counts
    divided by d on both sides (the rule evaluated by the study; B from _B_at, not from the R4b-corrected _B)."""
    from panel_mic.wording import _W
    return int(_W(int(n), float(p), float(alpha), float(d))), int(b_at()(int(n), float(p), float(alpha), float(d)))


def write_csv_gz(frames, path, **kw):
    """Write a DataFrame (or an iterable of DataFrames with the same columns, one header) as a gzip-compressed CSV with a
    fixed gzip header (mtime 0, no file name) and LF line ends: the same rows give the same bytes on every run."""
    import gzip
    import io
    if isinstance(frames, pd.DataFrame):
        frames = [frames]
    with open(path, 'wb') as raw, gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0) as gz, \
            io.TextIOWrapper(gz, encoding='utf-8', newline='') as fh:
        for i, df in enumerate(frames):
            df.to_csv(fh, index=False, header=(i == 0), lineterminator='\n', **kw)


def tie_key(structure, *rest):
    """Order used to name one scenario among exactly equal largest values: equal-cluster structures (smallest k, then
    smallest m) before NARMS groups (smallest group id), then the remaining fields in the order given."""
    s = str(structure)
    if s.startswith('g'):
        head = (1, int(s[1:]), 0)
    else:
        k, m = s.split('_m')
        head = (0, int(k[1:]), int(m))
    return head + tuple(rest)


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def provenance(wheel=None):
    import panel_mic
    wheel = wheel or os.environ.get('PM_WHEEL', './panel_mic-3.1.2-py3-none-any.whl')
    return dict(panel_mic=panel_mic.__version__, wheel=os.path.basename(wheel),
                wheel_sha256=sha256(wheel),                      # the wheel given by --wheel is required
                python=sys.version.split()[0], numpy=np.__version__, scipy=scipy.__version__,
                pandas=pd.__version__, mpmath=mp.__version__, platform=platform.platform(),
                longdouble_mantissa_bits=int(np.finfo(np.longdouble).nmant))


def narms_structures(parquet='./data/narms_clean.parquet'):
    """Cluster sizes (isolate readings per state) for each (PLATE, drug, taxon, SOURCE, YEAR) group."""
    df = pd.read_parquet(parquet, columns=KEYS + ['STATE'])
    st = df.groupby(KEYS + ['STATE']).size()
    rows = []
    for key, s in st.groupby(level=list(range(len(KEYS)))):
        ni = np.sort(s.to_numpy())
        nf = ni.astype(float)
        n = int(ni.sum())
        rows.append(dict(zip(KEYS, key), n=n, k=len(ni), m_tilde=float((nf ** 2).sum() / nf.sum()),
                         sizes=';'.join(str(int(v)) for v in ni)))
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- cluster pmf provider
class Provider:
    """Cluster pmfs keyed by (model, size, theta, rho); model 2 keeps every resolution reached (deterministic)."""

    def __init__(self):
        self.m1 = {}
        self.m2 = {}
        self.par = {}

    def params(self, theta, rho):
        key = (theta, rho)
        if key not in self.par:
            self.par[key] = cp.logitnormal_params(theta, rho)
        return self.par[key]

    def model1(self, size, theta, rho):
        key = (size, theta, rho)
        if key not in self.m1:
            self.m1[key] = cp.betabin_pmf(size, theta, rho)
        return self.m1[key]

    def model2(self, size, theta, rho, level):
        """Level 0 is N_START intervals, level j is N_START 2^j."""
        key = (size, theta, rho)
        if key not in self.m2:
            mu, sigma = self.params(theta, rho)[:2]
            self.m2[key] = (cp.LogitNormalCluster(size, mu, sigma), [])
        obj, levels = self.m2[key]
        while len(levels) <= level:
            levels.append(obj.refine())
        return levels[level], 0.0

    def drop(self):
        self.m1.clear()
        self.m2.clear()


def _change(new, old, floor):
    """Largest relative change of the entries of old above floor (and of new above floor)."""
    mask = (old > floor) | (new > floor)
    if not mask.any():
        return 0.0
    return float(np.max(np.abs(new[mask] - old[mask]) / np.maximum(np.abs(old[mask]), floor)))


def evaluate_set(model, theta, rho, structures, thr, provider, keep=False, ext=True):
    """Exact errors for several cluster structures that share model, theta and rho.

    structures: list of size lists; thr: list (per structure) of lists of (W, B).
    Model 2 is refined jointly until every cluster pmf entry above 1e-30 and every tail probability
    changes by less than 1e-12 (relative) at a doubling of the trapezoid nodes.
    Returns per structure a dict with tails, sum (of the float64 pmf), moments (of the float64 pmf), bound, nodes,
    change, converged, ext, sum_dev and ext_sum_dev (and the float64 pmf if keep). With ext (the default, used by every
    study output) a structure whose float64 pmf sums to 1 only within more than EXT_TRIGGER is recomputed in extended
    precision: its tails then come from the extended-precision pmf, ext is True, ext_sum_dev is that pmf's sum - 1 and
    sum_dev (the deviation of the pmf the tails come from) equals ext_sum_dev; otherwise sum_dev = sum - 1.
    ext=False keeps the float64 chain throughout (gates that test the float64 chain itself: V3(b), V5, self-test).
    """
    sizes_all = sorted({int(s) for st in structures for s in st})

    def run(get):
        pmfs = {s: get(s) for s in sizes_all}
        tots, tl = [], []
        for st, tt in zip(structures, thr):
            tot, eb = cp.total_pmf(pmfs, st)
            tots.append((tot, eb))
            tl.append([cp.tails(tot, W, B) for W, B in tt])
        return pmfs, tots, tl

    nodes, change, conv = 0, float('nan'), True
    if model == 1:
        pmfs, tots, tl = run(lambda s: provider.model1(s, theta, rho))
    else:
        level, prev = 0, None
        while True:
            pmfs, tots, tl = run(lambda s: provider.model2(s, theta, rho, level))
            ent = np.concatenate([pmfs[s][0] for s in sizes_all])
            tv = np.array([v for t in tl for pair in t for v in pair], dtype=float)
            if prev is not None:
                change = max(_change(ent, prev[0], cp.ENTRY_FLOOR), _change(tv, prev[1], cp.ENTRY_FLOOR))
                if change < cp.CONV_TOL:
                    break
            if cp.N_START * 2 ** level >= cp.N_CAP:
                conv = False
                break
            prev = (ent, tv)
            level += 1
        nodes = cp.N_START * 2 ** level
    out = []
    for st, tt, (tot, eb), t in zip(structures, thr, tots, tl):
        s, mean, var = cp.moments(tot)
        rec = dict(tails=t, sum=s, mean=mean, var=var, bound=eb, nodes=nodes, change=change, converged=conv, ext=False,
                   sum_dev=s - 1, ext_sum_dev=float('nan'))
        if ext and abs(s - 1) > EXT_TRIGGER:
            rec['tails'], rec['ext_sum_dev'] = ext_recompute(model, theta, rho, st, tt, nodes, provider)
            rec['ext'], rec['sum_dev'] = True, rec['ext_sum_dev']
        if keep:
            rec['pmf'] = tot
        out.append(rec)
    return out


def triggered(pmf):
    """True when a stored float64 total pmf is one the grid stage recomputed in extended precision (same criterion)."""
    return abs(math.fsum(pmf) - 1) > EXT_TRIGGER


def stored_tails(model, theta, rho, sizes, pmf, tt, nodes, provider):
    """Tails (P(X <= W), P(X >= B)) for every (W, B) in tt from a float64 total pmf kept in ./cluster_store.

    The trigger of evaluate_set is applied with the same criterion (fsum of the stored float64 pmf, which is the pmf the
    grid stage summed): when the sum misses 1 by more than EXT_TRIGGER the scenario is recomputed in extended precision
    exactly as in the grid stage (same cluster pmfs, trapezoid nodes and convolution), so that the errors of a scenario
    in every output come from the same extended-precision pmf. nodes: the converged trapezoid resolution (model 2).
    Returns (tails, ext).
    """
    if triggered(pmf):
        if model == 2 and not nodes:
            raise ValueError('a model-2 scenario needs its trapezoid resolution for the extended-precision recomputation')
        return ext_recompute(model, theta, rho, sizes, tt, nodes, provider)[0], True
    return [cp.tails(pmf, W, B) for W, B in tt], False


def ext_recompute(model, theta, rho, sizes, tt, nodes, provider):
    """Extended-precision recomputation of one structure (used when abs(sum - 1) > EXT_TRIGGER in float64).

    Cluster pmfs in mpmath (model 2: the same trapezoid nodes, every term in 30 digits), then the convolution
    in numpy.longdouble when it is the 80-bit format, otherwise in mpmath objects at 30 digits."""
    uniq = sorted({int(s) for s in sizes})
    cl = {}
    with mp.workdps(30):
        for s in uniq:
            if model == 1:
                cl[s] = cp.to_ext(cp.betabin_mp(s, theta, rho))
            else:
                mu, sigma = provider.params(theta, rho)[:2]
                cl[s] = cp.to_ext(cp.logitnormal_mp_nodes(s, mu, sigma, nodes))
        tot = cp.total_pmf_ext(cl, sizes)
        s = cp.ext_sum(tot)
        return [cp.tails_ext(tot, W, B) for W, B in tt], float(s - 1)


def closed_moments(n, m_tilde, theta, rho):
    """E[X] = n theta and Var[X] = n theta (1 - theta) (1 + (m_tilde - 1) rho), in 40-digit arithmetic."""
    with mp.workdps(40):
        th, r = mp.mpf(theta), mp.mpf(rho)
        return mp.mpf(n) * th, mp.mpf(n) * th * (1 - th) * (1 + (mp.mpf(m_tilde) - 1) * r)


def rel(a, b):
    a, b = float(a), float(b)
    if a == b:
        return 0.0
    return abs(a - b) / abs(b) if b != 0 else math.inf
