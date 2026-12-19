"""The report of an analysis: one model, three outputs (text, HTML fragment, HTML document).

``build_report(result, context)`` turns the result of ``analyse_table`` (or the list of results of a JSON request) into
the model, a JSON-serialisable dictionary whose keys are listed in ``shared.MODEL_KEYS``; ``render_text``,
``render_html_fragment`` and ``render_html_document`` only lay it out. Every human string comes from
``shared.REPORT_TEMPLATES`` and ``shared.TERMS``; this module chooses the template and fills it, and the page does the
same in JavaScript from the same embedded templates, so that the command line and the page give the same bytes.

The model is built only from the 3.0.0 fields of the result, ``advice``, ``problems``, ``notes`` and
``missing_worst_case``, and from the context: version, date (ISO), readings {name, sha256, pasted}, panels {name,
sha256, pasted, started_from} or None, confidence (alpha), design_effect, iid, by_names, percentiles (the requested p,
for a run in which every group was refused), reader (what the reader of the table found: columns, unused, unit_column,
drug_columns, by, panel_name, wide, rows, header, title_rows, and swin for a Sensititre SWIN export), declared ([panel, drug] pairs of the panel declaration as written), command (the
options for the "To reproduce" line, see ``reproduce_line``) and, for a JSON request, request (the request).

Figures (``figure_svg``, ``overview_svg``) are drawn from the numbers in the model with integer coordinates only (floor
division), from the element templates ``shared.SVG_TEMPLATES`` and the constants ``shared.FIGURE``.
"""
import re
import sys
import types
from collections import Counter

from . import shared
from .models import Reference
from .shared import (CSS, DOCUMENT_HEAD, DOCUMENT_TAIL, FIGURE as F, NB, REPORT_TEMPLATES as T, SVG_TEMPLATES as SVG,
                     escape_html as esc, fill, sanitise)
from .wording import NMAX, _W, _label, _spans, name as percentile_name, report as _wording_report

__all__ = ['build_report', 'render_text', 'render_html_fragment', 'render_html_document', 'figure_svg',
           'overview_svg', 'reproduce_line', 'paste_line', 'short_next', 'interval_text', 'italic_html', 'date_text', 'decision_kind', 'group_name', 'CSS',
           'DOCUMENT_HEAD', 'DOCUMENT_TAIL', 'missing_line', 'missing_sentence']

#: Kinds of a result, in the order of the summary; 'refused' is the kind of a refused group.
KINDS = ('within', 'above', 'too_few', 'above_u', 'unclear', 'no_decision')
#: Priority of the points of a group's "What not to conclude" (at most DONT_POINTS of them).
DONT_ORDER = ('above', 'too_few', 'unclear', 'above_u', 'within', 'no_decision')
DONT_POINTS = 3
#: Swatch class of each kind (the Fig 2 fill of the decision).
SWATCH = {'within': 'within', 'above': 'above', 'too_few': 'unresolved', 'above_u': 'unresolved',
          'unclear': 'unresolved'}
#: The width of the text report, and the rules of its sections.
WIDTH = 78
RULE = '=' * WIDTH
THIN = '-' * WIDTH
#: Above this many groups the text on standard output is the brief one.
BRIEF_GROUPS = 12

_BINOMIAL = re.compile(shared.PATTERNS['binomial'])


# ---------------------------------------------------------------- small helpers

def _t(key, **values):
    return fill(T[key], values)


def _plural(word, count):
    return T[f'{word}.one' if count == 1 else f'{word}.many']


def _join(items, last='join.and'):
    items = list(items)
    if len(items) <= 1:
        return ''.join(items)
    return T['join.comma'].join(items[:-1]) + T[last] + items[-1]


def _g(x):
    return format(x, 'g')


def date_text(iso):
    """An ISO date as "9 December 2026"."""
    year, month, day = (int(x) for x in iso.split('-'))
    return _t('date', day=day, month=shared.MONTHS[month - 1], year=year)


def level_text(alpha):
    return _t('level', percent=100 * (1 - 2 * alpha))


def italic_html(text):
    """HTML of a species or label with its leading binomial in italics: the first word when it is a
    capitalised word or an abbreviated genus, and the all-lower-case words after it up to a word of ROMAN_WORDS."""
    match = _BINOMIAL.match(text)
    if match is None:
        return esc(text)
    words = [match.group(1)]
    for word in match.group(2).split(' ')[1:]:
        if word in shared.ROMAN_WORDS:
            break
        words.append(word)
    head = ' '.join(words)
    return f'<i>{esc(head)}</i>{esc(text[len(head):])}'


def decision_kind(r):
    """within, above, too_few, above_u, unclear (within only after unclear readings are resolved) or no_decision."""
    if r['decision'] is None:
        return 'no_decision'
    if r['decision'] == 'within the panel':
        return 'within'
    if r['decision'] == 'above the panel':
        return 'above'
    if r['unresolved_type'] == 'too few isolates':
        return 'too_few'
    return 'unclear' if (r.get('advice') or {}).get('reread') is not None else 'above_u'


def group_name(cell):
    """Species, drug, "panel P" and "column value" of each grouping column, or the label of a JSON request."""
    if cell.get('label') is not None:
        return cell['label']
    parts = [cell['species'], cell['drug']]
    if cell['panel']:
        parts.append(_t('group.panel', panel=cell['panel']))
    parts += [_t('group.stratum', name=k, value=v) for k, v in cell['strata'].items()]
    return T['group.separator'].join(parts)


def _name_html(cell, text):
    if cell.get('label') is not None:
        return italic_html(text)
    rest = text[len(cell['species']):]
    return italic_html(cell['species']) + esc(rest)


def _short(cell):
    """Species and drug (and grouping values): the name of a group in the overview and the work list."""
    if cell.get('label') is not None:
        return cell['label']
    parts = [cell['species'], cell['drug']] + [_t('group.stratum', name=k, value=v) for k, v in cell['strata'].items()]
    return T['group.separator'].join(parts)


def _option(key, value):
    """One option of the "To reproduce" line, with a space before it."""
    return ' ' + shared.shell_option(T[key], value)


def reproduce_line(command):
    """The "To reproduce" line from the options of a run: readings, panels, panel_name, columns
    (role -> header, roles species, drug, panel), mic_column, ignore, wide, drug_columns, unit_column, by, sheet,
    percentiles, confidence (95 or 90), design_effect, iid. It never names --report, --table or --open. Every value is
    written so that a POSIX shell and Windows pass it unchanged (shared.shell_quote); a value that starts with - is
    joined to its option by =, and a readings file whose name starts with - is written as ./name."""
    o = []
    if command.get('panels'):
        o.append(_option('reproduce.panels', command['panels']))
    if command.get('panel_name') is not None:
        o.append(_option('reproduce.panel_name', command['panel_name']))
    for role in ('species', 'drug', 'panel'):
        header = (command.get('columns') or {}).get(role)
        if header is not None:
            o.append(_option('reproduce.column', _t('reproduce.column.value', role=role, header=header)))
    if command.get('mic_column') is not None:
        o.append(_option('reproduce.mic_column', command['mic_column']))
    for name in command.get('ignore') or []:
        o.append(_option('reproduce.ignore', name))
    if command.get('wide'):
        o.append(T['reproduce.wide'])
    for name in command.get('drug_columns') or []:
        o.append(_option('reproduce.drug_column', name))
    if command.get('unit_column') is not None:
        o.append(_option('reproduce.isolate_column', command['unit_column']))
    for name in command.get('by') or []:
        o.append(_option('reproduce.by', name))
    if command.get('sheet') is not None:
        o.append(_option('reproduce.sheet', command['sheet']))
    ps = sorted(command.get('percentiles') or shared.DEFAULT_PERCENTILES)
    if ps != sorted(shared.DEFAULT_PERCENTILES):
        o += [_t('reproduce.percentile', v=p) for p in ps]
    if command.get('confidence') == 90:
        o.append(T['reproduce.confidence'])
    if command.get('design_effect', 1) != 1:
        o.append(_t('reproduce.design_effect', v=command['design_effect']))
    if command.get('iid'):
        o.append(T['reproduce.iid'])
    readings = str(command['readings'])
    if readings.startswith('-'):
        readings = _t('reproduce.here', name=readings)
    return _t('reproduce.line', readings=shared.shell_quote(readings), options=''.join(o))


def _n_min(p, alpha, d, limit=NMAX):
    """The fewest isolates at which a group can be within the panel (as advice.n_min), None up to the limit."""
    return next((k for k in range(1, limit + 1) if _W(k, p, alpha, d) >= 0), None)


# ---------------------------------------------------------------- rows without a reading

#: The sentence of each outcome of the worst-case check of the rows without a reading (could_change: by the direction of
#: its change, with the numbers).
MISSING_SENTENCES = {'stays_within': ('missing.stays_within', 'missing.stays_within.value'),
                     'stays_above': ('missing.stays_above',), 'unresolved': ('missing.unresolved',),
                     'no_decision': ('missing.unresolved',)}
MISSING_CHANGE = {'above': 'missing.could_change.within', 'at_or_below': 'missing.could_change.above'}


def missing_sentence(result):
    """The sentence of one result of the worst-case check (a result of missing_worst_case of a cell): for an outcome
    could_change how many of the k must read above U (or at or below U) to change the decision, and the share of the
    n isolates read that did."""
    if result['outcome'] == 'could_change':
        c = result['change']
        return _t(MISSING_CHANGE[c['direction']], c=c['c'], k=c['k'], n=c['n'], u=_u_text([c['U']], c['unit']),
                  share=c['share']['text'])
    return T['join.space'].join(T[key] for key in MISSING_SENTENCES[result['outcome']])


def missing_line(check):
    """The line of a group with rows without a reading: "Missing readings: k, not counted in n." and the sentence of
    its outcome; when the percentiles (in ascending order) have different sentences, one sentence per set of them in
    the order of first appearance, each after its percentiles ("MIC90 and P95: ...")."""
    order, by_sentence = [], {}
    for r in sorted(check['results'], key=lambda r: r['p']):
        sentence = missing_sentence(r)
        if sentence not in by_sentence:
            by_sentence[sentence] = []
            order.append(sentence)
        by_sentence[sentence].append(r['quantile'])
    head = _t('missing.head', k=check['k'])
    if len(order) == 1:
        return head + T['join.space'] + order[0]
    return head + T['join.space'] + T['join.space'].join(_t('missing.for', qs=_join(by_sentence[x]), text=x)
                                                         for x in order)


