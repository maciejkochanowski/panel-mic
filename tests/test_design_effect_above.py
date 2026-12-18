"""Design effect D > 1: the 'above' side uses D_above = 1 + 1.2 (D - 1), the 'within' side keeps D.

Oracles: direct linear scans with scipy.special.betainc over every count (the package bisects), Clopper-Pearson
limits from scipy.stats.beta quantiles, the calculator page's own rule script run in Node, and literal reference
values of the validation run."""
import json
import math
import random
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from scipy.special import betainc
from scipy.stats import beta

from panel_mic import Reference, report, wording
from panel_mic.errors import ValidationError
from panel_mic.wording import _B, _B_at, _W, above_design_effect, decide, words

ROOT = Path(__file__).resolve().parents[1]
PAIRS = [(p, a) for p in (.9, .95, .99) for a in (.025, .05)]
DS = (1.2, 1.65, 2, 3.69, 7.5, 25, 100)


def scan_above(n, p, alpha, da):
    """Smallest a in 1..n with I_{1-p}(a/da, (n-a)/da + 1) < alpha (n + 1 if none), by evaluating every a; also
    whether the predicate, once true, stays true."""
    a = np.arange(1, n + 1, dtype=float)
    hit = betainc(a / da, (n - a) / da + 1, 1 - p) < alpha
    first = int(np.argmax(hit)) + 1 if hit.any() else n + 1
    return first, bool(np.all(hit[first - 1:])) if hit.any() else True


def scan_within(n, p, alpha, d):
    """Largest c < n with I_{1-p}(c/d + 1, (n-c)/d) >= 1 - alpha (-1 if none), by evaluating every c."""
    c = np.arange(0, n, dtype=float)
    ok = betainc(c / d + 1, (n - c) / d, 1 - p) >= 1 - alpha
    return int(np.nonzero(ok)[0][-1]) if ok.any() else -1


REFERENCE = {  # p = 0.9, alpha = 0.025: (n, D) -> (W, B without the correction, B with it)
    (60, 1.65): (0, 14, 14), (60, 3.69): (-1, 18, 19), (60, 7.5): (-1, 25, 27), (60, 100): (-1, 61, 61),
    (161, 1.65): (6, 28, 28), (161, 3.69): (1, 34, 35), (161, 7.5): (-1, 43, 46), (161, 100): (-1, 161, 162),
    (300, 1.65): (16, 45, 46), (300, 3.69): (10, 53, 55), (300, 7.5): (1, 65, 68), (300, 100): (-1, 205, 228),
    (1000, 1.65): (75, 126, 127), (1000, 3.69): (63, 139, 142), (1000, 7.5): (48, 158, 163), (1000, 100): (-1, 364, 396),
    (5000, 1.65): (446, 555, 558), (5000, 3.69): (419, 584, 590), (5000, 7.5): (385, 621, 631), (5000, 100): (80, 998, 1053),
}


def test_above_design_effect_formula():
    assert wording.ABOVE_SLOPE == 1.2
    assert above_design_effect(1) == 1.0 and above_design_effect(1.0) == 1.0
    for d in (1.2, 1.65, 2, 3.69, 7.5, 25, 100):
        assert above_design_effect(d) == 1.0 + 1.2 * (d - 1.0)
    assert above_design_effect(2) == 2.2 and above_design_effect(100) == 119.8


@pytest.mark.parametrize('d', DS)
def test_above_threshold_is_beta_at_d_above(d):
    """B for D > 1 is the smallest count whose 'above' test holds at D_above (direct scan over every count; the
    predicate is monotone in the count)."""
    da = 1.0 + 1.2 * (d - 1.0)
    ns = [1, 2, 3, 20, 60, 161, 300, 1000] + ([5000] if d in (1.65, 100) else [])
    for p, alpha in PAIRS:
        for n in ns:
            b, monotone = scan_above(n, p, alpha, da)
            assert monotone, (n, p, alpha, d)
            assert _B(n, p, alpha, d) == b, (n, p, alpha, d)


@pytest.mark.parametrize('d', DS)
def test_within_threshold_unchanged_by_the_correction(d):
    """W for D > 1 still uses D itself (direct scan over every count)."""
    for p, alpha in PAIRS:
        for n in (1, 2, 3, 20, 60, 161, 300, 1000):
            assert _W(n, p, alpha, d) == scan_within(n, p, alpha, d), (n, p, alpha, d)


def test_reference_values():
    for (n, d), (w, b_plain, b_corrected) in REFERENCE.items():
        assert (_W(n, .9, .025, d), _B_at(n, .9, .025, d), _B(n, .9, .025, d)) == (w, b_plain, b_corrected), (n, d)


