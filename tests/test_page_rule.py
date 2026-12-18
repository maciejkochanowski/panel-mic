"""The page's words and thresholds against the package: words() unchanged for the counts sections and equal to the package with readings,
the interval from the thresholds equal to the binomial ranks, and the design-effect thresholds of the page equal to scipy's on a dense grid."""
import json
import random
import subprocess

import numpy as np
import pytest
from scipy.special import betainc
from scipy.stats import binom

from page_support import PAGE, PAGE_3_0_0, ROOT, PAGE_DIR, NODE, needs_node, node_json, run_node
from panel_mic import wording

pytestmark = needs_node

NAMES = {0.9: 'MIC90', 0.95: 'P95', 0.99: 'P99'}


def words_cases(rng, count):
    cases = []
    for _ in range(count):
        n = rng.choice([1, 2, 5, 12, 29, 33, 36, 59, 72, 100, 161, 200, 299, 368, 1000, 4999, 5000])
        a = rng.randint(0, n) if rng.random() < 0.3 else min(n, int(n * rng.choice([0, 0.01, 0.05, 0.08, 0.1, 0.12, 0.2, 0.5])))
        m = rng.randint(0, max(0, min(n - a, rng.choice([0, 0, 1, 5, 20]))))
        p = rng.choice([0.9, 0.95, 0.99])
        cases.append(dict(n=n, a=a, m=m, p=p, name=NAMES[p], alpha=rng.choice(['0.025', '0.05']), u=rng.choice(['16', '0.25', '1024', '0.0625', '']),
                          d=rng.choice([1, 1, 1, 1.65, 3.69, 2, 25])))
    return cases


def old_page(tmp_path):
    if PAGE_3_0_0.is_file():
        return PAGE_3_0_0
    run = subprocess.run(['git', '-C', str(ROOT), 'show', 'v3.0.0:docs/index.html'], capture_output=True, text=True, encoding='utf-8')
    if run.returncode != 0:
        pytest.skip('the tag v3.0.0 is not available')
    path = tmp_path / 'index_3_0_0.html'
    path.write_text(run.stdout, encoding='utf-8', newline='')
    return path


def test_words_without_readings_are_those_of_3_0_0(tmp_path):
    """The words of 3.0.0, except the next step of a result above the panel, which 3.1.1 words from the counts (and the
    next step at an unchanged share, which 3.1.1 corrects near 5,000 isolates; none of these cases reaches it)."""
    cases = words_cases(random.Random(1), 1500)
    path = tmp_path / 'words.json'
    path.write_text(json.dumps(cases), encoding='utf-8')
    out = json.loads(run_node('words.js', path, old_page(tmp_path)))
    above = 0
    for c, new, old in zip(cases, out['page'], out['old']):
        if new['decision'] == 'above the panel':
            above += 1
            assert dict(new, next=None) == dict(old, next=None) and old['next'].startswith('only concentrations well above'), c
            assert new['next'].startswith(('a panel reaching higher places ', 'no panel can place ')), c
        else:
            assert new == old, c
    assert above > 100
    assert {r['decision'] for r in out['page']} == {'within the panel', 'above the panel', 'unresolved'}


def test_words_with_readings_equal_the_package(tmp_path):
    rng = random.Random(2)
    cases = words_cases(rng, 1500)
    labels = ['≤0.25', '0.25', '0.5', '4', '16', '>16', '≤0.0625', '0.0625']
    for c in cases:
        sample = rng.choice(labels + [None])
        c['values'] = dict(sample=None if sample is None else sample + ' mg/L', lo=rng.choice(labels + [None]), hi=rng.choice(labels), unit='mg/L')
    path = tmp_path / 'words.json'
    path.write_text(json.dumps(cases), encoding='utf-8')
    out = json.loads(run_node('words.js', path))['page']
    for c, r in zip(cases, out):
        if not c['u']:
            continue
        u = f"{c['u']} mg/L"
        report, step = wording.words(c['n'], c['a'], c['m'], c['p'], float(c['alpha']), u, r['decision'], r['type'], c['values'], c['d'])
        assert (report, step) == (r['report'], r['next']), c


def test_the_share_step_holds_for_every_larger_group_as_in_the_package(tmp_path):
    """Groups whose 3.1.0 next step at an unchanged share named a number of isolates that held only up to 5,000
    (test_wording_paths.test_isolates_at_share_holds_for_every_larger_group), and one whose number stays: the page words
    them as the package does."""
    cases = [dict(n=n, a=a, m=0, p=p, name=NAMES[p], alpha='0.025', u='16', d=d)
             for n, a, p, d in ((142, 13, .9, 1), (267, 29, .9, 1), (417, 3, .99, 1), (303, 27, .9, 1.65), (622, 57, .9, 1), (161, 19, .9, 1))]
    path = tmp_path / 'words.json'
    path.write_text(json.dumps(cases), encoding='utf-8')
    out = json.loads(run_node('words.js', path))['page']
    for c, r in zip(cases, out):
        assert wording.words(c['n'], c['a'], c['m'], c['p'], .025, '16 mg/L', r['decision'], r['type'], None, c['d']) == (r['report'], r['next']), c
    assert [r['next'].endswith('more than 5,000 isolates would be needed, so a wider panel is the practical route') for r in out] == [
        True, False, True, True, True, False]
    assert out[5]['next'].endswith('1,255 isolates or more would show it lies above')