def missing_row_text(check, quantile):
    """The text of the workbook's Missing readings column for one percentile of a group."""
    r = next(r for r in check['results'] if r['quantile'] == quantile)
    return _t('missing.head', k=check['k']) + T['join.space'] + missing_sentence(r)


# ---------------------------------------------------------------- the distribution of a group

def _distribution(reference, grid):
    """Readings per panel cell (0: at or below the lowest concentration, k: above U): the readings that lie exactly in
    a cell, A, M with the lowest cell an unclear reading may occupy, and the readings given only as a range below U
    (pooled: lowest and highest cell, count; equal spans added), with the cells they cover."""
    ref = Reference.from_intervals(reference['intervals']) if isinstance(reference, dict) else reference
    g = tuple(grid)
    k = len(g)
    low, high = _spans(ref, g)
    exact, m, m_low, pooled = [0] * (k + 1), 0, None, Counter()
    for (lo, count), (hi, _) in zip(low, high):
        if lo == hi:
            exact[lo] += count
        elif hi == k:
            m += count
            m_low = lo if m_low is None else min(m_low, lo)
        else:
            pooled[(lo, hi)] += count
    spans = [[lo, hi, c] for (lo, hi), c in sorted(pooled.items())]
    covered = sorted({j for lo, hi, _ in spans for j in range(lo, hi + 1)})
    return {'labels': [_label(j, g) for j in range(k + 1)], 'exact': exact[:k], 'A': exact[k], 'M': m,
            'm_low': m_low, 'pooled': spans, 'covered': covered}


# ---------------------------------------------------------------- one percentile block

def _u_text(grid, unit):
    return _t('u', u=grid[-1], unit=unit)


def interval_text(lo, hi):
    if lo is not None and lo.startswith('>'):
        return lo
    if lo is None and hi is None:
        return T['interval.open_both']
    if lo is None:
        return _t('interval.up_to', hi=hi)
    if hi is None:
        return _t('interval.open_above', lo=lo)
    return _t('interval.single', lo=lo) if lo == hi else _t('interval.both', lo=lo, hi=hi)


def _x_text(a, m, u):
    x = a + m
    return _t(('next.x.m.' if m else 'next.x.') + ('one' if x == 1 else 'many'), x=x, u=u)


def short_next(r, kind, u):
    """The short action: a sentence built from the advice numbers (never by parsing next_step); for within the
    verbatim 3.0.0 next step ("none")."""
    adv, q = r['advice'], r['quantile']
    if kind == 'within':
        return r['next_step']
    if kind == 'above':
        return _t('next.above', u=u)
    if kind == 'no_decision':
        return T['next.no_decision']
    if kind == 'too_few':
        projection = adv.get('projection')
        if projection is not None:
            values = {'share': projection['share'], 'k': projection['above'], 'q': q}
            if adv['extra'] is None:
                return _t('next.too_few.projection.more', limit=adv['limit'], **values)
            return _t('next.too_few.projection', need=adv['need'], extra=adv['extra'], u=u, **values)
        if adv['extra'] is None:
            return _t('next.too_few.more', n_limit=adv['limit'] - r['n'], q=q)
        return _t('next.too_few', extra=adv['extra'], u=u, q=q)
    if kind == 'unclear':
        return _t('next.unclear', m=r['M'], q=q, r=adv['reread'], u=u)
    text = _t('next.above_u.panel', x_text=_x_text(r['A'], r['M'], u), q=q, wider=adv['wider'])
    if adv['share_within'] is not None:
        text += _t('next.above_u.share_within', share=adv['share'], k=adv['share_within'], q=q)
    elif adv['share_above'] is not None:
        text += _t('next.above_u.share_above', share=adv['share'], k=adv['share_above'], q=q)
    return text


def _same_words(a, b):
    """Two sentences are the same after case, a final full stop and white space are set aside."""
    def norm(text):
        return ' '.join(text.replace(NB, ' ').split()).rstrip('.').casefold()
    return norm(a) == norm(b)


def _check(rs, kind, n, u, d):
    """The check sentence of a block: the two counts of the rule for its percentiles at the settings of the run (at 95%
    and D = 1 those of Table 2 of the article), and what the readings did."""
    a, m = rs[0]['A'], rs[0]['M']
    design = _t('check.design', d=d) if d != 1 else ''
    lead = _t('check.with', n=n, isolate_w=_plural('isolate', n), design=design)
    if kind in ('within', 'above'):
        parts = [_t(f'check.{kind}.{"first" if i == 0 else "next"}', q=r['quantile'], u=u,
                    w=r['advice']['within_max'], b=r['advice']['above_min']) for i, r in enumerate(rs)]
        x = a + m if kind == 'within' else a
        did = T['check.did.none'] if x == 0 else _t('check.did', x=x)
        if kind == 'within' and m:
            did = _t('check.did.m', a=a, m=m, were_was=_plural('was', m))
        return lead + _join(parts) + did
    r = rs[0]
    adv = r['advice']
    if kind == 'too_few':
        if adv['above_min'] is None:
            above = _t('check.too_few.no_above', n=n, isolate_w=_plural('isolate', n))
        else:
            there = T['there.none'] if a == 0 else T['there.one'] if a == 1 else _t('there.many', a=a)
            above = _t('check.too_few.above', b=adv['above_min'], u=u, there=there)
        if adv['n_min'] is None:
            return _t('check.too_few.no_within', limit=adv['limit'], q=r['quantile'], above=above)
        need, x = '', a + m
        if x > 0 and adv['need'] != adv['n_min']:
            suffix = ('.m' if m else '') + ('.one' if x == 1 else '')
            if adv['need'] is None:
                need = _t('check.too_few.need.more' + suffix, x=x, u=u, limit=adv['limit'])
            else:
                need = _t('check.too_few.need' + suffix, x=x, u=u, need=adv['need'])
        return _t('check.too_few', n_min=adv['n_min'], need=need, above=above)
    values = {'q': r['quantile'], 'u': u, 'w': adv['within_max'], 'b': adv['above_min'], 'n': n}
    body = fill(T['check.both' if adv['above_min'] is not None else 'check.both.no_above'], values)
    did = _t('check.did.m', a=a, m=m, were_was=_plural('was', m)) if m else _t('check.did', x=a)
    return lead + body + did


def _meaning(rs, kind, n, u, level):
    qs = _join(r['quantile'] for r in rs)
    many = 'many' if len(rs) > 1 else 'one'
    if kind == 'too_few':
        values = {'n': n, 'isolate_w': _plural('isolate', n), 'is_are': _plural('is', n), 'qs': qs}
        a, b = rs[0]['A'], rs[0]['advice']['above_min']
        if b is None:
            return _t('meaning.too_few.no_above', **values)
        return _t('meaning.too_few.above', a=a, is_are_a=_plural('is', a), b=b, is_are_b=_plural('is', b), u=u,
                  it=T['it.' + many], **values)
    if kind == 'unclear':
        m = rs[0]['M']
        m_text = T['meaning.unclear.m.one'] if m == 1 else _t('meaning.unclear.m.many', m=m)
        return _t('meaning.unclear.' + many, qs=qs, m_text=m_text, u=u)
    if kind == 'above_u':
        return _t('meaning.above_u.' + ('m.' if rs[0]['M'] else '') + many, qs=qs, u=u)
    return _t(f'meaning.{kind}.' + many, qs=qs, u=u, level=level)


def _sample_line(r, dist, unit):
    """The sample value of an unresolved or undecided result, labelled so that it cannot be taken as the answer."""
    values = {'n': r['n'], 'a': r['A'], 'm': r['M'], 'q': r['quantile'], 'unit': unit,
              'isolate_w': _plural('isolate', r['n'])}
    if r['sample'] is not None:
        return _t('sample.label', sample=r['sample'], **values)
    if r['M']:
        return _t('sample.none', **values)
    return _t('sample.none.pooled', **values)


def _projection(r, kind, u):
    adv = r['advice']
    if kind != 'too_few' or adv.get('projection') is None:
        return None
    values = {'share': adv['projection']['share'], 'share_limit': round(100 * (1 - r['p'])),
              'k': adv['projection']['above'], 'q': r['quantile'], 'u': u, 'extra': adv['extra']}
    return fill(T['projection.too_few' if adv['extra'] is not None else 'projection.too_few.short'], values)


def _blocks(results, n, u, d, dist, unit, level):
    """Percentile blocks of a group: percentiles with the same kind, report_as and next_step (and, without a decision,
    the same sample value) are one block, in ascending order of the percentile. Above the panel next_step is left out:
    its numbers differ between percentiles, and the block gives the next_step of each one."""
    order, merged = [], {}
    for r in results:
        kind = decision_kind(r)
        key = (kind, r['report_as'], None if kind == 'above' else r['next_step'], r['sample'] if kind == 'no_decision' else None)
        if key not in merged:
            merged[key] = []
            order.append(key)
        merged[key].append(r)
    out = []
    for key in order:
        rs = merged[key]
        kind, r = key[0], rs[0]
        block = {'qs': _join(x['quantile'] for x in rs), 'kind': kind, 'quantiles': [x['quantile'] for x in rs],
                 'head': None, 'report': [], 'decision': None, 'decision_text': None, 'meaning': None, 'check': None,
                 'projection': None, 'next': short_next(r, kind, u), 'full': None}
        if kind in ('within', 'above'):
            block['head'] = r['report_as']
        else:
            block['head'] = T['value.no_decision' if kind == 'no_decision' else 'value.not_determined']
            block['report'].append(_sample_line(r, dist, unit))
            if kind != 'no_decision':
                block['report'].append(_t('field', label=T['pct.label.full'], text=r['report_as']))
        if kind != 'no_decision':
            block.update(decision=T['decision.' + kind], decision_text=T['decision.text.' + kind],
                         meaning=_meaning(rs, kind, n, u, level), check=_check(rs, kind, n, u, d),
                         projection=_projection(r, kind, u))
            full = '; '.join(dict.fromkeys(x['next_step'] for x in rs))
            if not _same_words(block['next'], full):
                block['full'] = full
        out.append(block)
    return out