def _cp_above(n, p, alpha):
    """Smallest A whose Clopper-Pearson lower limit exceeds 1 - p (n + 1 if none), by bisection on beta quantiles."""
    lo_limit = lambda x: 0. if x == 0 else beta.ppf(alpha, x, n - x + 1)
    s, t = 0, n + 1
    while s < t:
        k = (s + t) // 2
        if lo_limit(k) > 1 - p:
            t = k
        else:
            s = k + 1
    return s


def _cp_above_every_n(nmax, p, alpha):
    """_cp_above for every n from 1 to nmax at once: the same bisection on the same beta quantiles, run on arrays."""
    n = np.arange(1, nmax + 1)
    s, t = np.zeros(nmax, dtype=int), n + 1
    while np.any(s < t):
        active = s < t
        k = (s + t) // 2
        x = np.where(active & (k > 0), k, 1)          # placeholders where the limit is not needed
        limit = np.where(k == 0, 0., beta.ppf(alpha, x, n - x + 1))
        above = limit > 1 - p
        t = np.where(active & above, k, t)
        s = np.where(active & ~above, k + 1, s)
    return s


@pytest.mark.parametrize('p,alpha', PAIRS)
def test_d_equal_one_is_exact_and_continuous(p, alpha):
    """D = 1 is the exact rule (Clopper-Pearson by beta quantiles), and D = 1 + 1e-9 gives the same B for every n up
    to 1,000: the correction is continuous at D = 1 (no n here has a tail probability within 1e-9 of alpha)."""
    oracle = _cp_above_every_n(1000, p, alpha)
    assert [int(oracle[n - 1]) for n in (1, 36, 161, 1000)] == [_cp_above(n, p, alpha) for n in (1, 36, 161, 1000)]
    differ = []
    for n in range(1, 1001):
        b = _B(n, p, alpha, 1)
        assert b == oracle[n - 1], (n, p, alpha)
        if _B(n, p, alpha, 1 + 1e-9) != b:
            differ.append(n)
    assert differ == []


def test_decision_regions_and_no_reversal():
    """decide agrees with W and B; W < B whenever both exist; and as D grows a decision never turns into the
    opposite one and an unresolved result never becomes a decision."""
    order = (1.65, 3.69, 7.5, 100)
    rng = random.Random(20261207)
    cases = []
    for n in sorted({1, 2, 5, 20, 36, 60, 120, 161, 300} | {rng.randint(1, 300) for _ in range(20)}):
        for a in range(n + 1):
            cases.append((n, a, 0))
            if a < n:
                cases.append((n, a, rng.randint(1, n - a)))
    for n, a, m in cases:
        previous = None
        for d in order:
            w, b = _W(n, .9, .025, d), _B(n, .9, .025, d)
            if w >= 0 and b <= n:
                assert w < b
            expected = 'within the panel' if a + m <= w else 'above the panel' if a >= b else 'unresolved'
            decision, kind = decide(n, a, m, .9, .025, d)
            assert decision == expected, (n, a, m, d)
            if previous is not None:
                assert decision == previous or decision == 'unresolved', (n, a, m, d, previous, decision)
            previous = decision


