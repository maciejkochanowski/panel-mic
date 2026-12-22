"""Design effect: n and the counts divided by D, as in the article's robustness analysis."""
import json
import random
from pathlib import Path

import pytest
from scipy.stats import beta

from panel_mic import Reference, report
from panel_mic.cli import main
from panel_mic.errors import ValidationError
from panel_mic.request import analyze, load_ref
from panel_mic.wording import _B, decide, interval_by_rule, sample_and_interval

EXAMPLES = Path(__file__).resolve().parents[1]/'examples'/'json'


def article(n, a, m, p, alpha, d):
    """The corrected rule (remedy R4b) by Clopper-Pearson limits from beta quantiles: the upper limit from A + M at
    n/d, the lower limit from A at n/da with da = 1 + 1.2 (d - 1)."""
    da = 1.0 + 1.2 * (d - 1.0)
    ne, x = n/d, (a + m)/d
    na, xa = n/da, a/da
    up = 1. if x >= ne else beta.ppf(1 - alpha, x + 1, ne - x)
    lo = 0. if xa <= 0 else beta.ppf(alpha, xa, na - xa + 1)
    return 'within the panel' if up <= 1 - p else 'above the panel' if lo > 1 - p else 'unresolved'


def test_decisions_match_the_article_formula():
    rng = random.Random(11)
    for _ in range(3000):
        n = rng.choice([20, 40, 80, 150, 400, 1200])
        a = rng.randint(0, n // 5)
        m = rng.randint(0, (n - a) // 10)
        p, alpha, d = rng.choice([.9, .95, .99]), rng.choice([.025, .05]), rng.choice([1.2, 1.65, 2, 3.69, 7.5])
        assert decide(n, a, m, p, alpha, d)[0] == article(n, a, m, p, alpha, d), (n, a, m, p, alpha, d)


def test_design_effect_one_is_the_exact_rule():
    for name in sorted(EXAMPLES.glob('outcome_*.json')):
        doc = json.loads(name.read_text(encoding='utf-8'))
        plain = analyze(doc)
        doc['parameters'] = {'design_effect': 1}
        assert analyze(doc) == plain


def test_interval_by_inverting_the_rule_is_the_distribution_free_interval():
    rng, g = random.Random(5), [0.25, 0.5, 1, 2, 4, 8]
    edges = [None] + g
    for _ in range(400):
        iv = []
        for _ in range(rng.randint(1, 4)):
            i = rng.randrange(len(edges))
            j = rng.randrange(i + 1, len(edges) + 1) if i else rng.randrange(1, len(edges) + 1)
            iv.append({'lower': edges[i], 'upper': None if j == len(edges) else edges[j], 'count': rng.choice([1, 3, 30, 90])})
        ref = load_ref({'intervals': iv, 'iid': True, 'unit': 'mg/L'})
        for p in (.9, .95, .99):
            assert interval_by_rule(ref, g, p, .025, 1) == sample_and_interval(ref, g, p, .025)[1:]


def test_clustering_widens_and_can_unresolve():
    ref = Reference((0.25, 0.5, 1, 2, 4, 8, 16), [3, 16, 118, 16, 2, 0, 0, 6], iid=True)
    one, wide, more = (report(ref, .9, design_effect=d) for d in (1, 1.65, 3.69))
    assert one['report_as'] == '2 mg/L (95% interval 1 to 2 mg/L)'
    assert wide['report_as'] == '2 mg/L (95% interval 1 to 4 mg/L)' and wide['effective_n'] == pytest.approx(161/1.65)
    assert more['decision'] == 'unresolved' and more['unresolved_type'] == 'readings above U'
    assert more['p_above'] is None and more['q_bounds'][0] < 6/161 < more['q_bounds'][1]
    # only B changed with the correction; A = 6 is below B in all three cases, so the phrases are as before
    assert (_B(161, .9, .025, 1.65), _B(161, .9, .025, 3.69)) == (28, 35)


def test_too_few_counts_isolates_tested():
    ref = Reference((2, 4, 8, 16, 32), [1, 20, 12, 0, 0, 0], iid=True)
    r = report(ref, .9, design_effect=2)
    assert r['unresolved_type'] == 'too few isolates'
    # 0.9 ** (k / 2) <= 0.025 first holds at k = 71 isolates tested (35.5 effective): 38 more than the 33
    assert r['next_step'].startswith('test at least 38 more isolates')


@pytest.mark.parametrize('d', [0.5, 101, float('nan'), 'two'])
def test_design_effect_is_checked(d):
    with pytest.raises(ValidationError):
        report(Reference((1, 2), [5, 5, 0], iid=True), .9, design_effect=d)


def test_command_line(capsys):
    assert main(['analyse', str(EXAMPLES/'outcome_within_spain_2016_STR.json'), '--percentile', '0.9', '--design-effect', '1.65']) == 0
    assert 'design effect 1.65, effective n = 97.58' in ' '.join(capsys.readouterr().out.split())
    with pytest.raises(SystemExit):
        main(['certify', str(EXAMPLES/'certify_bdq.json'), '--design-effect', '2'])