def _dont(blocks, n, u, grid, level, dist, unit):
    """The group's "What not to conclude": one point per kind present, in DONT_ORDER, at most DONT_POINTS."""
    first = {}
    for b in blocks:
        first.setdefault(b['kind'], b)
    points = []
    for kind in DONT_ORDER:
        if kind not in first or len(points) == DONT_POINTS:
            continue
        b = first[kind]
        values = {'q': b['qs'], 'u': u, 'u_plain': _g(grid[-1]), 'n': n, 'level': level}
        if kind == 'too_few':
            sample = b['sample']
            if sample is not None:
                values['sample_text'] = _t('group.dont.sample', sample=sample, unit=unit)
            else:
                values['sample_text'] = T['group.dont.sample.none' if b['M'] else 'group.dont.sample.pooled']
        if kind == 'unclear':
            values['m'] = b['M']
        key = 'group.dont.' + kind
        if kind == 'above_u' and b['sample'] is not None and b['sample'] != '>' + values['u_plain']:
            key += '.sample'
            values.update(sample=b['sample'], unit=unit)
        points.append(fill(T[key], values))
    return points


# ---------------------------------------------------------------- the cells of a result

def _cells(result, context):
    """The cells of a result: a table result as it is, or a JSON request's list of results as one group (with the
    request's label, grid and reference)."""
    if isinstance(result, dict):
        return 'table', result['cells']
    from .request import load_ref
    request = context['request']
    reference = load_ref(request['reference'])
    first = result[0]
    cell = {'label': first['label'] if first.get('label') else T['request.name'], 'species': '', 'drug': '', 'panel': '',
            'strata': {}, 'status': 'ANALYSED' if first.get('iid') else 'IID_NOT_DECLARED', 'reason': None,
            'n': first['n'], 'n_input_rows': first['n'], 'missing_readings': 0, 'duplicates_removed': 0,
            'results': result, 'grid': list(request.get('grid', reference.thresholds)), 'reference': reference,
            'problems': [], 'notes': []}
    return 'request', [cell]


def _result_list(results):
    return sorted(results, key=lambda r: r['p'])


# ---------------------------------------------------------------- the model

def build_report(result, context):
    """The model of a report (keys in shared.MODEL_KEYS; see the module docstring for the context)."""
    kind, cells = _cells(result, context)
    alpha, d, iid = context.get('confidence', .025), context.get('design_effect', 1), bool(context.get('iid', False))
    level = level_text(alpha)
    ps = sorted({r['p']: r['quantile'] for c in cells for r in c['results']}.items())
    if not ps:
        ps = [(p, percentile_name(p)) for p in sorted(context.get('percentiles') or shared.DEFAULT_PERCENTILES)]
    names = [q for _, q in ps]
    lead = shared.LEAD_PERCENTILE if shared.LEAD_PERCENTILE in names else names[0]
    qs_all = _join(names)
    reader = context.get('reader') or {}
    ng = len(cells)
    rows = reader.get('rows', sum(c['n_input_rows'] for c in cells))
    model = {'version': context['version'], 'date': context['date'], 'date_text': date_text(context['date']),
             'kind': kind, 'lead': lead, 'level': level, 'iid': iid, 'ps': names}

    groups = []
    for number, cell in enumerate(cells, start=1):
        results = _result_list(cell['results'])
        name = group_name(cell)
        grid = cell.get('grid')
        unit = results[0]['unit'] if results else 'mg/L'
        u = _u_text(grid, unit) if grid else None
        g = {'number': number, 'name': name, 'name_html': _name_html(cell, name), 'short': _short(cell),
             'refused': cell['status'] == 'REFUSED', 'grid': list(grid) if grid else None, 'u': u, 'tested': None,
             'n': cell['n'], 'counts': None, 'panel_line': None, 'rows': None, 'refused_line': None, 'dist': None,
             'figure_notes': [], 'strips': [], 'blocks': [], 'dont': [],
             'missing_line': (cell.get('missing_worst_case') or {}).get('line')}
        g['short_html'] = _name_html(cell, g['short'])
        if grid:
            g['tested'] = _g(grid[0]) if len(grid) == 1 else _t('tested.range', low=_g(grid[0]), high=_g(grid[-1]))
            listed = _join(_g(x) for x in grid)
            g['panel_line'] = (_t('panel.named', panel=cell['panel'], drug=cell['drug'], list=listed, u=u)
                               if cell['panel'] else _t('panel.unnamed', list=listed, u=u))
        if kind == 'table':
            dups = cell['duplicates_removed']
            if reader.get('swin'):
                g['rows'] = _t('rows.swin', rows=cell['n_input_rows'], missing=cell['missing_readings'], dups=dups,
                               test_w=_plural('test', dups))
            elif reader.get('unit_column'):
                g['rows'] = _t('rows.unit', rows=cell['n_input_rows'], missing=cell['missing_readings'], dups=dups,
                               row_w=_plural('row', dups), column=reader['unit_column'])
            else:
                g['rows'] = _t('rows.nounit', rows=cell['n_input_rows'], missing=cell['missing_readings'])
        else:
            g['rows'] = _t('rows.request', name=(context.get('readings') or {}).get('name', ''))
        if g['refused']:
            g['refused_line'] = T['refused.line']
        if results:
            r0 = results[0]
            n, a, m = r0['n'], r0['A'], r0['M']
            values = {'n': n, 'a': a, 'm': m, 'u': u, 'isolate_w': _plural('isolate', n)}
            g['counts'] = (_t('counts.design', d=d, ne=r0['effective_n'], **values) if d != 1 else
                           fill(T['counts'], values))
            dist = g['dist'] = _distribution(cell['reference'], grid)
            if dist['M']:
                cells_text = _join(dist['labels'][dist['m_low']:], 'join.or')
                g['figure_notes'].append(_t('dist.unclear.one', cells=cells_text) if dist['M'] == 1 else
                                         _t('dist.unclear.many', m=dist['M'], cells=cells_text))
            for lo, hi, count in dist['pooled']:
                g['figure_notes'].append(
                    _t('dist.pooled.low', count=count, hi=dist['labels'][hi]) if lo == 0 else
                    _t('dist.pooled.range', count=count, lo=dist['labels'][lo], hi=dist['labels'][hi]))
            for r in results:
                if r['decision'] is not None:
                    labels = dist['labels']
                    g['strips'].append({'q': r['quantile'], 'kind': decision_kind(r),
                                        'lo': None if r['interval_lower'] is None else labels.index(r['interval_lower']),
                                        'hi': None if r['interval_upper'] is None else labels.index(r['interval_upper']),
                                        'sample': None if r['sample'] is None else labels.index(r['sample'])})
            g['blocks'] = _blocks(results, n, u, d, g['dist'], unit, level)
            for b, rs in zip(g['blocks'], _block_results(results)):
                b['sample'], b['M'] = rs['sample'], rs['M']
            g['dont'] = _dont(g['blocks'], n, u, grid, level, g['dist'], unit)
            for b in g['blocks']:
                del b['sample'], b['M']
        groups.append((g, cell, results))
    model['groups'] = [g for g, _, _ in groups]
    model['kmax'] = max((len(g['grid']) for g in model['groups'] if g['grid']), default=1)

    # header
    readings = context.get('readings') or {}
    panels = context.get('panels')
    header = []
    if kind == 'table':
        text = _t('readings.pasted' if readings.get('pasted') else 'readings.file', name=readings.get('name', ''),
                  rows=rows, row_w=_plural('row', rows), groups=ng, group_w=_plural('group', ng))
        lines = [text]
        if readings.get('sha256'):
            lines.append(_t('sha.text' if readings.get('pasted') else 'sha.file', sha=readings['sha256']))
        header.append({'label': T['label.readings'], 'lines': lines})
        if panels:
            if panels.get('pasted'):
                lines = [_t('panels.edited', name=panels['started_from']) if panels.get('started_from') else
                         T['panels.typed']]
            else:
                lines = [_t('panels.file', name=panels['name'])]
                if panels.get('sha256'):
                    lines.append(_t('sha.file', sha=panels['sha256']))
            header.append({'label': T['label.panels'], 'lines': lines})
    else:
        lines = [_t('request.one', name=readings.get('name', ''))]
        if readings.get('sha256'):
            lines.append(_t('sha.file', sha=readings['sha256']))
        header.append({'label': T['label.request'], 'lines': lines})
    tested = _tested_lines(kind, groups)
    if tested:
        header.append({'label': T['label.tested'], 'lines': tested})
    if kind == 'table' and (reader.get('columns') is not None or reader.get('swin')):
        header.append({'label': T['label.columns'], 'lines': [_columns_line(reader)]})
    design = _t('settings.d', d=d) if d != 1 else T['settings.d1']
    header.append({'label': T['label.settings'], 'lines': [_t('settings', level=level, design=design, qs=qs_all)]})
    isolates = (T['isolates.not_declared'] if not iid else _t('isolates.declared.design', d=d) if d != 1 else
                T['isolates.declared'])
    header.append({'label': T['label.isolates'], 'lines': [isolates]})
    if context.get('command'):
        header.append({'label': T['label.reproduce'], 'lines': [reproduce_line(context['command'])]})
    header.append({'label': T['label.software'], 'lines': [_t('software', version=context['version'])]})
    model['header'] = {'subtitle': _t('subtitle.' + ('one' if len(names) == 1 else 'many'), qs=qs_all),
                       'rows': header}
    title_name = readings.get('name', '') if kind == 'table' else model['groups'][0]['name']
    model['title'] = _t('document.title', name=title_name, date=model['date_text'])

    model['summary'] = _summary(model, groups, kind, iid, rows, lead, names, level)
    model['problems'] = _problems(groups, kind)
    model['notes'] = _notes(groups, reader) if kind == 'table' else None
    model['terms'] = _terms(ps, lead, level, alpha, d, any(g['missing_line'] for g in model['groups']))
    model['paste'] = _paste(groups, iid, names, level, d, context['version'])
    model['record'] = {'lines': _record(kind, reader, context, groups)}
    model['note'] = shared.NOTE
    return model