@pytest.mark.parametrize('d', [1.65, 3.69, 7.5])
def test_report_q_bounds_agree_with_decision(d):
    """The lower limit (from A at n/D_above) exceeds 1 - p exactly when the decision is 'above'; the upper limit
    (from A + M at n/D) is at most 1 - p exactly when it is 'within'; both equal the beta quantiles."""
    da = 1.0 + 1.2 * (d - 1.0)
    rng = random.Random(int(100 * d))
    for _ in range(150):
        n = rng.choice([40, 100, 161, 400, 1000])
        a = rng.randint(0, n // 3)
        m = rng.randint(0, (n - a) // 10)
        rows = [r for r in ({'lower': None, 'upper': 1., 'count': n - a - m}, {'lower': None, 'upper': None, 'count': m},
                            {'lower': 1., 'upper': None, 'count': a}) if r['count']]
        r = report(Reference.from_intervals(rows, iid=True), .9, grid=(0.5, 1), design_effect=d)
        assert (r['A'], r['possible']) == (a, a + m)
        lo, hi = r['q_bounds']
        ne, x, na, xa = n / d, (a + m) / d, n / da, a / da
        ref_lo = 0. if xa <= 0 else beta.ppf(.025, xa, na - xa + 1)
        ref_hi = 1. if x >= ne else beta.ppf(.975, x + 1, ne - x)
        assert math.isclose(lo, ref_lo, rel_tol=1e-9, abs_tol=1e-300) and math.isclose(hi, ref_hi, rel_tol=1e-9)
        assert (lo > .1) == (r['decision'] == 'above the panel'), (n, a, m, d)
        assert (hi <= .1) == (r['decision'] == 'within the panel'), (n, a, m, d)


def test_isolates_at_share_above_uses_the_corrected_threshold():
    """n = 300 with 40 readings above U (13.3%) at D = 3.69: the next step names the fewest N such that from N on the
    same share of N would be 'above' (here every N up to 5,000 is checked, and no larger N fails). B(k) for every k up
    to 5,000 comes from stepping a count up with betainc at D_above (as the page does), not from the package."""
    n, a, p, alpha, d = 300, 40, .9, .025, 3.69
    da = 1.0 + 1.2 * (d - 1.0)
    b, vb = {}, 1
    for k in range(1, 5001):
        while vb <= k and not betainc(vb / da, (k - vb) / da + 1, 1 - p) < alpha:
            vb += 1
        b[k] = vb
    ok = lambda k: b[k] <= k and a * k // n >= b[k]
    assert ok(5000)
    first = 5000
    while first - 1 > n and ok(first - 1):
        first -= 1
    assert all(ok(k) for k in range(first, 5001)) and not ok(first - 1)
    decision, kind = decide(n, a, 0, p, alpha, d)
    assert (decision, kind) == ('unresolved', 'readings above U')
    report_, step = words(n, a, 0, p, alpha, '16 mg/L', decision, kind, None, d)
    assert step.endswith(f', and {first:,} isolates or more would show it lies above')


def test_design_effect_above_100_internal():
    """D = 100 is the largest public value; its D_above, 119.8, is internal and not range-checked."""
    assert above_design_effect(100) == 119.8
    assert _B(1000, .9, .025, 100) == 396 and _B(5000, .9, .025, 100) == 1053 and _W(5000, .9, .025, 100) == 80
    r = report(Reference((1, 2), [500, 300, 200], iid=True), .9, design_effect=100)
    assert r['design_effect'] == 100.0 and r['effective_n'] == 10.0 and r['decision'] == 'unresolved'
    with pytest.raises(ValidationError, match='^' + 'design_effect must be between 1 and 100' + '$'):
        report(Reference((1, 2), [500, 300, 200], iid=True), .9, design_effect=100.0001)


def test_b_at_is_the_uncorrected_threshold():
    """_B_at(n, p, alpha, d) divides by d itself (the rule before the correction, used by the cluster study
    scripts); at d = 1 it is the exact rule."""
    for p, alpha in PAIRS:
        for d in (1.65, 3.69, 7.5):
            for n in (1, 20, 60, 161, 300):
                assert _B_at(n, p, alpha, d) == scan_above(n, p, alpha, d)[0], (n, p, alpha, d)
        for n in (1, 2, 36, 72, 161, 368):
            assert _B_at(n, p, alpha, 1.0) == _cp_above(n, p, alpha)


def test_page_thresholds_match_the_package_for_every_n(tmp_path):
    """The calculator page (docs/index.html) computes its own thresholds for D > 1 in JavaScript; for n = 1 to 1,000,
    the six (p, alpha) pairs and seven design effects they equal _W and _B."""
    node = shutil.which('node')
    if node is None:
        pytest.skip('Node.js is required to run the page script')
    script = tmp_path / 'deff.js'
    script.write_text(
        "const fs = require('fs'), vm = require('vm');\n"
        "const html = fs.readFileSync(process.argv[2], 'utf8');\n"
        "const rule = html.match(/<script id=\"rule\">([\\s\\S]*?)<\\/script>/)[1];\n"
        "const ctx = {}; vm.createContext(ctx);\n"
        "vm.runInContext(rule + '\\nthis.table = table;', ctx);\n"
        "const out = {};\n"
        "for (const d of JSON.parse(process.argv[3])) for (const alpha of ['0.025', '0.05']) for (const p of [0.9, 0.95, 0.99]) {\n"
        "  const t = ctx.table(p, alpha, d);\n"
        "  out[p + '|' + alpha + '|' + d] = { within: Array.from(t.within).slice(1, 1001), above: Array.from(t.above).slice(1, 1001) };\n"
        "}\n"
        "process.stdout.write(JSON.stringify(out));\n", encoding='utf-8')
    run = subprocess.run([node, str(script), str(ROOT / 'docs' / 'index.html'), json.dumps(list(DS))],
                         capture_output=True, text=True, encoding='utf-8', check=True)
    tables = json.loads(run.stdout)
    assert len(tables) == 6 * len(DS)
    for key, t in tables.items():
        p, alpha, d = key.split('|')
        p, alpha, d = float(p), float(alpha), float(d)
        assert t['within'] == [_W(n, p, alpha, d) for n in range(1, 1001)], key
        assert t['above'] == [_B(n, p, alpha, d) for n in range(1, 1001)], key
