"""Exact distribution of the number of readings above U when isolates come in clusters.

Building blocks of the clustered-sampling study (run by cluster_exact.py): per-cluster pmfs of the
two cluster models, their convolution with an a priori relative error bound, the tail sums that give
the error probabilities, and an extended-precision path used when a verification gate fails.

Model 1 (beta-binomial): cluster probability Beta(a, b), a = theta (1 - rho) / rho,
b = (1 - theta) (1 - rho) / rho. The cluster pmf is computed with mpmath at 50 significant digits
and rounded once to float64 (entries below 1e-300 are flushed to 0).

Model 2 (logit-normal): cluster probability expit(mu + sigma Z), Z standard normal, with (mu, sigma)
solved from E[pi] = theta and Var[pi] = rho theta (1 - theta). The cluster pmf is the trapezoid rule
in z on [-ZMAX, ZMAX] with nested node doubling; the truncation changes any probability by at most
2 Phi(-ZMAX) (3.2e-44 for ZMAX = 14).

Convolution is direct (numpy.convolve, never FFT). All addends are non-negative, so an output entry
that is a sum of L products of inputs with relative errors e1 and e2 has relative error at most
(1 + e1)(1 + e2)(1 + gamma_L) - 1 with gamma_L = L u / (1 - L u), u = 2^-53, in any summation order.
The bound is carried through every step of the convolution tree.

Not run directly; imported by the other cluster_* scripts (run from the folder that contains work/ and data/).
"""
import math

import mpmath as mp
import numpy as np
from scipy.special import expit
from scipy.stats import binom

U = 2.0 ** -53            # unit roundoff of float64
FLUSH = 1e-300            # cluster pmf entries below this are set to 0
ZMAX = 14.0               # integration range of the logit-normal cluster effect
N_START = 512             # first trapezoid resolution (intervals)
N_CAP = 2 ** 18           # largest resolution tried
CONV_TOL = 1e-12          # relative change that counts as converged
ENTRY_FLOOR = 1e-30       # pmf entries below this are not part of the convergence criterion
MP_DPS = 50               # digits for the beta-binomial cluster pmf


def gamma_n(L):
    """Higham's gamma_L = L u / (1 - L u)."""
    return L * U / (1.0 - L * U)


# ---------------------------------------------------------------- model 1: beta-binomial
def betabin_mp(m, theta, rho, dps=MP_DPS):
    """Beta-binomial pmf of one cluster of m isolates as a list of mpf (exact binary values of theta, rho)."""
    with mp.workdps(dps + 10):
        th, r = mp.mpf(theta), mp.mpf(rho)
        s = (1 - r) / r
        a, b = th * s, (1 - th) * s
        p = mp.exp(mp.loggamma(b + m) - mp.loggamma(b) - mp.loggamma(a + b + m) + mp.loggamma(a + b))
        out = [p]
        for x in range(m):
            p = p * (m - x) / (x + 1) * (a + x) / (b + m - x - 1)
            out.append(p)
    return out


def betabin_mp_closed(m, theta, rho, dps=MP_DPS):
    """Same pmf from the closed rising-factorial form C(m, x) (a)_x (b)_(m-x) / (a + b)_m (independent of the recurrence)."""
    with mp.workdps(dps + 10):
        th, r = mp.mpf(theta), mp.mpf(rho)
        s = (1 - r) / r
        a, b = th * s, (1 - th) * s
        den = mp.rf(a + b, m)
        return [mp.binomial(m, x) * mp.rf(a, x) * mp.rf(b, m - x) / den for x in range(m + 1)]


def to_float(vals):
    """Round mpf values once to float64; flush entries below FLUSH."""
    out = np.array([float(v) for v in vals], dtype=float)
    out[out < FLUSH] = 0.0
    return out


def betabin_pmf(m, theta, rho):
    """Model 1 cluster pmf in float64 and the relative error bound of its entries (one rounding)."""
    return to_float(betabin_mp(m, theta, rho)), U


# ---------------------------------------------------------------- model 2: logit-normal
def _trap_nodes(N):
    z = np.linspace(-ZMAX, ZMAX, N + 1)
    h = 2 * ZMAX / N
    w = np.full(N + 1, h)
    w[0] = w[-1] = h / 2
    return z, w * np.exp(-0.5 * z * z) / math.sqrt(2 * math.pi)


_MOM_N = 2 ** 13


def _moments(mu, sigma, theta, N=_MOM_N):
    z, w = _trap_nodes(N)
    pi = expit(mu + sigma * z)
    return float(np.sum(w * pi)), float(np.sum(w * (pi - theta) ** 2))


def _mu_for(sigma, theta, N=_MOM_N):
    from scipy.optimize import brentq
    lo, hi = math.log(theta / (1 - theta)) - 40 * sigma - 5, math.log(theta / (1 - theta)) + 5
    return brentq(lambda mu: _moments(mu, sigma, theta, N)[0] - theta, lo, hi, xtol=1e-15, rtol=1e-15, maxiter=500)