def _block_results(results):
    """For each block of a group (same merging as _blocks), the sample and M of its first result."""
    seen, out = set(), []
    for r in results:
        kind = decision_kind(r)
        key = (kind, r['report_as'], r['next_step'], r['sample'] if kind == 'no_decision' else None)
        if key not in seen:
            seen.add(key)
            out.append({'sample': r['sample'], 'M': r['M']})
    return out


def _tested_lines(kind, groups):
    """The tested concentrations of each panel: "{panel}: {drug} {list} (U {u}), ...", one line per panel."""
    if kind == 'request':
        g = groups[0][0]
        return [_t('tested.request', list=T['join.space'].join(_g(x) for x in g['grid']), u=_g(g['grid'][-1]))]
    panels, seen = {}, set()
    for g, cell, _ in groups:
        key = (cell['panel'].strip().casefold(), cell['drug'].strip().casefold())
        if g['grid'] and key not in seen:
            seen.add(key)
            panels.setdefault(cell['panel'], []).append(_t('tested.drug', drug=cell['drug'],
                                                            list=T['join.space'].join(_g(x) for x in g['grid']),
                                                            u=_g(g['grid'][-1])))
    return [(_t('tested.line', panel=p, drugs=T['join.comma'].join(d)) if p else
             _t('tested.line.nopanel', drugs=T['join.comma'].join(d))) for p, d in panels.items()]


def _normalised(name):
    return ' '.join(name.replace('_', ' ').split()).casefold()


def _columns_line(reader):
    """The Columns line: the header used for each role (with "as role" when it is not the role's own name), then the
    panel, the grouping, the isolate column, the unused columns and the title rows; for a Sensititre SWIN export its
    layout, encoding, separator and the columns of isolate, species, panel and test time."""
    if reader.get('swin'):
        swin = reader['swin']
        encoding = (T['source.pasted'] if swin['encoding'] == 'pasted' else shared.SWIN['encodings'][swin['encoding']])
        values = dict(swin['positions'], encoding=encoding, separator=T['separator.' + swin['separator']],
                      name=reader.get('panel_name'))
        return fill(T['columns.swin.' + swin['layout']], values)
    columns = reader['columns']
    parts = []
    for role in shared.ROLES:
        header = columns.get(role)
        if header is not None:
            parts.append(header if _normalised(header) == role else
                         _t('columns.as', header=header, role=T['role.' + role]))
    text = T['join.comma'].join(parts)
    if reader.get('wide'):
        text += _t('columns.wide', names=_join(reader.get('drug_columns') or []))
    if 'panel' not in columns:
        text += (_t('columns.panel_name', name=reader['panel_name']) if reader.get('panel_name') is not None else
                 T['columns.nopanel'])
    if reader.get('by'):
        text += _t('columns.split', names=_join(reader['by']))
    if reader.get('unit_column'):
        text += _t('columns.unit', name=reader['unit_column'])
    if reader.get('unused'):
        text += _t('columns.unused', names=_join(reader['unused']))
    title = reader.get('title_rows') or 0
    if title:
        text += (_t('columns.title_rows.one', header=title + 1) if title == 1 else
                 _t('columns.title_rows.many', last=title, header=title + 1))
    return text


def _lead_result(results, lead):
    return next((r for r in results if r['quantile'] == lead), results[0] if results else None)


def _summary(model, groups, kind, iid, rows, lead, names, level):
    ng = len(groups)
    refused = sum(g['refused'] for g, _, _ in groups)
    analysed = ng - refused
    if kind == 'request':
        sentence = T['summary.request.one']
    elif refused == ng:
        sentence = (_t('summary.all_refused.one', rows=rows, row_w=_plural('row', rows)) if ng == 1 else
                    _t('summary.all_refused.many', groups=ng, rows=rows, row_w=_plural('row', rows)))
    elif refused:
        sentence = _t('summary.some_refused', analysed=analysed, groups=ng, rows=rows, row_w=_plural('row', rows),
                      refused=refused)
    else:
        sentence = _t('summary.no_iid' if not iid else 'summary.all', groups=ng, group_w=_plural('group', ng),
                      rows=rows, row_w=_plural('row', rows))
    summary = {'sentence': sentence, 'decisions': None, 'lead_rows': [], 'overview': None, 'work': None,
               'dont': [T['dont.no_iid']] if analysed and not iid else []}
    if iid and ng > 1 and analysed:
        table = []
        for q in names:
            counts = Counter(decision_kind(r) for _, _, results in groups for r in results if r['quantile'] == q)
            table.append([q, counts['within'], counts['above'], counts['too_few'],
                          counts['above_u'] + counts['unclear'], refused])
        summary['decisions'] = table
    overview = []
    for g, cell, results in groups:
        row = {'number': g['number'], 'name': g['name'], 'name_html': g['name_html'], 'tested': g['tested'],
               'undeclared': cell.get('reason') == 'PANEL_NOT_DECLARED',
               'n': None, 'A': None, 'M': None, 'kind': 'refused', 'value': T['value.not_analysed'], 'sample': None,
               'interval': None, 'decision': T['decision.refused'], 'next': T['next.refused'],
               'value_text': T['value.not_analysed']}
        if not g['refused']:
            r = _lead_result(results, lead)
            k = decision_kind(r)
            row.update(n=r['n'], A=r['A'], M=r['M'], kind=k, decision=T['decision.' + k], next=short_next(r, k, g['u']))
            if k == 'no_decision':
                row.update(decision=T['decision.no_decision.table'], next=T['next.no_decision.short'])
            if k == 'within':
                row['value'] = r['sample'] if r['sample'] is not None else T['value.within_no_sample']
                row['interval'] = interval_text(r['interval_lower'], r['interval_upper'])
                row['value_text'] = r['report_as']
            elif k == 'above':
                row['value'] = '>' + _g(g['grid'][-1])
                row['value_text'] = r['report_as']
            else:
                row['value'] = row['value_text'] = T['value.no_decision' if k == 'no_decision' else
                                                     'value.not_determined']
                row['sample'] = (_t('value.sample.short', q=r['quantile'], sample=r['sample'], n=r['n'])
                                 if r['sample'] is not None else _t('value.sample.none', n=r['n']))
            if k != 'no_decision' and g['dist'] is not None:
                strip = next(s for s in g['strips'] if s['q'] == r['quantile'])
                overview.append({'number': g['number'], 'short': g['short'], 'short_html': g['short_html'],
                                 'k': len(g['grid']), 'labels': g['dist']['labels'], 'strip': strip, 'kind': k,
                                 'decision': T['decision.' + k],
                                 'interval': interval_text(r['interval_lower'], r['interval_upper'])})
        summary['lead_rows'].append(row)
    summary['overview'] = overview if iid and overview else None
    summary['work'] = _work(groups, iid)
    return summary


def _work(groups, iid):
    """The work list: what resolves each result, grouped by remedy."""
    remedies = {'missing': [], 'isolates': [], 'panel': [], 'reread': [], 'declare': [], 'fix': []}
    for g, cell, results in groups:
        if g['refused']:
            remedies['fix'].append(('group', g, None, T['work.fix.item']))
            continue
        per = {key: [] for key in remedies}
        check = cell.get('missing_worst_case')
        outcomes = {x['quantile']: x['outcome'] for x in check['results']} if check else {}
        for r in results:
            k = decision_kind(r)
            adv = r['advice']
            if outcomes.get(r['quantile']) == 'could_change':
                per['missing'].append((r['quantile'], _t('work.missing.item', k=check['k'])))
            if k == 'too_few':
                projection = adv.get('projection')
                if projection is not None:
                    text = _t('work.isolates.projection', more=projection['above'] - r['n'], k=projection['above'],
                              u=g['u'], share=projection['share'])
                elif adv['extra'] is not None:
                    text = _t('work.isolates.extra', extra=adv['extra'], need=adv['need'], u=g['u'])
                else:
                    text = _t('work.isolates.more', n_limit=adv['limit'] - r['n'])
                per['isolates'].append((r['quantile'], text))
            elif k == 'above_u':
                per['panel'].append((r['quantile'], _t('work.panel.retest', x_text=_x_text(r['A'], r['M'], g['u']))))
                if adv['share_within'] is not None:
                    key, total, share = ('work.isolates.share.m' if r['M'] else 'work.isolates.share',
                                         adv['share_within'], adv['share'])
                else:
                    key, total, share = 'work.isolates.share', adv['share_above'], r['A'] / r['n']
                if total is not None:
                    per['isolates'].append((r['quantile'], _t(key, more=total - r['n'], k=total, u=g['u'],
                                                               share=share)))
            elif k == 'unclear':
                per['reread'].append((r['quantile'], _t('work.reread.item', m=r['M'])))
            elif k == 'no_decision':
                per['declare'].append((r['quantile'], T['work.declare.item']))
        for key, items in per.items():
            merged = {}
            for q, text in items:
                merged.setdefault(text, []).append(q)
            for text, qs in merged.items():
                remedies[key].append(('item', g, _join(qs), text))
    out = []
    for key, items in remedies.items():
        if items:
            lines = []
            for form, g, qs, text in items:
                if form == 'group':
                    plain = _t('work.item.group', number=g['number'], name=g['short'], text=text)
                    html = esc(_t('work.item.group', number=g['number'], name='\x00', text=text)).replace(
                        '\x00', g['short_html'])
                else:
                    plain = _t('work.item', number=g['number'], name=g['short'], qs=qs, text=text)
                    html = esc(_t('work.item', number=g['number'], name='\x00', qs=qs, text=text)).replace(
                        '\x00', g['short_html'])
                lines.append({'text': plain, 'html': html})
            out.append({'title': T['work.' + key], 'items': lines})
    return {'title': T['work.title'], 'groups': out, 'none': None if out else T['work.none']}