def test_the_page_keeps_thresholds_beyond_5000_for_the_share_step(tmp_path):
    """isolatesAtShare checks numbers of isolates above 5,000, up to 15,000: there the page's thresholds equal the
    package's, without a design effect (stored) and with one (incomplete beta)."""
    import re
    data = json.loads(re.search(r'const THRESHOLDS = (\{.*?\});', PAGE.read_text(encoding='utf-8')).group(1))
    assert data['n_ext'] == 15000
    for key, s in data['series'].items():
        p, alpha = map(float, key.split('|'))
        assert max(s['w_steps']) > data['n_max']
        vw, vb, w_steps, b_steps = s['w_start'], s['b_start'], s['w_steps'], s['b_steps']
        iw = ib = 0
        for n in range(1, data['n_ext'] + 1):
            while iw < len(w_steps) and w_steps[iw] == n:
                vw += 1; iw += 1
            while ib < len(b_steps) and b_steps[ib] == n:
                vb += 1; ib += 1
            if n > data['n_max'] and n % 97 == 0:
                assert (wording._W(n, p, alpha, 1), wording._B(n, p, alpha, 1)) == (vw, vb), (key, n)
        assert iw == len(w_steps) and ib == len(b_steps)
    page = node_json('dgrid.js', [1.65, 3.69, 25], tmp_path)
    for key, got in page.items():
        p, alpha, d = map(float, key.split('|'))
        assert len(got['within']) == len(got['above']) == 15000
        for n in range(5001, 15001, 97):
            assert (wording._W(n, p, alpha, d), wording._B(n, p, alpha, d)) == (got['within'][n - 1], got['above'][n - 1]), (key, n)


def thresholds():
    return json.loads(run_node('thresholds.js'))['series']


@pytest.mark.parametrize('p', [0.9, 0.95, 0.99])
@pytest.mark.parametrize('alpha', [0.025, 0.05])
def test_interval_ranks_from_the_thresholds_equal_the_binomial_ranks(p, alpha):
    """The page takes the interval ends from its thresholds (L = n - B + 1, H = n - W); the article gives them as binomial quantiles."""
    series = thresholds()[f'{p}|{alpha}']
    ns = np.arange(1, 5001)
    low = binom.ppf(alpha, ns, p).astype(int)
    high = binom.ppf(1 - alpha, ns, p).astype(int) + 1
    within, above = np.array(series['within']), np.array(series['above'])
    differ = [(int(n), int(l), int(n - b + 1), int(h), int(n - w)) for n, l, h, w, b in zip(ns, low, high, within, above)
              if l != n - b + 1 or h != n - w]
    assert differ == [], differ[:10]


def stepping_oracle(p, alpha, d):
    """Thresholds for a design effect d by stepping through the counts with scipy's regularized incomplete beta (independent of the page)."""
    x, da = 1 - p, 1 + 1.2 * (d - 1)
    within, above, vw, vb = [], [], -1, 1
    for n in range(1, 5001):
        while vw + 1 < n and betainc((vw + 1) / d + 1, (n - vw - 1) / d, x) >= 1 - alpha:
            vw += 1
        while vb <= n and not betainc(vb / da, (n - vb) / da + 1, x) < alpha:
            vb += 1
        within.append(vw)
        above.append(vb)
    return within, above


def test_design_effect_thresholds_on_a_dense_grid(tmp_path):
    """D = 1 to 5 in steps of 0.05 and further values, every n to 5000, both levels, three percentiles: the page's incomplete beta
    gives the same thresholds, hence the same decisions and interval ends, as scipy."""
    ds = sorted({round(1 + 0.05 * k, 2) for k in range(0, 81)} | {1.65, 3.69, 7.5, 25, 100})
    ds = [d for d in ds if d != 1]
    page = node_json('dgrid.js', ds, tmp_path)
    differences = []
    for key, got in page.items():
        p, alpha, d = key.split('|')
        within, above = stepping_oracle(float(p), float(alpha), float(d))
        for n, (w, b, pw, pb) in enumerate(zip(within, above, got['within'], got['above']), 1):
            if (w, b) != (pw, pb):
                differences.append((key, n, 'scipy', w, b, 'page', pw, pb))
    assert differences == [], (len(differences), differences[:10])
    assert len(page) == len(ds) * 6


def test_the_package_agrees_with_the_stepping_oracle_on_a_sample():
    for p, alpha, d in [(0.9, 0.025, 1.65), (0.95, 0.05, 3.69), (0.99, 0.025, 7.5)]:
        within, above = stepping_oracle(p, alpha, d)
        for n in range(1, 5001, 131):
            assert wording._W(n, p, alpha, d) == within[n - 1] and wording._B(n, p, alpha, d) == above[n - 1], (p, alpha, d, n)