def logitnormal_params(theta, rho):
    """(mu, sigma) with E[expit(mu + sigma Z)] = theta and Var = rho theta (1 - theta); both moments asserted to 1e-12."""
    from scipy.optimize import brentq
    target = rho * theta * (1 - theta)

    def g(s):
        mu = _mu_for(s, theta)
        return _moments(mu, s, theta)[1] / target - 1

    lo, hi = 1e-6, 1.0
    while g(hi) < 0:
        lo, hi = hi, hi * 2
        if hi > 200:
            raise ArithmeticError('no sigma found')
    sigma = brentq(g, lo, hi, xtol=1e-15, rtol=1e-15, maxiter=500)
    mu = _mu_for(sigma, theta)
    # independent check with a finer rule
    m1, v = _moments(mu, sigma, theta, N=2 ** 15)
    e1, e2 = abs(m1 / theta - 1), abs(v / target - 1)
    if not (e1 <= 1e-12 and e2 <= 1e-12):
        raise ArithmeticError(f'logit-normal moments not matched: {e1:.2e} {e2:.2e} (theta={theta}, rho={rho})')
    return mu, sigma, e1, e2


class LogitNormalCluster:
    """Trapezoid approximation of the logit-normal cluster pmf with nested node doubling (nodes are reused)."""

    def __init__(self, m, mu, sigma, chunk_elems=2 ** 22):
        self.m, self.mu, self.sigma = m, mu, sigma
        self.x = np.arange(m + 1)
        self.N = 0
        self.acc = np.zeros(m + 1)        # sum over nodes of c_j phi(z_j) binom(x; m, pi_j), c_j = 1 or 1/2 at the ends
        self.chunk = max(1, chunk_elems // (m + 1))

    def _add(self, z, c):
        out = np.zeros(self.m + 1)
        for i in range(0, len(z), self.chunk):
            zz, cc = z[i:i + self.chunk], c[i:i + self.chunk]
            pi = expit(self.mu + self.sigma * zz)
            f = binom.pmf(self.x[:, None], self.m, pi[None, :]) * (cc * np.exp(-0.5 * zz * zz))[None, :]
            out += f.sum(axis=1)       # pairwise summation along the contiguous node axis
        return out

    def refine(self):
        """Go to the next resolution (N_START first, then doubling); return the pmf at the new resolution."""
        if self.N == 0:
            N = N_START
            z = np.linspace(-ZMAX, ZMAX, N + 1)
            c = np.ones(N + 1)
            c[0] = c[-1] = 0.5
            self.acc = self._add(z, c)
        else:
            N = 2 * self.N
            h = 2 * ZMAX / N
            z = -ZMAX + h * np.arange(1, N, 2)
            self.acc = self.acc + self._add(z, np.ones(len(z)))
        self.N = N
        return self.pmf()

    def pmf(self):
        h = 2 * ZMAX / self.N
        out = self.acc * (h / math.sqrt(2 * math.pi))
        out[out < FLUSH] = 0.0
        return out


def logitnormal_mp(m, mu, sigma, dps=30):
    """Independent model 2 cluster pmf: mpmath tanh-sinh quadrature of each entry (with mpmath-solved mu, sigma)."""
    with mp.workdps(dps):
        mu, sigma = mp.mpf(mu), mp.mpf(sigma)
        out = []
        pts = [-ZMAX, -8, -5, -3, -1.5, 0, 1.5, 3, 5, 8, ZMAX]
        for x in range(m + 1):
            c = mp.binomial(m, x)

            def f(z, x=x, c=c):
                e = mu + sigma * z
                lp = -mp.log1p(mp.exp(-e))
                lq = -mp.log1p(mp.exp(e))
                return c * mp.exp(x * lp + (m - x) * lq - z * z / 2) / mp.sqrt(2 * mp.pi)
            out.append(mp.quad(f, pts, maxdegree=10))
    return out


def logitnormal_params_mp(theta, rho, dps=30):
    """mpmath solution of the two moment equations (independent of the float64 solver)."""
    with mp.workdps(dps):
        th, r = mp.mpf(theta), mp.mpf(rho)
        target = r * th * (1 - th)
        pts = [-ZMAX, -8, -4, -2, 0, 2, 4, 8, ZMAX]

        def mom(mu, s):
            m1 = mp.quad(lambda z: mp.exp(-z * z / 2) / (1 + mp.exp(-(mu + s * z))), pts) / mp.sqrt(2 * mp.pi)
            v = mp.quad(lambda z: mp.exp(-z * z / 2) * (1 / (1 + mp.exp(-(mu + s * z))) - th) ** 2, pts) / mp.sqrt(2 * mp.pi)
            return m1, v

        mu0, s0 = logitnormal_params(theta, rho)[:2]
        sol = mp.findroot(lambda mu, s: [mom(mu, s)[0] - th, mom(mu, s)[1] - target], (mp.mpf(mu0), mp.mpf(s0)), tol=mp.mpf(10) ** (-2 * dps + 10))
        return sol[0], sol[1]


# ---------------------------------------------------------------- convolution with error bound
def conv(p, ep, q, eq):
    """Direct convolution of two non-negative vectors and the relative error bound of the result."""
    r = np.convolve(p, q)
    L = min(len(p), len(q))
    return r, (1 + ep) * (1 + eq) * (1 + gamma_n(L)) - 1


def power(p, e, k):
    """k-fold convolution by binary exponentiation (square and multiply), with error bound."""
    res = None
    base = (p, e)
    while k:
        if k & 1:
            res = base if res is None else conv(res[0], res[1], base[0], base[1])
        k >>= 1
        if k:
            base = conv(base[0], base[1], base[0], base[1])
    return res


def total_pmf(cluster_pmfs, sizes):
    """Total pmf for clusters of the given sizes: equal sizes grouped and exponentiated, groups convolved smallest first.

    cluster_pmfs: dict size -> (pmf, relative error bound of its entries).
    """
    vals, counts = np.unique(np.asarray(sizes, dtype=int), return_counts=True)
    parts = sorted((power(cluster_pmfs[int(v)][0], cluster_pmfs[int(v)][1], int(c)) for v, c in zip(vals, counts)),
                   key=lambda t: len(t[0]))
    res = parts[0]
    for q in parts[1:]:
        res = conv(res[0], res[1], q[0], q[1])
    return res


def sequential_pmf(cluster_pmfs, sizes):
    """Total pmf by k - 1 successive convolutions in the given order (check of the squaring chain)."""
    sizes = list(sizes)
    res = cluster_pmfs[sizes[0]]
    for s in sizes[1:]:
        res = conv(res[0], res[1], cluster_pmfs[s][0], cluster_pmfs[s][1])
    return res


def tails(pmf, W, B):
    """(false-within, false-above) = (P(X <= W), P(X >= B)) as compensated sums of non-negative entries."""
    n = len(pmf) - 1
    ew = math.fsum(pmf[:W + 1]) if W >= 0 else 0.0
    ea = math.fsum(pmf[B:]) if B <= n else 0.0
    return ew, ea


def moments(pmf):
    """Sum, mean and variance of a pmf (compensated sums; variance about the computed mean)."""
    x = np.arange(len(pmf), dtype=float)
    s = math.fsum(pmf)
    mean = math.fsum(x * pmf)
    var = math.fsum((x - mean) ** 2 * pmf)
    return s, mean, var


# ---------------------------------------------------------------- extended precision path
def longdouble_ok():
    return np.finfo(np.longdouble).nmant >= 63


def to_ext(vals):
    """mpf list -> extended-precision array (numpy.longdouble when it is 80-bit, otherwise mpf objects)."""
    if longdouble_ok():
        out = []
        for v in vals:
            hi = float(v)                  # leading double, then the remainder: hi + lo carries about 106 bits
            lo = float(v - hi)
            out.append(np.longdouble(hi) + np.longdouble(lo))
        return np.array(out, dtype=np.longdouble)
    return np.array(list(vals), dtype=object)


def total_pmf_ext(cluster_ext, sizes):
    """Total pmf in extended precision (squaring chain as in total_pmf, no error bound)."""
    def pw(p, k):
        res, base = None, p
        while k:
            if k & 1:
                res = base if res is None else np.convolve(res, base)
            k >>= 1
            if k:
                base = np.convolve(base, base)
        return res
    vals, counts = np.unique(np.asarray(sizes, dtype=int), return_counts=True)
    parts = sorted((pw(cluster_ext[int(v)], int(c)) for v, c in zip(vals, counts)), key=len)
    res = parts[0]
    for q in parts[1:]:
        res = np.convolve(res, q)
    return res


def ext_sum(a):
    if a.dtype == object:
        return mp.fsum(a) if len(a) else mp.mpf(0)
    return np.sum(a, dtype=np.longdouble)


def tails_ext(pmf, W, B):
    n = len(pmf) - 1
    ew = ext_sum(pmf[:W + 1]) if W >= 0 else 0
    ea = ext_sum(pmf[B:]) if B <= n else 0
    return float(ew), float(ea)


def logitnormal_mp_nodes(m, mu, sigma, N, dps=30):
    """Model 2 cluster pmf at the trapezoid nodes of resolution N, evaluated in mpmath (extended-precision path)."""
    with mp.workdps(dps):
        mu, sigma = mp.mpf(mu), mp.mpf(sigma)
        h = mp.mpf(2 * ZMAX) / N
        acc = [mp.mpf(0)] * (m + 1)
        cs = [mp.binomial(m, x) for x in range(m + 1)]
        for j in range(N + 1):
            z = -ZMAX + h * j
            wj = (mp.mpf(1) / 2 if j in (0, N) else 1) * mp.exp(-z * z / 2)
            e = mu + sigma * z
            lp, lq = -mp.log1p(mp.exp(-e)), -mp.log1p(mp.exp(e))
            for x in range(m + 1):
                acc[x] += wj * cs[x] * mp.exp(x * lp + (m - x) * lq)
        f = h / mp.sqrt(2 * mp.pi)
        return [a * f for a in acc]