def _entries(records):
    """Problem records shown as entries: rows with the same code, column and reading are one entry; at most
    SHOWN_PROBLEMS entries per code, then the number of further problems with that code."""
    from . import messages
    order, grouped = [], {}
    for rec in records:
        key = (rec['code'], rec['column'], rec['reading']) if rec['row'] is not None else (id(rec),)
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        grouped[key].append(rec)
    out, shown, hidden = [], Counter(), Counter()
    for key in order:
        recs = grouped[key]
        code = recs[0]['code']
        if shown[code] >= shared.SHOWN_PROBLEMS:
            hidden[code] += len(recs)
            continue
        shown[code] += 1
        text = recs[0]['message']
        if len(recs) > 1:
            column = None if code in messages.ROW_ONLY else recs[0]['column']
            prefix = messages.where(recs[0]['row'], column)
            body = text[len(prefix):] if text.startswith(prefix) else text
            rows = [x['row'] for x in recs]
            listed = rows[:shared.LISTED_ROWS]
            text = messages.where_rows(listed, column, len(rows) - len(listed)) + body
        out.append(text)
    for code, k in hidden.items():
        out.append(_t('problems.more', k=k))
    return out


def _problems(groups, kind):
    refused = [(g, cell) for g, cell, _ in groups if g['refused']]
    problems = {'none': None, 'count': None, 'groups': []}
    if not refused:
        if kind == 'request':
            problems['none'] = T['problems.none.request']
        else:
            has_notes = any(cell.get('notes') for _, cell, _ in groups)
            problems['none'] = T['problems.none.notes' if has_notes else 'problems.none.table']
        return problems
    k = len(refused)
    row_problems = len({(g['number'], p['row']) for g, cell in refused for p in cell.get('problems') or []
                        if p['row'] is not None})
    problems['count'] = (_t('problems.count', refused=k, group_w=_plural('group', k), rows=row_problems,
                            row_w=_plural('row', row_problems)) if row_problems else
                         _t('problems.count.group', refused=k, group_w=_plural('group', k)))
    for g, cell in refused:
        bad = len({p['row'] for p in cell.get('problems') or [] if p['row'] is not None})
        others = None
        if bad:
            rest = _group_rows(cell) - bad
            if rest > 0:
                others = T['problems.others.one'] if rest == 1 else _t('problems.others.many', k=rest)
        problems['groups'].append({
            'title': _t('problems.group', name=g['name']),
            'title_html': esc(_t('problems.group', name='\x00')).replace('\x00', g['name_html']),
            'messages': _entries(cell.get('problems') or []), 'others': others,
            'code': _t('problems.code', code=cell['reason'])})
    return problems


def _rows_text(rows):
    listed = [f'{r:,}' for r in rows[:shared.LISTED_ROWS]]
    if len(rows) == 1:
        return _t('rows.one', row=rows[0])
    if len(rows) > shared.LISTED_ROWS:
        return _t('rows.many', list=_t('rows.more', list=T['join.comma'].join(listed), k=len(rows) - len(listed)))
    return _t('rows.many', list=_join(listed))


def _group_rows(cell):
    """The rows of a group. n_input_rows counts an isolate refused with RETEST_ORDER_UNKNOWN once (one problem per
    isolate, as the reason "RETEST_ORDER_UNKNOWN:k" says); each of its rows has a record and is counted here."""
    retests = {p['row'] for p in cell.get('problems') or [] if p['code'] == 'RETEST_ORDER_UNKNOWN'}
    if not retests:
        return cell['n_input_rows']
    counts = dict(part.split(':') for part in cell['reason'].split(', '))
    return cell['n_input_rows'] - int(counts['RETEST_ORDER_UNKNOWN']) + len(retests)


def _isolate_notes(reader, groups):
    """A column not used that may name the isolates (the reader's isolate_hints): what to add so that each isolate is
    counted once, and the first value that repeats within a group, with its rows."""
    out = []
    for hint in reader.get('isolate_hints') or []:
        text = _t('notes.isolate', column=hint['column'],
                  option=shared.shell_option(T['reproduce.isolate_column'], hint['column']))
        html = esc(text)
        if hint['value'] is not None:
            g = groups[hint['group']][0]
            rows = hint['rows']
            listed = [f'{r:,}' for r in rows[:shared.LISTED_ROWS]]
            listed = (_join(listed) if len(rows) == len(listed) else
                      _t('rows.more', list=T['join.comma'].join(listed), k=len(rows) - len(listed)))
            values = {'value': hint['value'], 'rows': _t('notes.isolate.rows', list=listed),
                      'times': T['notes.isolate.twice'] if len(rows) == 2 else _t('notes.isolate.times', k=len(rows))}
            text += _t('notes.isolate.repeat', group=g['short'], **values)
            html += esc(_t('notes.isolate.repeat', group='\x00', **values)).replace('\x00', g['short_html'])
        out.append({'text': text, 'html': html})
    return out


#: The kinds of the notes of a group, in the order of the report; the rows without a reading follow them.
NOTE_KINDS = ('duplicate', 'empty_first', 'retest', 'retest_lost', 'retest_same_time')


def _notes(groups, reader):
    from .messages import note_text
    out = []
    for g, cell, _ in groups:
        notes = cell.get('notes') or []
        if not notes:
            continue
        lines = []
        for kind in NOTE_KINDS:
            items = [n for n in notes if n['kind'] == kind]
            lines += [note_text(n) for n in items[:shared.LISTED_ROWS]]
            if len(items) > shared.LISTED_ROWS:
                lines.append(_t('notes.more', k=len(items) - shared.LISTED_ROWS))
        missing = [n['row'] for n in notes if n['kind'] == 'missing']
        if missing:
            lines.append(_t('notes.missing', rows=_rows_text(missing)))
        out.append({'title': _t('notes.group', name=g['name']),
                    'title_html': esc(_t('notes.group', name='\x00')).replace('\x00', g['name_html']), 'lines': lines})
    return {'none': None if out else T['notes.none'], 'groups': out, 'isolate': _isolate_notes(reader, groups)}


def _terms(ps, lead, level, alpha, d, missing=False):
    mins = []
    for i, (p, q) in enumerate(ps):
        n_min = _n_min(p, alpha, d)
        key = ('minimum.first' if i == 0 else 'minimum.next') + ('.none' if n_min is None else '')
        mins.append(_t(key, n=n_min if n_min is not None else 0, q=q, limit=NMAX))
    lead_p = next(p for p, q in ps if q == lead)
    values = {'level': level, 'share': _t('share.limit', share=100 * (1 - lead_p)), 'lead': lead,
              'minimums': _join(mins), 'design': _t('terms.design.more', d=d) if d != 1 else ''}
    return [[fill(term, values), fill(text, values)] for term, text in shared.TERMS
            if not (term in shared.TERMS_WITH_DESIGN_EFFECT and d == 1)
            and not (term in shared.TERMS_WITH_MISSING and not missing)]


def _paste(groups, iid, names, level, d, version):
    analysed = [x for x in groups if not x[0]['refused']]
    paste = {'methods': None, 'refs': None, 'lines': [], 'none': None}
    if not analysed:
        paste['none'] = T['paste.none']
        return paste
    if iid:
        who = _t('paste.methods.design', d=d) if d != 1 else T['paste.methods.iid']
        paste['methods'] = _t('paste.methods', qs=_join(names), was_were=_plural('was', len(names)), level=level, who=who)
        paste['refs'] = [T['paste.ref1'], _t('paste.ref2', version=version)]
    else:
        paste['methods'] = T['paste.methods.none']
    for g, cell, results in groups:
        if g['refused']:
            paste['lines'].append(paste_line(g, None))
            continue
        paste['lines'] += [paste_line(g, r) for r in results]
    return paste


def paste_line(g, r):
    """The line to paste for one group (model) and one result (None for a refused group): text and HTML."""
    if r is None:
        return {'text': _t('paste.line.refused', name=g['name']),
                'html': esc(_t('paste.line.refused', name='\x00')).replace('\x00', g['name_html'])}
    k = decision_kind(r)
    values = {'n': r['n'], 'a': r['A'], 'm': r['M'], 'q': r['quantile'], 'unit': r['unit']}
    if k == 'no_decision':
        values['sample_text'] = (_t('paste.sample', sample=r['sample'], unit=r['unit']) if r['sample'] is not None
                                 else T['paste.sample.none'])
        template = T['paste.line.no_decision']
    else:
        if k in ('within', 'above'):
            phrase = _t('phrase.' + k, q=r['quantile'], report_as=r['report_as'])
        elif k == 'too_few':
            adv = r['advice']
            need = _t('phrase.need', n=adv['need']) if adv['need'] is not None else _t('phrase.need.more', n=adv['limit'])
            sample = _t('phrase.too_few.sample', sample=r['sample'], unit=r['unit']) if r['sample'] is not None else ''
            phrase = _t('phrase.too_few', q=r['quantile'], need=need, sample=sample)
        elif k == 'above_u':
            phrase = _t('phrase.above_u', q=r['quantile'], a=r['A'], n=r['n'], u=g['u'])
        else:
            phrase = _t('phrase.unclear', q=r['quantile'], m=r['M'])
        values['phrase'] = phrase
        template = T['paste.line']
    return {'text': fill(template, dict(values, name=g['name'])),
            'html': esc(fill(template, dict(values, name='\x00'))).replace('\x00', g['name_html'])}


def _record(kind, reader, context, groups):
    lines = []
    if kind == 'table':
        by = _t('record.grouping.by', names=_join(reader['by'])) if reader.get('by') else ''
        unit = (T['record.unit.swin'] if reader.get('swin') else
                _t('record.unit.yes', name=reader['unit_column']) if reader.get('unit_column') else T['record.unit.no'])
        lines.append(_t('record.grouping', by=by, unit=unit))
        used = {(cell['panel'].strip().casefold(), cell['drug'].strip().casefold()) for _, cell, _ in groups}
        unused = [(p, dr) for p, dr in (context.get('declared') or [])
                  if (p.strip().casefold(), dr.strip().casefold()) not in used]
        if unused:
            pairs = [_t('record.pair', drug=dr, panel=p) if p else _t('record.pair.nopanel', drug=dr)
                     for p, dr in unused]
            lines.append(_t('record.declared_unused', pairs=_join(pairs)))
    else:
        lines.append(T['record.grouping.request'])
    lines.append(_t('record.date', date=date_text(context['date'])))
    return lines


# ---------------------------------------------------------------- figures (integer geometry)

