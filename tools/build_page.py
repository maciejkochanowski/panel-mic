"""Build the counting-rule calculator page (one self-contained HTML file) from Panel-MIC.

The page does no statistics of its own. For n = 1 to N_MAX, both confidence levels and the three
percentiles it stores two thresholds computed here with Panel-MIC: the largest A + M that places the
percentile within the panel and the smallest A that places it above. Each threshold is checked against
panel_mic.certify on both sides, for every n. The values of Table 2 of the article are found separately,
by stepping through the counts with certify, and the page checks its stored thresholds against them
whenever it opens. Usage: python build_page.py OUTPUT.html
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import panel_mic
from panel_mic import Reference, certify, n_zero
from panel_mic.numerics import binomial_cutoff, excess_tail_significant

N_MAX = 5000
PERCENTILES = (0.9, 0.95, 0.99)
LEVELS = (0.025, 0.05)  # error per direction: two-sided 95% and 90%
TABLE2_N = (10, 20, 30, 36, 50, 72, 85, 100, 150, 170, 200, 300, 368, 500)


def decision(n, above, p, alpha):
    """Panel-MIC verdict for n isolates of which `above` read above the threshold."""
    return certify(Reference([1.0], [n - above, above], iid=True), 1.0, p, alpha=alpha)['verdict']


def series(key):
    p, alpha = key
    eps = round(1 - p, 12)
    within, above = [], []
    for n in range(1, N_MAX + 1):
        w = binomial_cutoff(n, eps, alpha)
        w = -1 if w is None else w
        # the decision of Panel-MIC on both sides of each threshold
        if w >= 0:
            assert decision(n, w, p, alpha) == 'INSIDE', (key, n, w)
        if w + 1 <= n:
            assert decision(n, w + 1, p, alpha) != 'INSIDE', (key, n, w)
        b = next((a for a in range(max(w + 1, 0), n + 1) if excess_tail_significant(a, n, eps, alpha)), n + 1)
        if b <= n:
            assert decision(n, b, p, alpha) == 'ABOVE', (key, n, b)
        if b - 1 >= 0:
            assert decision(n, min(b - 1, n), p, alpha) != 'ABOVE', (key, n, b)
        assert w < b
        within.append(w)
        above.append(b)
    for values in (within, above):
        assert all(y - x >= 0 for x, y in zip(values, values[1:]))
    n0 = n_zero(p, alpha)
    assert n0 == next(n for n, w in enumerate(within, 1) if w >= 0)

    def steps(values):
        out = []
        for n in range(2, N_MAX + 1):
            out += [n] * (values[n - 1] - values[n - 2])
        return out
    return f'{p}|{alpha}', dict(n0=n0, w_start=within[0], w_steps=steps(within), b_start=above[0], b_steps=steps(above))


def table2():
    """Table 2 of the article (two-sided 95%), found by stepping through the counts with certify."""
    out = {}
    for p in PERCENTILES:
        rows = []
        for n in TABLE2_N:
            w = -1
            while w + 1 <= n and decision(n, w + 1, p, 0.025) == 'INSIDE':
                w += 1
            b = 0
            while b <= n and decision(n, b, p, 0.025) != 'ABOVE':
                b += 1
            rows.append([n, w, b])  # w = -1: no count gives within; b = n + 1: no count gives above
        out[str(p)] = rows
    return out


def render(table, check):
    return (TEMPLATE.replace('__THRESHOLDS__', json.dumps(table, separators=(',', ':')))
            .replace('__TABLE2__', json.dumps(check, separators=(',', ':')))
            .replace('__VERSION__', table['panel_mic_version']).replace('__NMAX__', f"{table['n_max']:,}"))


def main(out):
    keys = [(p, a) for a in LEVELS for p in PERCENTILES]
    with ProcessPoolExecutor(len(keys)) as pool:
        data = dict(pool.map(series, keys))
    table = dict(n_max=N_MAX, panel_mic_version=panel_mic.__version__, series=data)
    html = render(table, table2())
    Path(out).write_text(html, encoding='utf-8', newline='\n')
    print(out, len(html), 'bytes')


TEMPLATE = r'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Counting rule calculator: can MIC90, P95 and P99 be placed within the dilution panel?</title>
<style>
:root { --ink:#111; --muted:#555; --line:#cfcfcf; --soft:#f3f3f3; --blue:#2f4b7c; --within:#d2d8e3; --above:#e2e2e2; }
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body { margin: 0; font-family: Arial, Helvetica, sans-serif; color: var(--ink); background: #fff; line-height: 1.45; font-size: 15px; }
main { max-width: 1060px; margin: 0 auto; padding: 22px 18px 48px; }
h1 { font-size: 23px; line-height: 1.25; margin: 0 0 10px; }
h2 { font-size: 18px; margin: 34px 0 8px; padding-top: 14px; border-top: 1px solid var(--line); }
h3 { font-size: 15px; margin: 18px 0 6px; }
p { margin: 6px 0; }
.lead { font-size: 15.5px; }
.muted { color: var(--muted); font-size: 13.5px; }
.warn { border: 1px solid #8a1c1c; color: #8a1c1c; padding: 8px 10px; margin: 10px 0; display: none; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px 14px; margin: 12px 0; }
label { display: block; font-size: 13px; color: var(--muted); margin-bottom: 3px; }
input, select, textarea { font: inherit; width: 100%; padding: 6px 8px; border: 1px solid #9a9a9a; border-radius: 3px; background: #fff; color: var(--ink); }
input:focus, select:focus, textarea:focus, button:focus { outline: 2px solid var(--blue); outline-offset: 1px; }
textarea { min-height: 140px; font-family: Consolas, Menlo, monospace; font-size: 13.5px; }
button { font: inherit; font-size: 14px; padding: 6px 13px; border: 1px solid #555; border-radius: 3px; background: var(--soft); color: var(--ink); cursor: pointer; margin: 6px 8px 0 0; }
button:hover { background: #e6e6e6; }
button:disabled { opacity: .45; cursor: default; }
.note { font-size: 13px; color: var(--muted); margin-left: 4px; }
table { border-collapse: collapse; width: 100%; margin: 10px 0; font-size: 14px; }
th, td { border-bottom: 1px solid var(--line); padding: 6px 8px; text-align: left; vertical-align: top; }
th { background: var(--soft); font-weight: bold; }
td.num, th.num { text-align: right; white-space: nowrap; }
.badge { display: inline-block; padding: 1px 7px; border-radius: 3px; font-weight: bold; white-space: nowrap; }
.b-within { background: var(--within); }
.b-above { background: var(--above); }
.b-unresolved { background: #fff; border: 1px solid #8c8c8c; }
.type { display: block; font-size: 12.5px; color: var(--muted); font-weight: normal; margin-top: 2px; white-space: normal; }
.error { color: #8a1c1c; }
.scroll { overflow-x: auto; }
code { font-family: Consolas, Menlo, monospace; font-size: 13px; background: var(--soft); padding: 0 3px; }
.maps { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px 14px; margin: 8px 0 2px; }
.maps svg { width: 100%; height: auto; display: block; }
.maphead { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 6px 14px; margin-top: 16px; }
.maphead h3 { margin: 0; }
.maphead label { display: inline; margin: 0 6px 0 0; }
.maphead select { width: auto; padding: 3px 6px; font-size: 13px; }
.summary td, .summary th { text-align: right; }
.summary td:first-child, .summary th:first-child { text-align: left; }
@media (max-width: 760px) {
  .maps { grid-template-columns: minmax(0, 1fr); }
  table.cards thead { display: none; }
  table.cards tr { display: block; border-bottom: 1px solid var(--line); padding: 6px 0; }
  table.cards td { display: block; border: 0; padding: 3px 4px; text-align: left; }
  table.cards td[data-label]::before { content: attr(data-label) ': '; font-weight: bold; color: var(--muted); font-size: 13px; }
  table.cards td.num { text-align: left; }
}
@media print {
  button, .noprint, textarea, .maphead select, .maphead label { display: none !important; }
  h2 { break-after: avoid; }
  .maps, table { break-inside: avoid; }
  body { font-size: 12px; }
}
</style>
</head>
<body>
<main>
<h1>Can MIC90, P95 and P99 be placed within the dilution panel? A calculator for the counting rule</h1>
<p class="lead">For one drug and one group of independent isolates, count three things at the highest tested concentration U of the panel: <b>n</b>, the isolates tested; <b>A</b>, readings definitely above U (reported as &gt;U); and <b>M</b>, readings that are unclear at U, for example a skipped or trailing top well, or &gt;x with x below U. Count isolates from the same animal, flock or batch once, and leave out isolates without a reading. If isolates still cluster by farm, flock or region, enter the design effect D (1 for independent isolates): n and A + M are then divided by D for &ldquo;within&rdquo;, and n and A by the larger D<sub>above</sub> = 1 + 1.2 (D &minus; 1) for &ldquo;above&rdquo;. The page tells whether the population percentile lies within the panel (at or below U), above it, or is unresolved, how to report it, and what would resolve it. Each group is drawn on the decision map of Fig 2 of the article.</p>
<p class="muted">Everything is computed in this page. It works offline, and nothing you enter is sent anywhere. The <a href="https://github.com/maciejkochanowski/panel-mic/blob/main/docs/GUIDE.md">user guide</a> explains each field and each result step by step.</p>
<div id="selfcheck-warning" class="warn" role="alert">The stored thresholds of this copy do not reproduce Table 2 of the article. Do not use this copy.</div>
<noscript><p class="error">This page needs JavaScript to be enabled.</p></noscript>

<h2>One group</h2>
<div class="grid">
  <div><label for="g">Group (optional)</label><input id="g" value="C. jejuni ciprofloxacin, Spain 2016"></div>
  <div><label for="n">Isolates tested, n</label><input id="n" inputmode="numeric" value="161"></div>
  <div><label for="a">A: definitely above U</label><input id="a" inputmode="numeric" value="19"></div>
  <div><label for="m">M: unclear at U</label><input id="m" inputmode="numeric" value="0"></div>
  <div><label for="u">U, mg/L (optional)</label><input id="u" inputmode="decimal" value="16"></div>
  <div><label for="level">Confidence, two-sided</label><select id="level"><option value="0.025">95% (default)</option><option value="0.05">90%</option></select></div>
  <div><label for="d">Design effect, D</label><input id="d" inputmode="decimal" value="1"></div>
</div>
<div id="single" class="scroll" aria-live="polite"></div>
<div class="maphead"><h3>Decision map</h3><span class="noprint"><label for="zoom1">y-axis</label><select id="zoom1"><option value="50">0 to 50% (as in Fig 2)</option><option value="15">0 to 15%</option></select></span></div>
<div id="map1" class="maps"></div>
<p class="muted">Axes and boundaries as in Fig 2 of the article: isolates in the group (log scale) against readings above U or unclear. Shaded blue: the percentile lies within the panel; grey: above it; white: unresolved. The dotted line marks the fewest isolates that can place the percentile within the panel. The black dot is this group. With unclear readings, a line runs down to an open circle at the share definitely above U, and the percentile is within the panel only if the black dot lies in the blue zone and above it only if the open circle lies in the grey zone. A dashed blue line shows where the same share would lead with more isolates. With a design effect D above 1, the boundary of the blue zone is that for n/D effective isolates and the boundary of the grey zone that for n/D<sub>above</sub> effective isolates, D<sub>above</sub> = 1 + 1.2 (D &minus; 1), both drawn against the isolates tested.</p>
<div class="noprint"><button id="copylink">Copy link to this result</button><button id="print">Print</button><span id="copied1" class="note"></span></div>

<h2>Many groups</h2>
<p>Paste one group per line: <code>group, n, A, M</code>, optionally followed by <code>U</code> in mg/L. Commas, semicolons or tabs separate the columns; with semicolons or tabs, U may have a decimal comma. A header line is optional; with a header naming the columns (group, n, A, M, U), they may come in any order, so a block copied from a spreadsheet works as it is.</p>
<textarea id="batch" spellcheck="false" placeholder="group,n,A,M,U"></textarea>
<div class="grid" style="grid-template-columns: repeat(2, minmax(150px, 220px));"><div><label for="level2">Confidence, two-sided</label><select id="level2"><option value="0.025">95% (default)</option><option value="0.05">90%</option></select></div><div><label for="d2">Design effect, D (all groups)</label><input id="d2" inputmode="decimal" value="1"></div></div>
<div class="noprint"><button id="run">Decide</button><button id="example">Load the five groups of Table 4</button><button id="copytsv" disabled>Copy table for Excel</button><button id="download" disabled>Download CSV</button><span id="copied2" class="note"></span></div>
<div id="manysum" class="scroll"></div>
<div id="many" class="scroll"></div>
<div id="map2wrap" style="display:none">
<div class="maphead"><h3>Decision map of these groups</h3><span class="noprint"><label for="zoom2">y-axis</label><select id="zoom2"><option value="50">0 to 50% (as in Fig 2)</option><option value="15">0 to 15%</option></select></span></div>
<div id="map2" class="maps"></div>
<p class="muted">Each dot is one group, placed as in Fig 2. Hover over a dot for its name and decision.</p>
</div>

<h2>Thresholds</h2>
<p>For every n from 1 to __NMAX__, the largest A + M that places each percentile within the panel and the smallest A that places it above, at both confidence levels. Table 2 of the article lists selected rows.</p>
<button id="thresholds" class="noprint">Download thresholds (CSV)</button>

<h2>Method</h2>
<p>The share of the population with an MIC above U has exact Clopper-Pearson limits. The percentile lies within the panel when the upper limit computed from A + M is at most 1 &minus; p, and above the panel when the lower limit computed from A exceeds 1 &minus; p; otherwise it is unresolved. Unclear readings therefore count against whichever conclusion is tested. An unresolved result has one of two types: <i>too few isolates</i>, when n is below the smallest number at which any count can place the percentile within the panel (36 for MIC90, 72 for P95 and 368 for P99 at two-sided 95%; 29, 59 and 299 at 90%), and <i>readings above U</i> otherwise. The rule assumes independent isolates sampled from the population described. With a design effect D, n and A + M are divided by D for the upper limit, and n and A by the larger D<sub>above</sub> = 1 + 1.2 (D &minus; 1) for the lower limit (under clustered sampling every excess error of dividing by D alone was a false &ldquo;above&rdquo;), and the same limits are computed from the regularized incomplete beta function, which gives the Clopper-Pearson limits at whole counts; the numbers of isolates in the next steps remain isolates to test. The thresholds below are for D = 1.</p>
<p>The reporting phrases and next steps follow Table 4 of the article. The numbers they add come from the same thresholds: the fewest extra isolates for a group with too few (if all of them read at or below U), how many unclear readings may turn out above U while the percentile stays within the panel, how many readings above or unclear at U must read at or below the highest concentration of a panel reaching higher, and the number of isolates from which a share of readings like the present one would place the percentile within or above the panel. The last is a planning figure: a new sample varies around the present share.</p>
<p class="muted">Thresholds computed with Panel-MIC __VERSION__ and checked against its decision on both sides of every threshold, for every n from 1 to __NMAX__. <span id="selfcheck"></span> For tables of raw MIC readings, Panel-MIC counts A and M itself and words the report and the next step in the same way, with the sample value and its interval (source code and this page: <a href="https://github.com/maciejkochanowski/panel-mic">github.com/maciejkochanowski/panel-mic</a>). Reference: Kochanowski M. Counts at the highest tested concentration show whether MIC90 lies within the dilution panel and whether more isolates or wider panels help.</p>
</main>
<script id="rule">
const THRESHOLDS = __THRESHOLDS__;
const TABLE2 = __TABLE2__;
const PERCENTILES = [[0.9, 'MIC90'], [0.95, 'P95'], [0.99, 'P99']];
const NMAX = THRESHOLDS.n_max;
const TABLES = {};
for (const [key, s] of Object.entries(THRESHOLDS.series)) {
  const w = new Int32Array(NMAX + 1), b = new Int32Array(NMAX + 1);
  let vw = s.w_start, vb = s.b_start, iw = 0, ib = 0;
  for (let n = 1; n <= NMAX; n++) {
    while (iw < s.w_steps.length && s.w_steps[iw] === n) { vw++; iw++; }
    while (ib < s.b_steps.length && s.b_steps[ib] === n) { vb++; ib++; }
    w[n] = vw; b[n] = vb;
  }
  TABLES[key] = { n0: s.n0, within: w, above: b };
}
// Design effect D > 1: n and A + M are divided by D for 'within', n and A by D_above = 1 + 1.2 (D - 1) for 'above',
// and the Clopper-Pearson limits for non-integer counts come from the regularized incomplete beta function I_x(a, b)
// (Lanczos log-gamma, Lentz continued fraction).
const LANCZOS = [0.99999999999980993, 676.5203681218851, -1259.1392167224028, 771.32342877765313, -176.61502916214059,
                 12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7];
function lgamma(x) {
  if (x < 0.5) return lgamma(x + 1) - Math.log(x);
  x -= 1;
  let s = LANCZOS[0];
  for (let i = 1; i < 9; i++) s += LANCZOS[i] / (x + i);
  const t = x + 7.5;
  return 0.5 * Math.log(2 * Math.PI) + (x + 0.5) * Math.log(t) - t + Math.log(s);
}
function betacf(x, a, b) {
  const tiny = 1e-300, qab = a + b, qap = a + 1, qam = a - 1;
  let c = 1, d = 1 - qab * x / qap;
  if (Math.abs(d) < tiny) d = tiny;
  d = 1 / d;
  let h = d;
  for (let m = 1; m <= 100000; m++) {
    const m2 = 2 * m;
    let aa = m * (b - m) * x / ((qam + m2) * (a + m2));
    d = 1 + aa * d; if (Math.abs(d) < tiny) d = tiny; c = 1 + aa / c; if (Math.abs(c) < tiny) c = tiny; d = 1 / d; h *= d * c;
    aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2));
    d = 1 + aa * d; if (Math.abs(d) < tiny) d = tiny; c = 1 + aa / c; if (Math.abs(c) < tiny) c = tiny; d = 1 / d;
    const del = d * c;
    h *= del;
    if (Math.abs(del - 1) < 1e-15) break;
  }
  return h;
}
function ibeta(x, a, b) {
  const front = Math.exp(lgamma(a + b) - lgamma(a) - lgamma(b) + a * Math.log(x) + b * Math.log1p(-x));
  return x < (a + 1) / (a + b + 2) ? front * betacf(x, a, b) / a : 1 - front * betacf(1 - x, b, a) / b;
}
// Thresholds for a design effect d, for every n up to NMAX; both grow with n, so each is found by stepping up.
const DTABLES = new Map();
function table(p, alpha, d) {
  if (d === 1) return TABLES[p + '|' + alpha];
  const key = p + '|' + alpha + '|' + d;
  if (!DTABLES.has(key)) {
    const al = Number(alpha), x = 1 - p, da = 1 + 1.2 * (d - 1), w = new Int32Array(NMAX + 1), b = new Int32Array(NMAX + 1);
    let vw = -1, vb = 1, n0 = null;
    for (let n = 1; n <= NMAX; n++) {
      while (vw + 1 < n && ibeta(x, (vw + 1) / d + 1, (n - vw - 1) / d) >= 1 - al) vw++;
      while (vb <= n && !(ibeta(x, vb / da, (n - vb) / da + 1) < al)) vb++;
      w[n] = vw; b[n] = vb;
      if (n0 === null && vw >= 0) n0 = n;
    }
    DTABLES.set(key, { n0: n0 === null ? NMAX + 1 : n0, within: w, above: b });
  }
  return DTABLES.get(key);
}
function thresholds(n, p, alpha, d = 1) {
  const t = table(p, alpha, d);
  const w = t.within[n], b = t.above[n];
  return { within: w >= 0 ? w : null, above: b <= n ? b : null, n0: t.n0 };
}
function checkCounts(n, a, m) {
  for (const v of [n, a, m]) if (!Number.isInteger(v) || v < 0) return 'n, A and M must be whole numbers, 0 or more';
  if (n < 1) return 'n must be at least 1';
  if (n > NMAX) return 'n above ' + NMAX.toLocaleString('en-GB') + ': use Panel-MIC';
  if (a + m > n) return 'A + M cannot exceed n';
  return null;
}
function decide(n, a, m, p, alpha, d = 1) {
  const t = thresholds(n, p, alpha, d);
  let decision, type = null;
  if (t.above !== null && a >= t.above) decision = 'above the panel';
  else if (t.within !== null && a + m <= t.within) decision = 'within the panel';
  else { decision = 'unresolved'; type = n < t.n0 ? 'too few isolates' : 'readings above U'; }
  return { decision, type, within: t.within, above: t.above, n0: t.n0 };
}
// Fewest isolates (at least n) for which c readings above or unclear could place the percentile within.
function isolatesForWithin(n, c, p, alpha, d = 1) {
  const w = table(p, alpha, d).within;
  for (let k = n; k <= NMAX; k++) if (w[k] >= c) return k;
  return null;
}
// Fewest isolates N, beyond n, such that from N to NMAX a share num/n of readings would give the decision
// (within: the count rounded up is at most the within threshold; above: the count rounded down reaches the above threshold).
function isolatesAtShare(n, num, p, alpha, side, d = 1) {
  const t = table(p, alpha, d);
  let first = null;
  for (let k = NMAX; k > n; k--) {
    const ok = side === 'within' ? Math.floor((num * k + n - 1) / n) <= t.within[k]
                                 : t.above[k] <= k && Math.floor((num * k) / n) >= t.above[k];
    if (!ok) break;
    first = k;
  }
  return first;
}
function advice(n, a, m, p, alpha, d = 1) {
  const r = decide(n, a, m, p, alpha, d);
  r.reread = null; r.extra = null; r.wider = null; r.share = null; r.shareWithin = null; r.shareAbove = null;
  if (r.type === 'too few isolates') {
    r.extra = isolatesForWithin(n, a + m, p, alpha, d);
  } else if (r.type === 'readings above U') {
    if (m > 0 && a <= r.within) r.reread = r.within - a;
    else {
      r.wider = a + m - r.within;  // readings above or unclear at U that must read at or below the top of a wider panel
      const L = Math.round(1 / (1 - p));  // the share limit 1 - p is 1/L
      r.share = (a + m) / n;
      r.shareBelowLimit = (a + m) * L < n;
      if (r.shareBelowLimit) r.shareWithin = isolatesAtShare(n, a + m, p, alpha, 'within', d);
      else if (a * L > n) r.shareAbove = isolatesAtShare(n, a, p, alpha, 'above', d);
    }
  }
  return r;
}
function selfCheck() {
  for (const [p] of PERCENTILES) for (const [n, w, b] of TABLE2[String(p)]) {
    const t = thresholds(n, p, '0.025');
    if ((t.within === null ? -1 : t.within) !== w || (t.above === null ? n + 1 : t.above) !== b) return false;
  }
  return true;
}
</script>
<script>
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
// whole numbers, also with spaces as thousands separators (as copied from a spreadsheet)
const int = (s) => { const t = String(s).trim(); return /^\d+$/.test(t) || /^\d{1,3}([ \u00a0\u202f]\d{3})+$/.test(t) ? Number(t.replace(/\D/g, '')) : NaN; };
// a concentration in mg/L: decimal comma and a trailing unit are accepted; '' when empty, NaN when not a positive number
const conc = (s) => { const t = String(s).trim().replace(/\s*(mg\/l|[µμu]g\/ml)$/i, '').replace(',', '.'); return t === '' ? '' : /^\d*\.?\d+$/.test(t) && Number(t) > 0 ? String(Number(t)) : NaN; };
// the design effect: 1 when empty; decimal comma accepted; NaN unless from 1 to 100
const deff = (s) => { const t = String(s).trim().replace(',', '.'); return t === '' ? 1 : /^\d*\.?\d+$/.test(t) && Number(t) >= 1 && Number(t) <= 100 ? Number(t) : NaN; };
const deffProblem = 'the design effect D must be a number from 1 to 100';
const big = (x) => Number(x).toLocaleString('en-GB');
const pct = (x) => (100 * x).toFixed(1) + '%';
const levelText = (alpha) => alpha === '0.025' ? 'two-sided 95%' : 'two-sided 90%';
const levelShort = (alpha) => alpha === '0.025' ? '95%' : '90%';
const limitText = (p) => Math.round(100 * (1 - p)) + '%';
const concText = (u) => (u === '' || u === null || u === undefined) ? 'U' : u + ' mg/L';
const label = (r) => r.decision + (r.type ? ' (' + r.type + ')' : '');
const badge = (r) => '<span class="badge b-' + r.decision.split(' ')[0] + '">' + esc(r.decision) + (r.type ? '<span class="type">' + esc(r.type) + '</span>' : '') + '</span>';

// Reporting phrase and next step, worded as in Table 4 of the article.
function words(n, a, m, p, name, alpha, u, d = 1) {
  const r = advice(n, a, m, p, alpha, d), U = concText(u);
  if (r.decision === 'within the panel') { r.report = 'the sample ' + name + ' with its ' + levelShort(alpha) + ' interval'; r.next = 'none'; }
  else if (r.decision === 'above the panel') { r.report = '>' + U; r.next = 'only concentrations well above ' + U + ' would locate it'; }
  else if (r.type === 'too few isolates') {
    const need = r.extra === null ? 'more than ' + big(NMAX) : big(r.extra);
    r.report = 'the sample ' + name + ' for the ' + big(n) + ' isolates tested; population ' + name + ' not determined (' + need + ' isolates needed)';
    r.next = (r.extra === null ? 'test more than ' + big(NMAX - n) + ' more isolates'
      : 'test at least ' + big(r.extra - n) + ' more isolates (enough only if all of them read at or below U)') + '; a wider panel cannot help';
  } else if (r.reread !== null) {
    r.report = 'within only after the unclear readings are resolved';
    r.next = 're-read or retest the ' + big(m) + ' isolates with unclear readings; ' + name + ' is within the panel if at most ' + big(r.reread) + ' of them read above ' + U;
  } else {
    r.report = 'not determined: ' + big(a) + ' of ' + big(n) + ' readings above ' + U;
    // the share that decides within is (A + M)/n; the share that decides above is A/n
    const share = pct(r.share) + (m > 0 ? ' above or unclear at ' + U : '');
    r.next = 'more isolates or a wider panel. A panel reaching higher places ' + name + ' within it if at least ' + big(r.wider) + ' of the ' + big(a + m) +
             ' readings ' + (m > 0 ? 'above or unclear at ' : 'above ') + U + ' read at or below its highest concentration. ';
    if (r.shareBelowLimit) r.next += r.shareWithin === null
      ? 'At an unchanged share of ' + share + ', more than ' + big(NMAX) + ' isolates would be needed, so a wider panel is the practical route'
      : 'At an unchanged share of ' + share + ', ' + big(r.shareWithin) + ' isolates or more would place it within the panel';
    else {
      r.next += 'At an unchanged share of ' + share + ' (limit ' + limitText(p) + '), more isolates would not place it within the panel';
      if (r.shareAbove !== null) r.next += ', and ' + (m > 0 ? 'with ' + pct(a / n) + ' definitely above ' + U + ', ' : '') + big(r.shareAbove) + ' isolates or more would show it lies above';
    }
  }
  return r;
}

// ---------- decision map (as Fig 2) ----------
const GRID = (() => { const s = new Set(); const l0 = Math.log10(2), l1 = Math.log10(NMAX);
  for (let i = 0; i <= 480; i++) s.add(Math.round(10 ** (l0 + (l1 - l0) * i / 480)));
  return [...s].sort((x, y) => x - y); })();
function mapSVG(p, name, alpha, ymax, groups, opts) {
  const W = 320, H = 268, ml = 44, mr = 10, mt = 36, mb = 40, pw = W - ml - mr, ph = H - mt - mb;
  const l0 = Math.log10(2), l1 = Math.log10(NMAX);
  const X = (n) => ml + (Math.log10(Math.min(Math.max(n, 2), NMAX)) - l0) / (l1 - l0) * pw;
  const Y = (v) => mt + ph - Math.min(Math.max(v, 0), ymax) / ymax * ph;
  const f = (v) => v.toFixed(1);
  const t = table(p, alpha, opts.d);
  const grid = [...new Set([...GRID, Math.min(t.n0, NMAX)])].sort((x, y) => x - y);
  let wl = '', af = '', al = '', wf = '';
  const wpts = grid.filter((n) => t.within[n] >= 0).map((n) => [n, 100 * t.within[n] / n]);
  const apts = grid.filter((n) => t.above[n] <= n).map((n) => [n, 100 * t.above[n] / n]);
  const step = (pts) => pts.map(([n, v], i) => (i ? 'H' + f(X(n)) + 'V' + f(Y(v)) : 'M' + f(X(n)) + ' ' + f(Y(v)))).join('') + 'H' + f(X(NMAX));
  if (wpts.length) { wl = step(wpts); wf = 'M' + f(X(wpts[0][0])) + ' ' + f(Y(0)) + 'V' + f(Y(wpts[0][1])) + wl.slice(wl.indexOf('H')) + 'V' + f(Y(0)) + 'Z'; }
  if (apts.length) { al = step(apts); af = 'M' + f(X(apts[0][0])) + ' ' + f(Y(ymax)) + 'V' + f(Y(apts[0][1])) + al.slice(al.indexOf('H')) + 'V' + f(Y(ymax)) + 'Z'; }
  let s = '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' + esc(opts.title) + '" font-family="Arial, Helvetica, sans-serif" font-size="11">';
  s += '<defs><clipPath id="c' + opts.id + '"><rect x="' + ml + '" y="' + mt + '" width="' + pw + '" height="' + ph + '"/></clipPath></defs>';
  s += '<g clip-path="url(#c' + opts.id + ')">';
  if (af) s += '<path d="' + af + '" fill="#6e6e6e" fill-opacity="0.18"/>';
  if (wf) s += '<path d="' + wf + '" fill="#2f4b7c" fill-opacity="0.28"/>';
  if (al) s += '<path d="' + al + '" fill="none" stroke="#111" stroke-width="1"/>';
  if (wl) s += '<path d="' + wl + '" fill="none" stroke="#111" stroke-width="1"/>';
  s += '</g>';
  // axes and ticks
  s += '<rect x="' + ml + '" y="' + mt + '" width="' + pw + '" height="' + ph + '" fill="none" stroke="#111" stroke-width="0.9"/>';
  for (let e = 0; e <= 4; e++) for (let k = 1; k <= 9; k++) {
    const n = k * 10 ** e; if (n < 2 || n > NMAX) continue;
    const major = k === 1, x = f(X(n));
    s += '<line x1="' + x + '" x2="' + x + '" y1="' + (mt + ph) + '" y2="' + (mt + ph - (major ? 5 : 2.8)) + '" stroke="#111" stroke-width="0.8"/>';
    if (major) s += '<text x="' + x + '" y="' + (mt + ph + 14) + '" text-anchor="middle">' + big(n) + '</text>';
  }
  const ystep = ymax > 20 ? 10 : 5;
  for (let v = 0; v <= ymax + 1e-9; v += ystep) {
    s += '<line x1="' + ml + '" x2="' + (ml + 5) + '" y1="' + f(Y(v)) + '" y2="' + f(Y(v)) + '" stroke="#111" stroke-width="0.8"/>';
    s += '<text x="' + (ml - 5) + '" y="' + f(Y(v) + 3.8) + '" text-anchor="end">' + v + '</text>';
  }
  if (t.n0 <= NMAX) {
    s += '<line x1="' + f(X(t.n0)) + '" x2="' + f(X(t.n0)) + '" y1="' + mt + '" y2="' + (mt + ph) + '" stroke="#111" stroke-width="0.8" stroke-dasharray="1.2 2.2"/>';
    s += '<text x="' + f(X(t.n0)) + '" y="' + (mt - 4) + '" text-anchor="middle" font-size="10">' + big(t.n0) + '</text>';
  }
  s += '<text x="' + (ml + pw / 2) + '" y="' + (H - 6) + '" text-anchor="middle">Isolates in group (n)</text>';
  s += '<text transform="translate(12 ' + (mt + ph / 2) + ') rotate(-90)" text-anchor="middle">Readings above U or unclear (%)</text>';
  s += '<text x="' + (ml + pw / 2) + '" y="15" text-anchor="middle" font-size="12.5" font-weight="bold">' + esc(opts.heading) + '</text>';
  if (opts.zones) {
    s += '<text x="' + (ml + 6) + '" y="' + (mt + 14) + '" font-size="10" fill="#333">above</text>';
    s += '<text x="' + (ml + 6) + '" y="' + f(mt + ph * 0.62) + '" font-size="10" fill="#333">unresolved</text>';
    s += '<text x="' + (ml + pw - 5) + '" y="' + (mt + ph - 5) + '" font-size="10" fill="#333" text-anchor="end">within</text>';
  }
  // groups
  for (const g of groups) {
    const x = f(X(g.n)), top = 100 * (g.a + g.m) / g.n, low = 100 * g.a / g.n;
    const tip = '<title>' + esc((g.group ? g.group + ': ' : '') + 'n = ' + g.n + ', A = ' + g.a + ', M = ' + g.m + '; ' + name + ' ' + label(g.r)) + '</title>';
    if (opts.single) {
      if (g.r.shareWithin || g.r.shareAbove) {
        // within: the share above or unclear (A + M); above: the share definitely above (A)
        const target = g.r.shareWithin || g.r.shareAbove, yy = f(Y(g.r.shareWithin ? top : low));
        s += '<line x1="' + x + '" x2="' + f(X(target)) + '" y1="' + yy + '" y2="' + yy + '" stroke="#2f4b7c" stroke-width="1.4" stroke-dasharray="4 3"/>';
        s += '<circle cx="' + f(X(target)) + '" cy="' + yy + '" r="3" fill="#fff" stroke="#2f4b7c" stroke-width="1.4"/>';
        // a white box behind the label keeps boundary lines from showing between its words
        const tx = Math.min(X(target), ml + pw - 4), atEnd = X(target) > ml + pw - 30, tw = 5.6 * ('n = ' + big(target)).length + 4;
        s += '<rect x="' + f(atEnd ? tx - tw + 2 : tx - tw / 2) + '" y="' + f(Number(yy) - 17) + '" width="' + f(tw) + '" height="13" fill="#fff"/>';
        s += '<text x="' + f(tx) + '" y="' + f(Number(yy) - 7) + '" text-anchor="' + (atEnd ? 'end' : 'middle') +
             '" font-size="10" fill="#2f4b7c" stroke="#fff" stroke-width="3" paint-order="stroke">n = ' + big(target) + '</text>';
      }
      if (g.m > 0) s += '<line x1="' + x + '" x2="' + x + '" y1="' + f(Y(low)) + '" y2="' + f(Y(top)) + '" stroke="#111" stroke-width="1.6"/>';
      if (g.m > 0) s += '<circle cx="' + x + '" cy="' + f(Y(low)) + '" r="3" fill="#fff" stroke="#111" stroke-width="1.3">' + tip + '</circle>';
      s += '<circle cx="' + x + '" cy="' + f(Y(top)) + '" r="4.6" fill="#111" stroke="#fff" stroke-width="1.4">' + tip + '</circle>';
    } else {
      s += '<circle cx="' + x + '" cy="' + f(Y(top)) + '" r="3.1" fill="#111" fill-opacity="0.78" stroke="#fff" stroke-width="0.6">' + tip + '</circle>';
    }
  }
  return s + '</svg>';
}
function drawMaps(el, groups, alpha, ymax, single, idbase, d) {
  el.innerHTML = PERCENTILES.map(([p, name], i) => {
    const gs = groups.map((g) => ({ ...g, r: g.results[i] }));
    const heading = single ? name + ': ' + label(gs[0].r) : name;
    return '<div>' + mapSVG(p, name, alpha, ymax, gs, { id: idbase + i, heading, title: 'Decision map for ' + name, zones: i === 0, single, d }) + '</div>';
  }).join('');
}

// ---------- one group ----------
function readSingle() {
  return { g: $('g').value.trim(), n: int($('n').value), a: int($('a').value), m: int($('m').value), u: conc($('u').value), alpha: $('level').value, d: deff($('d').value) };
}
function single() {
  const s = readSingle();
  const problem = checkCounts(s.n, s.a, s.m) || (Number.isNaN(s.u) ? 'U must be a positive number in mg/L' : null) || (Number.isNaN(s.d) ? deffProblem : null);
  saveHash(s);
  if (problem) { $('single').innerHTML = '<p class="error">' + esc(problem) + '</p>'; $('map1').innerHTML = ''; return; }
  const results = PERCENTILES.map(([p, name]) => words(s.n, s.a, s.m, p, name, s.alpha, s.u, s.d));
  let html = '<table class="cards"><thead><tr><th>Percentile</th><th>Decision at ' + esc(concText(s.u)) + '</th><th>Report as</th><th>Next step</th><th class="num">Within if A + M &le;</th><th class="num">Above if A &ge;</th></tr></thead><tbody>';
  PERCENTILES.forEach(([, name], i) => {
    const r = results[i];
    html += '<tr><td data-label="Percentile"><b>' + name + '</b></td><td data-label="Decision at ' + esc(concText(s.u)) + '">' + badge(r) + '</td><td data-label="Report as">' + esc(r.report) +
            '</td><td data-label="Next step">' + esc(r.next) + '</td><td class="num" data-label="Within if A + M &le;">' + (r.within === null ? 'none' : big(r.within)) +
            '</td><td class="num" data-label="Above if A &ge;">' + (r.above === null ? 'none' : big(r.above)) + '</td></tr>';
  });
  html += '</tbody></table><p class="muted">' + (s.g ? esc(s.g) + '. ' : '') + 'n = ' + big(s.n) + ', A = ' + big(s.a) + ', M = ' + big(s.m) + '; readings definitely at or below U: ' + big(s.n - s.a - s.m) +
          '; unclear readings per 100 isolates: ' + (100 * s.m / s.n).toFixed(1) + '. Confidence ' + levelText(s.alpha) + '.' +
          (s.d === 1 ? '' : ' Design effect ' + s.d + ': the rule uses n/D = ' + big(Math.round(10 * s.n / s.d) / 10) + ' effective isolates for within and n/D<sub>above</sub> = ' + big(Math.round(10 * s.n / (1 + 1.2 * (s.d - 1))) / 10) + ' for above (D<sub>above</sub> = ' + Math.round(1000 * (1 + 1.2 * (s.d - 1))) / 1000 + '); the thresholds and numbers of isolates shown are isolates tested.') +
          ' &ldquo;none&rdquo;: no count gives this decision at this n.</p>';
  $('single').innerHTML = html;
  drawMaps($('map1'), [{ group: s.g, n: s.n, a: s.a, m: s.m, results }], s.alpha, Number($('zoom1').value), true, 's', s.d);
}
function saveHash(s) {
  const q = new URLSearchParams();
  if (s.g) q.set('group', s.g);
  q.set('n', $('n').value.trim()); q.set('A', $('a').value.trim()); q.set('M', $('m').value.trim());
  if (s.u) q.set('U', s.u);
  if (s.alpha === '0.05') q.set('level', '90');
  if (s.d !== 1 && !Number.isNaN(s.d)) q.set('D', String(s.d));
  try { history.replaceState(null, '', '#' + q.toString()); } catch (e) { /* some browsers block this for local files */ }
}
function loadHash() {
  if (!location.hash || location.hash.length < 2) return;
  const q = new URLSearchParams(location.hash.slice(1));
  const set = (id, key) => { $(id).value = q.get(key) || ''; };
  set('g', 'group'); set('n', 'n'); set('a', 'A'); set('m', 'M'); set('u', 'U');
  if (q.get('level') === '90') $('level').value = '0.05';
  $('d').value = q.get('D') || '1';
}

// ---------- many groups ----------
let lastRows = null;
const HEAD = { group: 'group', name: 'group', n: 'n', isolates: 'n', a: 'A', above: 'A', m: 'M', unclear: 'M', u: 'U' };
function parseBatch(text) {
  const lines = text.split(/\r?\n/).filter((l) => l.trim() !== '');
  const rows = [];
  let order = ['group', 'n', 'A', 'M', 'U'];
  lines.forEach((line, i) => {
    const sep = line.includes('\t') ? '\t' : line.includes(';') ? ';' : ',';
    const f = line.split(sep).map((x) => x.trim());
    if (i === 0 && f.length >= 2 && Number.isNaN(int(f[1]))) {
      const named = f.map((x) => HEAD[x.toLowerCase()] || null);
      if (['group', 'n', 'A', 'M'].every((k) => named.includes(k))) order = named;
      return;
    }
    const get = (k) => { const j = order.indexOf(k); return j < 0 || f[j] === undefined ? '' : f[j]; };
    if (f.length < 4 || f.length > order.length) {
      rows.push({ line: i + 1, group: f[0] || '', error: 'expected the columns group, n, A, M and optionally U' }); return;
    }
    const g = get('group'), n = int(get('n')), a = int(get('A')), m = int(get('M')), u = conc(get('U'));
    const problem = checkCounts(n, a, m) || (Number.isNaN(u) ? 'U must be a positive number in mg/L' : null);
    rows.push(problem ? { line: i + 1, group: g, error: problem } : { line: i + 1, group: g, n, a, m, u });
  });
  return rows;
}
function many() {
  const alpha = $('level2').value, d = deff($('d2').value), rows = parseBatch($('batch').value);
  const stop = !rows.length ? 'Paste at least one line.' : Number.isNaN(d) ? deffProblem : null;
  if (stop) { $('many').innerHTML = '<p class="error">' + esc(stop) + '</p>'; $('manysum').innerHTML = ''; $('map2wrap').style.display = 'none'; $('download').disabled = $('copytsv').disabled = true; lastRows = null; return; }
  for (const r of rows) if (!r.error) r.results = PERCENTILES.map(([p, name]) => words(r.n, r.a, r.m, p, name, alpha, r.u, d));
  const ok = rows.filter((r) => !r.error);
  // summary as in Fig 3a
  const cats = [['within the panel', null], ['above the panel', null], ['unresolved', 'too few isolates'], ['unresolved', 'readings above U']];
  let sum = '<table class="summary"><thead><tr><th>' + ok.length + ' group' + (ok.length === 1 ? '' : 's') + '</th><th>within the panel</th><th>above the panel</th><th>unresolved: too few isolates</th><th>unresolved: readings above U</th></tr></thead><tbody>';
  PERCENTILES.forEach(([, name], i) => {
    sum += '<tr><td><b>' + name + '</b></td>' + cats.map(([d, t]) => {
      const k = ok.filter((r) => r.results[i].decision === d && r.results[i].type === t).length;
      return '<td>' + k + (ok.length ? ' (' + Math.round(100 * k / ok.length) + '%)' : '') + '</td>';
    }).join('') + '</tr>';
  });
  $('manysum').innerHTML = ok.length ? sum + '</tbody></table>' : '';
  let html = '<table class="cards"><thead><tr><th>Group</th><th class="num">n</th><th class="num">A</th><th class="num">M</th><th>U</th>' +
             PERCENTILES.map(([, name]) => '<th>' + name + '</th>').join('') + '<th>Next step for MIC90</th></tr></thead><tbody>';
  for (const r of rows) {
    if (r.error) { html += '<tr><td data-label="Group">' + esc(r.group) + '</td><td colspan="8" class="error">Line ' + r.line + ': ' + esc(r.error) + '</td></tr>'; continue; }
    html += '<tr><td data-label="Group">' + esc(r.group) + '</td><td class="num" data-label="n">' + big(r.n) + '</td><td class="num" data-label="A">' + big(r.a) + '</td><td class="num" data-label="M">' + big(r.m) +
            '</td><td data-label="U">' + esc(r.u ? r.u + ' mg/L' : '') + '</td>' + PERCENTILES.map(([, name], i) => '<td data-label="' + name + '">' + badge(r.results[i]) + '</td>').join('') +
            '<td data-label="Next step for MIC90">' + esc(r.results[0].next) + '</td></tr>';
  }
  $('many').innerHTML = html + '</tbody></table><p class="muted">Confidence ' + levelText(alpha) + '.' + (d === 1 ? '' : ' Design effect ' + d + ' for all groups (n and the counts divided by D; above uses D<sub>above</sub> = 1 + 1.2 (D &minus; 1)).') +
    ' The CSV and the copied table also give the reporting phrase and next step for P95 and P99.</p>';
  lastRows = { rows, alpha, d };
  $('download').disabled = $('copytsv').disabled = false;
  if (ok.length) { $('map2wrap').style.display = ''; drawMaps($('map2'), ok.map((r) => ({ group: r.group, n: r.n, a: r.a, m: r.m, results: r.results })), alpha, Number($('zoom2').value), false, 'b', d); }
  else $('map2wrap').style.display = 'none';
}
function resultLines() {
  const head = ['group', 'n', 'A', 'M', 'U (mg/L)', 'confidence', 'design effect'];
  for (const [, name] of PERCENTILES) head.push(name + ' decision', name + ' type', name + ' report as', name + ' next step', name + ' within if A+M <=', name + ' above if A >=');
  const lines = [head];
  for (const r of lastRows.rows) {
    if (r.error) { lines.push([r.group, '', '', '', '', levelText(lastRows.alpha), lastRows.d, 'line ' + r.line + ': ' + r.error]); continue; }
    const row = [r.group, r.n, r.a, r.m, r.u, levelText(lastRows.alpha), lastRows.d];
    for (const x of r.results) row.push(x.decision, x.type || '', x.report, x.next, x.within === null ? 'none' : x.within, x.above === null ? 'none' : x.above);
    lines.push(row);
  }
  return lines;
}
const csvCell = (v) => /[",;\n]/.test(String(v)) ? '"' + String(v).replace(/"/g, '""') + '"' : String(v);
function save(name, lines) {
  const blob = new Blob(['﻿' + lines.map((l) => l.map(csvCell).join(',')).join('\r\n') + '\r\n'], { type: 'text/csv;charset=utf-8' });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob); link.download = name;
  document.body.appendChild(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
function copyText(text, note) {
  const done = () => { $(note).textContent = 'Copied.'; setTimeout(() => { $(note).textContent = ''; }, 2500); };
  const fallback = () => {
    const t = document.createElement('textarea'); t.value = text; t.setAttribute('readonly', ''); t.style.position = 'fixed'; t.style.opacity = '0';
    document.body.appendChild(t); t.select();
    try { document.execCommand('copy'); done(); } catch (e) { $(note).textContent = 'Copying is blocked here; use Download CSV.'; }
    t.remove();
  };
  if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done, fallback); else fallback();
}
function downloadThresholds() {
  const head = ['n'];
  for (const alpha of ['0.025', '0.05']) for (const [, name] of PERCENTILES)
    head.push(name + ' ' + levelText(alpha) + ' within if A+M <=', name + ' ' + levelText(alpha) + ' above if A >=');
  const lines = [head];
  for (let n = 1; n <= NMAX; n++) {
    const row = [n];
    for (const alpha of ['0.025', '0.05']) for (const [p] of PERCENTILES) {
      const t = thresholds(n, p, alpha);
      row.push(t.within === null ? 'none' : t.within, t.above === null ? 'none' : t.above);
    }
    lines.push(row);
  }
  save('counting_rule_thresholds_n1-' + NMAX + '.csv', lines);
}
const EXAMPLE = 'group,n,A,M,U\nC. jejuni streptomycin Spain 2016,161,6,0,16\nC. jejuni nalidixic acid Spain 2016,161,119,0,64\nC. jejuni ciprofloxacin Spain 2016,161,19,0,16\nE. faecium chloramphenicol NARMS 2007 pork chops,33,0,0,32\nM. tuberculosis ethionamide UKMYC6 laboratory 10,767,48,82,8';

const passed = selfCheck();
$('selfcheck').textContent = passed
  ? 'On opening, the page checked its stored thresholds against all ' + TABLE2['0.9'].length + ' rows of Table 2 of the article: they agree.'
  : 'On opening, the stored thresholds did not reproduce Table 2 of the article.';
if (!passed) $('selfcheck-warning').style.display = 'block';
loadHash();
for (const id of ['g', 'n', 'a', 'm', 'u', 'level', 'd', 'zoom1']) $(id).addEventListener('input', single);
$('d2').addEventListener('change', () => { if (lastRows) many(); });
$('run').addEventListener('click', many);
$('example').addEventListener('click', () => { $('batch').value = EXAMPLE; many(); });
$('download').addEventListener('click', () => { if (lastRows) save('counting_rule_results.csv', resultLines()); });
$('copytsv').addEventListener('click', () => { if (lastRows) copyText(resultLines().map((l) => l.join('\t')).join('\n'), 'copied2'); });
$('level2').addEventListener('change', () => { if (lastRows) many(); });
$('zoom2').addEventListener('change', () => { if (lastRows) many(); });
$('thresholds').addEventListener('click', downloadThresholds);
$('copylink').addEventListener('click', () => copyText(location.href, 'copied1'));
$('print').addEventListener('click', () => window.print());
single();
</script>
</body>
</html>
'''

if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'docs/index.html')