def _nice_top(ymax):
    """The step of the y axis and its top: the first of 1, 2, 5, 10, 20, 50, ... that needs at most MAX_STEPS steps."""
    base = 1
    while True:
        for step in (base, 2 * base, 5 * base):
            if -(-ymax // step) <= F['MAX_STEPS']:
                return step, -(-ymax // step) * step
        base *= 10


def _svg(key, **values):
    return fill(SVG[key], values)


def _text(x, y, text, size, anchor='middle'):
    return _svg('text', x=x, y=y, text=text, size=size, anchor=anchor)


def _strip(out, strip, left, slot, y, k, right):
    """One interval box from the left edge of cell lo to the right edge of cell hi (cells of width slot, cell 0 at
    left, cell k is >U and ends at right): arrowheads where the interval reaches the end of the panel or has no
    limit, and the sample value as a triangle under the box."""
    lo, hi, h = strip['lo'], strip['hi'], F['BOX_H']
    xa = left + 2 if lo is None else left + lo * slot + 2
    xb = right - 2 if hi is None else left + (hi + 1) * slot - 2
    out.append(_svg('rect', x=xa, y=y, w=xb - xa, h=h, fill=F['fill'][strip['kind']]))
    mid = y + h // 2
    if lo is None or lo == 0:
        out.append(_svg('triangle', x1=xa, y1=y, x2=xa - F['ARROW'], y2=mid, x3=xa, y3=y + h))
    if hi is None or hi == k:
        out.append(_svg('triangle', x1=xb, y1=y, x2=xb + F['ARROW'], y2=mid, x3=xb, y3=y + h))
    if strip['sample'] is not None:
        cx = left + strip['sample'] * slot + slot // 2
        out.append(_svg('triangle', x1=cx - F['TRI_W'], y1=y + h + F['TRI_H'], x2=cx + F['TRI_W'],
                        y2=y + h + F['TRI_H'], x3=cx, y3=y + h))


def figure_svg(group, kmax, level):
    """The MIC distribution of a group (Fig 1 of the article): the count row, open bars per tested concentration, A
    dark and M hatched on the >U column, readings given only as a range as dashed boxes, the dashed line at U (at the
    same x in every figure of a report) and under the axis one interval per percentile with the sample value."""
    dist = group['dist']
    labels, exact, a, m = dist['labels'], dist['exact'], dist['A'], dist['M']
    k = len(labels) - 1
    s = min(F['S'], F['AVAIL'] // kmax)
    x_u = F['LEFT'] + kmax * s
    x0, x1 = x_u - k * s, x_u + s
    width = x1 + F['GUTTER']
    top_y, base = F['TOP'], F['TOP'] + F['H']
    ymax = max(exact + [c for _, _, c in dist['pooled']] + [a + m, 1])
    step, top = _nice_top(-(-ymax * 11 // 10))

    def bar(count):
        return 0 if count == 0 else max(1, count * F['H'] // top)
    strips = group['strips']
    y_strips = base + F['STRIP_GAP']
    height = y_strips + F['PITCH'] * len(strips) if strips else base + F['EMPTY_BOTTOM']
    size, small = F['size'], F['size_small']
    qs = _join(x['q'] for x in strips) or group['blocks'][0]['qs']
    out = [_svg('open', cls='pm-fig', w=width, h=height, font=F['font'],
                label=_t('fig.aria', name=group['name'], level=level, qs=qs))]
    row_y = top_y - F['COUNT_ROW']
    out.append(_text(x0 - F['LABEL_GAP'], row_y, T['fig.axis.isolates'], size, 'end'))
    for j in range(k):
        if not (exact[j] == 0 and j in dist['covered']):
            out.append(_text(x0 + j * s + s // 2, row_y, f'{exact[j]:,}', size))
    if m:
        out.append(_text(x_u + 5, row_y, _t('fig.am', a=a, m=m), size, 'start'))
    else:
        out.append(_text(x_u + s // 2, row_y, f'{a:,}', size))
    out.append(_text(x_u, F['U_LABEL_Y'], _t('fig.u', u=group['u']), size))
    out.append(_svg('rect', x=x0, y=top_y, w=x1 - x0, h=F['H'], fill='none'))
    for v in range(0, top + 1, step):
        y = base - v * F['H'] // top
        out.append(_svg('line', x1=x0 - F['TICK'], y1=y, x2=x0, y2=y, sw='1'))
        out.append(_text(x0 - F['TICK_LABEL_DX'], y + 4, f'{v:,}', small, 'end'))
    for lo, hi, count in dist['pooled']:
        xa, xb = x0 + lo * s + F['POOLED_INSET'], x0 + (hi + 1) * s - F['POOLED_INSET']
        h = bar(count)
        out.append(_svg('rect.pooled', x=xa, y=base - h, w=xb - xa, h=h))
        label = _t('fig.pooled.label', c=count)
        if xb - xa >= F['POOLED_TEXT_MIN']:
            out.append(_text((xa + xb) // 2, base - h // 2 + 4, label, small))
        else:
            out.append(_text((xa + xb) // 2, base - h - 4, label, small))
    inset = F['BAR_INSET']
    for j in range(k):
        if exact[j]:
            h = bar(exact[j])
            out.append(_svg('rect', x=x0 + j * s + inset, y=base - h, w=s - 2 * inset, h=h, fill='#fff'))
        out.append(_text(x0 + j * s + s // 2, base + F['AXIS_LABEL_DY'], labels[j], size))
    h_a, h_am = bar(a), bar(a + m)
    if a:
        out.append(_svg('rect', x=x_u + inset, y=base - h_a, w=s - 2 * inset, h=h_a, fill=F['dark']))
    if m:
        out.append(_svg('rect', x=x_u + inset, y=base - h_am, w=s - 2 * inset, h=h_am - h_a, fill='url(#pm-hatch)'))
    out.append(_text(x_u + s // 2, base + F['AXIS_LABEL_DY'], labels[k], size))
    out.append(_text(x0 - F['LABEL_GAP'], base + F['AXIS_LABEL_DY'], T['fig.axis.unit'], size, 'end'))
    out.append(_svg('line.u', x1=x_u, y1=F['U_LINE_TOP'], x2=x_u, y2=height - 2))
    for i, strip in enumerate(strips):
        y = y_strips + F['PITCH'] * i
        out.append(_text(x0 - F['LABEL_GAP'] - F['ARROW'], y + 9, strip['q'], size, 'end'))
        _strip(out, strip, x0, s, y, k, x1)
    out.append(SVG['close'])
    return ''.join(out)


def overview_svg(row, kmax, level):
    """One row of the overview: the panel of the group as a line with a tick per tested concentration, the interval of
    the lead percentile, the dashed line at U (at the same x in every row), the lowest concentration and U as labels."""
    k = row['k']
    s = min(F['S2'], F['AVAIL'] // kmax)
    x_u = F['X02'] + kmax * s
    x0, x1 = x_u - k * s, x_u + s
    width, height = x1 + F['OV_GUTTER'], F['OV_H']
    out = [_svg('open', cls='pm-ovfig', w=width, h=height, font=F['font'],
                label=_t('overview.aria', level=level, q=row['strip']['q'], name=row['short']))]
    line_y = F['OV_LINE_Y']
    out.append(_svg('line', x1=x0, y1=line_y, x2=x_u, y2=line_y, sw='0.8'))
    for j in range(k):
        cx = x0 + j * s + s // 2
        out.append(_svg('line', x1=cx, y1=line_y - F['OV_TICK'], x2=cx, y2=line_y + F['OV_TICK'], sw='0.8'))
    _strip(out, row['strip'], x0, s, F['OV_BOX_Y'], k, x1)
    labels = row['labels']
    if k > 2:
        out.append(_text(x0 + 1, F['OV_LABEL_Y'], labels[0].replace('≤', ''), F['size_overview'], 'start'))
    out.append(_text(x_u - 2, F['OV_LABEL_Y'], labels[k - 1], F['size_overview'], 'end'))
    out.append(_svg('line.u', x1=x_u, y1=0, x2=x_u, y2=height))
    out.append(SVG['close'])
    return ''.join(out)


# ---------------------------------------------------------------- text

def _cut(word, width):
    """A word longer than the line, cut into pieces of the line's width."""
    return [word[i:i + width] for i in range(0, len(word), width)]


def wrap(text, first='', rest=None, width=WIDTH):
    """Greedy wrapping on plain spaces; the no-break space joins words and becomes a space afterwards; a word longer
    than the line is broken. Lengths in code points."""
    rest = first if rest is None else rest
    text = text.replace('\r\n', ' ').replace('\r', ' ').replace('\n', ' ').replace('\t', ' ')
    lines, cur, empty = [], first, True
    for word in text.split(' '):
        if word == '':
            continue
        cand = cur + ('' if empty else ' ') + word
        if len(cand) > width and not empty:
            lines.append(cur)
            cur, empty = rest, True
            cand = cur + word
        if len(cand) > width:
            pieces = _cut(word, width - len(cur))
            lines += [cur + piece for piece in pieces[:-1]]
            cand = cur + pieces[-1]
        cur, empty = cand, False
    lines.append(cur)
    return [line.replace(NB, ' ').rstrip(' ') for line in lines]


def _field(label, text, indent=4, hang=6):
    return wrap(_t('field', label=label, text=text), ' ' * indent, ' ' * hang)


def _decisions_text(rows):
    keys = ['decisions.col.within', 'decisions.col.above', 'decisions.col.too_few', 'decisions.col.above_u',
            'decisions.col.refused']
    heads = [_head_lines(T[key], shape) for key, shape in zip(keys, HEAD_WORDS)]
    widths, first = [11, 11, 13, 13, 7], 17
    depth = max(len(h) for h in heads)
    out = []
    for i in range(depth):
        line = ' ' * first
        for h, w in zip(heads, widths):
            j = i - (depth - len(h))
            line += (h[j] if j >= 0 else '').ljust(w)
        out.append(line.rstrip(' '))
    for r in rows:
        line = ('  ' + r[0]).ljust(first)
        for v, w in zip(r[1:], widths):
            line += f'{v:,}'.ljust(w)
        out.append(line.rstrip(' '))
    return out


#: How many words of each heading of the text Decisions table stand on each of its lines (the last line takes the
#: words that are left): "within / the panel", "unresolved: / too few / isolates" and so on.
HEAD_WORDS = [[1, 2], [1, 2], [1, 2, 1], [1, 1, 2], [1]]


def _head_lines(text, shape):
    """A column heading of the text Decisions table on the lines of ``shape`` (numbers of words per line)."""
    words = text.split(' ')
    out, i = [], 0
    for count in shape[:-1]:
        out.append(' '.join(words[i:i + count]))
        i += count
    return out + [' '.join(words[i:])]


def _count_rows(dist):
    """The count rows of a group: tested concentrations, '|' at U, then >U (and the unclear column)."""
    labels, exact = dist['labels'], dist['exact']
    k = len(labels) - 1
    cols = [(labels[j], '' if exact[j] == 0 and j in dist['covered'] else f'{exact[j]:,}') for j in range(k)]
    cols += [('|', '|'), (labels[k], f'{dist["A"]:,}')]
    if dist['M']:
        cols.append((T['dist.label.unclear'], f'{dist["M"]:,}'))
    head = [T['dist.label.mic'], T['dist.label.isolates']]
    lw = max(len(x) for x in head)

    def flush(chunk):
        a, b = '  ' + head[0].ljust(lw), '  ' + head[1].ljust(lw)
        for lab, val in chunk:
            w = max(len(lab), len(val))
            a += ' |' if lab == '|' else '  ' + lab.rjust(w)
            b += ' |' if lab == '|' else '  ' + val.rjust(w)
        return [a.rstrip(' '), b.rstrip(' ')]
    lines, chunk, width = [], [], 2 + lw
    for lab, val in cols:
        add = 2 if lab == '|' else 2 + max(len(lab), len(val))
        if width + add > WIDTH and chunk:
            lines += flush(chunk)
            chunk, width = [], 2 + lw
        chunk.append((lab, val))
        width += add
    return lines + flush(chunk)


def render_text(model, brief=False):
    """The report as plain text (UTF-8, LF line ends, at most 78 columns, no tabs, ends with a line end; a character
    XML cannot hold is U+FFFD, as in the workbook). ``brief`` gives the short form for a run of many groups on the
    screen: header, sections 1 (without the per-group table), 3 and 6."""
    out = []
    left = _t('title.text', version=model['version'])
    out.append(left + ' ' * max(1, WIDTH - len(left) - len(model['date_text'])) + model['date_text'])
    for row in model['header']['rows']:
        out += wrap(_t('field', label=row['label'], text=row['lines'][0]), '', '  ')
        for line in row['lines'][1:]:
            out += wrap(line, '  ', '  ')
    s = model['summary']
    out += ['', RULE, T['section.summary.text']]
    out += wrap(s['sentence'])
    if s['decisions']:
        out += ['', T['decisions.title.text']] + _decisions_text(s['decisions'])
    out += ['', T['lead.title.text'].replace('{Q}', model['lead'].upper())]
    if brief:
        out += wrap(T['lead.brief'])
    else:
        for row in s['lead_rows']:
            if not row['tested']:
                head = _t('lead.text.head.' + ('undeclared' if row['undeclared'] else 'name'), number=row['number'],
                          name=row['name'])
            elif row['kind'] == 'refused':
                # a group refused after its panel was read (the page refuses one above its limit): no counts
                head = _t('lead.text.head.refused', number=row['number'], name=row['name'], tested=row['tested'])
            else:
                head = _t('lead.text.head', number=row['number'], name=row['name'], n=row['n'], a=row['A'], m=row['M'],
                          tested=row['tested'])
            out += wrap(head, '  ', '     ')
            value = row['value_text']
            if len(value) <= 36:
                out.append(('     ' + value.ljust(38) + row['decision']).replace(NB, ' ').rstrip(' '))
            else:
                out += wrap(value, '     ', '     ')
                out.append('     ' + row['decision'])
            if row['sample']:
                out += wrap(row['sample'], '     ', '     ')
            if row['kind'] in ('too_few', 'above_u', 'unclear', 'no_decision', 'refused'):
                out += wrap(_t('lead.text.next', next=row['next']), '     ', '     ')
        if model['iid'] and any(r['kind'] != 'refused' for r in s['lead_rows']):
            out += wrap(_t('lead.caption', q=model['lead'], level=model['level']))
    out += _work_text(s['work'])
    for line in s['dont']:
        out += [''] + wrap(line)
    if not brief:
        out += ['', RULE, T['section.groups.text']]
        for g in model['groups']:
            out += _group_text(g, len(model['groups']))
    out += ['', RULE, T['section.problems.text']] + _problems_text(model)
    if not brief:
        out += ['', RULE, T['section.terms.text']]
        for term, text in model['terms']:
            if len(term) <= 3:
                out += wrap(text, term.ljust(5), '     ')
            else:
                out.append(term)
                out += wrap(text, '     ', '     ')
        out += ['', RULE, T['section.paste.text']] + _paste_text(model['paste'])
    out += ['', RULE, T['section.record.text']]
    for line in model['record']['lines']:
        out += wrap(line, '', '  ')
    out += ['', THIN] + wrap(model['note'])
    return sanitise('\n'.join(out) + '\n')


def _work_text(work):
    out = ['', T['work.title.text']]
    if work['none']:
        return out + wrap(work['none'])
    for remedy in work['groups']:
        out.append(remedy['title'])
        for item in remedy['items']:
            out += wrap(item['text'], '  ', '    ')
    return out


def _group_text(g, ng):
    out = [THIN] + wrap(_t('group.title.text', number=g['number'], groups=ng, name=g['name']), '', '  ')
    if g['refused']:
        return out + wrap(g['refused_line']) + wrap(g['rows'])
    out += wrap(g['counts']) + wrap(g['panel_line']) + wrap(g['rows'])
    if g['missing_line'] is not None:
        out += wrap(g['missing_line'])
    out += [''] + _count_rows(g['dist'])
    for note in g['figure_notes']:
        out += wrap(note, '  ', '  ')
    out.append('')
    for b in g['blocks']:
        out += wrap(f'{b["qs"]}{NB}{NB}{b["head"]}', '  ', '    ')
        for line in b['report']:
            out += wrap(line, '    ', '      ')
        if b['decision']:
            out += _field(T['pct.label.decision'], f'{b["decision_text"]}. {b["meaning"]}')
            out += _field(T['pct.label.check'], b['check'])
        if b['projection']:
            out += _field(T['pct.label.projection'], b['projection'])
        out += _field(T['pct.label.next'], b['next'])
        if b['full']:
            out += _field(T['pct.label.full'], b['full'])
    out.append('  ' + T['group.dont.title'])
    for point in g['dont']:
        out += wrap(point, '    ', '      ')
    return out


def _problems_text(model):
    p, notes = model['problems'], model['notes']
    out = [T['problems.title.text']]
    if p['none']:
        out += wrap(p['none'])
    else:
        out += wrap(p['count'])
        for pg in p['groups']:
            out += [''] + wrap(pg['title'])
            for msg in pg['messages']:
                out += wrap(msg, '  ', '  ')
            if pg['others']:
                out += wrap(pg['others'], '  ', '  ')
            out += wrap(pg['code'], '  ', '  ')
    if notes is not None:
        out += ['', T['notes.title.text']]
        for item in notes['isolate']:
            out += wrap(item['text'])
        if notes['none']:
            out += wrap(notes['none'])
        for ng in notes['groups']:
            out += wrap(ng['title'])
            for line in ng['lines']:
                out += wrap(line, '  ', '  ')
    return out


def _paste_text(paste):
    if not paste['methods']:
        return wrap(paste['none'])
    out = [T['paste.methods.label'] + ':'] + wrap(paste['methods'], '  ', '  ')
    if paste['refs']:
        out.append(T['paste.references.label'] + ':')
        for ref in paste['refs']:
            out += wrap(ref, '  ', '      ')
    out.append(T['paste.results.label'] + ':')
    for line in paste['lines']:
        out += wrap(line['text'], '  ', '    ')
    return out


# ---------------------------------------------------------------- HTML

def _swatch(kind):
    return f'<span class="pm-sw pm-sw-{SWATCH[kind]}"></span>' if kind in SWATCH else ''


def _decision_cell(kind, text):
    """Swatch and decision words; an unresolved decision on two lines, after its colon."""
    head, sep, tail = text.partition(': ')
    if sep:
        return f'<span class="pm-nw">{_swatch(kind)}{esc(head + ":")}</span><br><span class="pm-nw">{esc(tail)}</span>'
    return f'<span class="pm-nw">{_swatch(kind)}{esc(text)}</span>'


def render_html_fragment(model):
    """The report as an HTML fragment: the markup the calculator page shows and the file of ``--report`` wraps. A
    character XML cannot hold is U+FFFD, as in the text report and the workbook."""
    o = ['<div class="pm-report">', SVG['hatch'], '<header>']
    o.append(f'<div class="pm-titlerow"><h1>{esc(T["title"])}</h1><p class="pm-date">{esc(model["date_text"])}<br>'
             f'{esc(_t("version.line", version=model["version"]))}</p></div>')
    o.append(f'<p class="pm-sub">{esc(model["header"]["subtitle"])}</p><table class="pm-meta">')
    for row in model['header']['rows']:
        extra = ''.join(f'<br><span class="pm-hash">{esc(line)}</span>' for line in row['lines'][1:])
        o.append(f'<tr><th scope="row">{esc(row["label"])}</th><td>{esc(row["lines"][0])}{extra}</td></tr>')
    o.append('</table></header>')
    s, lead, level = model['summary'], model['lead'], model['level']
    o.append(f'<section><h2>{esc(T["section.summary"])}</h2><p class="pm-sentence">{esc(s["sentence"])}</p>')
    if s['decisions']:
        o.append(f'<h3>{esc(T["decisions.title"])}</h3><table class="pm-t"><thead><tr>'
                 f'<th>{esc(T["decisions.col.percentile"])}</th>')
        for key in ('within', 'above', 'too_few', 'above_u', 'refused'):
            o.append(f'<th class="numh">{esc(T["decisions.col." + key])}</th>')
        o.append('</tr></thead><tbody>')
        for r in s['decisions']:
            o.append(f'<tr><td><b>{esc(r[0])}</b></td>' + ''.join(f'<td class="num">{v:,}</td>' for v in r[1:]) + '</tr>')
        o.append('</tbody></table>')
    o.append(f'<h3>{esc(_t("lead.title", q=lead))}</h3><table class="pm-t pm-lead"><colgroup>'
             + ''.join(f'<col class="pm-l-{c}">' for c in ('num', 'group', 'tested', 'n', 'a', 'm', 'value', 'interval'))
             + '<col></colgroup><thead><tr>')
    for key, cls in (('lead.col.number', 'numh'), ('lead.col.group', ''), ('lead.col.tested', ''), ('lead.col.n', 'numh'),
                     ('lead.col.a', 'numh'), ('lead.col.m', 'numh'), ('lead.col.value', ''), ('lead.col.interval', ''),
                     ('lead.col.decision', '')):
        attr = f' class="{cls}"' if cls else ''
        o.append(f'<th{attr}>{esc(_t(key, q=lead, level=level))}</th>')
    o.append('</tr></thead>')
    for r in s['lead_rows']:
        def num(v):
            return '' if v is None else f'{v:,}'
        value = f'<p class="pm-val">{esc(r["value"])}</p>'
        if r['sample']:
            value += f'<p class="pm-small">{esc(r["sample"])}</p>'
        sub = r['kind'] in ('too_few', 'above_u', 'unclear', 'no_decision', 'refused')
        attr = ' class="pm-has-next"' if sub else ''
        o.append(f'<tbody><tr{attr}><td class="num">{r["number"]}</td><td>{r["name_html"]}</td>'
                 f'<td class="pm-nw">{esc(r["tested"] or "")}</td><td class="num">{num(r["n"])}</td>'
                 f'<td class="num">{num(r["A"])}</td><td class="num">{num(r["M"])}</td><td>{value}</td>'
                 f'<td class="pm-nw">{esc(r["interval"] or "")}</td><td>{_decision_cell(r["kind"], r["decision"])}</td></tr>')
        if sub:
            o.append(f'<tr class="pm-next"><td></td><td colspan="8">'
                     f'{esc(_t("field", label=T["lead.col.next"], text=r["next"]))}</td></tr>')
        o.append('</tbody>')
    o.append('</table>')
    if model['iid'] and any(r['kind'] != 'refused' for r in s['lead_rows']):
        o.append(f'<p class="pm-cap">{esc(_t("lead.caption", q=lead, level=level))}</p>')
    if s['overview']:
        o.append(f'<h3>{esc(_t("overview.title", q=lead))}</h3><table class="pm-ov"><thead><tr>'
                 f'<th class="num">{esc(T["lead.col.number"])}</th><th>{esc(T["lead.col.group"])}</th>'
                 f'<th>{esc(_t("overview.col.where", level=level))}</th><th>{esc(T["lead.col.decision"])}</th>'
                 f'<th>{esc(_t("overview.col.interval", level=level))}</th></tr></thead><tbody>')
        for r in s['overview']:
            o.append(f'<tr><td class="num">{r["number"]}</td><td>{r["short_html"]}</td>'
                     f'<td class="pm-strip">{overview_svg(r, model["kmax"], level)}</td>'
                     f'<td>{_decision_cell(r["kind"], r["decision"])}</td><td>{esc(r["interval"])}</td></tr>')
        o.append('</tbody></table>')
        o.append(f'<p class="pm-cap">{esc(_t("overview.caption", q=lead, level=level))}</p>')
    work = s['work']
    o.append(f'<div class="pm-work"><h3>{esc(work["title"])}</h3>')
    if work['none']:
        o.append(f'<p>{esc(work["none"])}</p>')
    for remedy in work['groups']:
        o.append(f'<h4>{esc(remedy["title"])}</h4><ul>' + ''.join(f'<li>{i["html"]}</li>' for i in remedy['items'])
                 + '</ul>')
    o.append('</div>')
    o += [f'<p>{esc(line)}</p>' for line in s['dont']]
    o.append('</section>')
    o.append(f'<section><h2>{esc(T["section.groups"])}</h2>')
    if any(g['dist'] for g in model['groups']):
        pooled = any(g['dist'] and g['dist']['pooled'] for g in model['groups'])
        o.append(f'<p><b>{esc(T["groups.legend.title"])}</b></p><div class="pm-key">')
        for glyph, text in shared.FIGURE_KEY:
            if glyph != 'pooled' or pooled:
                o.append(f'<div>{SVG["key." + glyph]}<span>{esc(text)}</span></div>')
        o.append('</div>')
    for g in model['groups']:
        o += _group_html(g, model['kmax'], level)
    o.append('</section>')
    o += _problems_html(model)
    o.append(f'<section><h2>{esc(T["section.terms"])}</h2><dl class="pm-terms">')
    o += [f'<dt>{esc(term)}</dt><dd>{esc(text)}</dd>' for term, text in model['terms']]
    o.append('</dl></section>')
    pa = model['paste']
    o.append(f'<section><h2>{esc(T["section.paste"])}</h2>')
    if pa['methods']:
        o.append(f'<div class="pm-paste"><p class="pm-label">{esc(T["paste.methods.label"])}</p>'
                 f'<p>{esc(pa["methods"])}</p>')
        if pa['refs']:
            o.append(f'<p class="pm-label">{esc(T["paste.references.label"])}</p>')
            o += [f'<p>{esc(x)}</p>' for x in pa['refs']]
        o.append(f'<p class="pm-label">{esc(T["paste.results.label"])}</p>')
        o += [f'<p>{x["html"]}</p>' for x in pa['lines']]
        o.append('</div>')
    else:
        o.append(f'<p>{esc(pa["none"])}</p>')
    o.append('</section>')
    o.append(f'<section class="pm-rec"><h2>{esc(T["section.record"])}</h2>')
    o += [f'<p>{esc(line)}</p>' for line in model['record']['lines']]
    o.append(f'<p class="pm-note">{esc(model["note"])}</p></section></div>')
    return sanitise('\n'.join(o) + '\n')


def _group_html(g, kmax, level):
    title = esc(_t('group.title', number=g['number'], name='\x00')).replace('\x00', g['name_html'])
    o = [f'<article class="pm-group"><h3>{title}</h3>']
    if g['refused']:
        o.append(f'<p>{esc(g["refused_line"])}</p><p>{esc(g["rows"])}</p></article>')
        return o
    text = ''.join(f'<p>{esc(x)}</p>' for x in (g['counts'], g['panel_line'], g['rows']))
    if g['missing_line'] is not None:
        text += f'<p>{esc(g["missing_line"])}</p>'
    if g['figure_notes']:
        text += f'<p class="pm-figcap">{esc(" ".join(g["figure_notes"]))}</p>'
    o.append(f'<div class="pm-gtop">{figure_svg(g, kmax, level)}<div>{text}</div></div>')
    o.append('<table class="pm-t pm-pct"><colgroup><col class="pm-c-q"><col class="pm-c-r"><col><col class="pm-c-n">'
             '</colgroup><thead><tr>' + ''.join(f'<th>{esc(T[k])}</th>' for k in (
                 'pct.col.percentile', 'pct.col.report', 'pct.col.decision', 'pct.col.next')) + '</tr></thead>')
    for b in g['blocks']:
        report = f'<p class="pm-val">{esc(b["head"])}</p>' + ''.join(f'<p>{esc(x)}</p>' for x in b['report'])
        if b['decision'] is None:
            decision = f'<p><b>{esc(T["decision.no_decision"])}</b></p>'
        else:
            decision = (f'<p>{_swatch(b["kind"])}<b>{esc(b["decision"])}</b></p><p>{esc(b["meaning"])}</p>'
                        f'<p>{esc(_t("field", label=T["pct.label.check"], text=b["check"]))}</p>')
            if b['projection']:
                decision += f'<p>{esc(_t("field", label=T["pct.label.projection"], text=b["projection"]))}</p>'
        attr = ' class="pm-has-next"' if b['full'] else ''
        o.append(f'<tbody><tr{attr}><td>{esc(b["qs"])}</td><td>{report}</td><td>{decision}</td>'
                 f'<td><p><b>{esc(b["next"])}</b></p></td></tr>')
        if b['full']:
            o.append(f'<tr class="pm-next"><td></td><td colspan="3"><p class="pm-full">'
                     f'{esc(_t("field", label=T["pct.label.full"], text=b["full"]))}</p></td></tr>')
        o.append('</tbody>')
    o.append('</table>')
    o.append(f'<div class="pm-dont"><p>{esc(T["group.dont.title"])}</p><ul>'
             + ''.join(f'<li>{esc(x)}</li>' for x in g['dont']) + '</ul></div></article>')
    return o


def _problems_html(model):
    p, notes = model['problems'], model['notes']
    o = [f'<section><h2>{esc(T["section.problems"])}</h2><h3>{esc(T["problems.title"])}</h3>']
    if p['none']:
        o.append(f'<p>{esc(p["none"])}</p>')
    else:
        o.append(f'<p>{esc(p["count"])}</p>')
        for pg in p['groups']:
            o.append(f'<p><b>{pg["title_html"]}</b></p>')
            o += [f'<p class="pm-msg">{esc(m)}</p>' for m in pg['messages']]
            if pg['others']:
                o.append(f'<p class="pm-msg">{esc(pg["others"])}</p>')
            o.append(f'<p class="pm-msg">{esc(pg["code"])}</p>')
    if notes is not None:
        o.append(f'<h3>{esc(T["notes.title"])}</h3>')
        o += [f'<p>{item["html"]}</p>' for item in notes['isolate']]
        if notes['none']:
            o.append(f'<p>{esc(notes["none"])}</p>')
        for ng in notes['groups']:
            o.append(f'<p><b>{ng["title_html"]}</b></p>')
            o += [f'<p class="pm-msg">{esc(line)}</p>' for line in ng['lines']]
    o.append('</section>')
    return o


def render_html_document(model):
    """One self-contained HTML file: the shared head (title, CSP without scripts, CSS), the fragment and the tail."""
    head = sanitise(fill(DOCUMENT_HEAD, {'title': model['title'], 'css': CSS}))
    return head + render_html_fragment(model) + DOCUMENT_TAIL


class _CallableModule(types.ModuleType):
    """``panel_mic.report`` has been the function of the counting rule since 3.0.0 and is now also this module:
    calling the module calls that function, so ``from panel_mic import report; report(ref, p)`` keeps working."""

    def __call__(self, *args, **kwargs):
        return _wording_report(*args, **kwargs)


sys.modules[__name__].__class__ = _CallableModule
