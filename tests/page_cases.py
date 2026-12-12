"""Random laboratory tables, panels and options for the parity tests of the page (written at test time)."""
import csv
import io
import json
import random
import re
import sys

DELIMITERS = {',': ',', ';': ';', 'tab': '\t'}
SERIES = [[0.25, 0.5, 1, 2, 4, 8, 16], [0.12, 0.25, 0.5, 1, 2, 4, 8, 16, 32, 64], [1, 2, 4, 8, 16, 32, 64, 128], [0.015, 0.03, 0.06, 0.12, 0.25, 0.5, 1, 2, 4, 8],
          [0.5, 1, 2, 4, 8, 16, 32, 64, 128, 256], [0.0625, 0.125, 0.25, 0.5, 1], [3, 6, 12, 24, 48], [0.001, 0.002, 0.004, 0.008, 0.016, 0.03, 0.06]]
BAD_SERIES = [[1, 2, 2, 4], [4, 2, 1], [1, 1.05, 2], [1e-9, 1], [0.5, 2e6], [], [0, 1, 2]]
MISSING = ['', 'NA', 'nd', '-', 'null', ' ', 'N/A', 'nan', 'NaN', 'not tested', 'Not  tested', 'n.t.', 'N.T.']
JUNK = ['abc', '1,024', '2.048', '2024-01-02', '2024-01-02 03:04:05', '1e9', '0', '>', '1/0', '4/-2', '2 4', '?4', '? 0.5', '4/' + '9' * 400,
        '#N/A', '#VALUE!', 'R', 'S', 'i', 'SDD', 'Resistant', 'N.T', '> =16', '=>1,024']


def fmt(rng, x, decimal_comma):
    text = f'{x:g}'
    return text.replace('.', ',') if decimal_comma and '.' in text else text


def make_reading(rng, series, decimal_comma, mess):
    """One printed reading of a panel: an operator and a concentration, a unit, or a missing token."""
    r = rng.random()
    if r < 0.05 * mess:
        return rng.choice(MISSING)
    if r < 0.09 * mess:
        return rng.choice(JUNK)
    if r < 0.12 * mess:
        return fmt(rng, rng.choice([0.3, 3.7, 1000]), decimal_comma)       # not on the panel
    c = rng.choice(series)
    op = rng.choices(['', '<=', '>', '>=', '<', '≤', '=', '≥', '=>'], weights=[60, 5, 1, 1, 1, 2, 2, 1, 1])[0]
    if op in ('>', '>=', '≥', '=>') and rng.random() < 0.5:
        c = series[-1]
    unit = rng.choice(['', '', '', ' mg/L', 'mg/l', ' ug/mL', ' µg/mL'])
    return f'{op}{fmt(rng, c, decimal_comma)}{unit}'


def make_case(rng, mess=1.0):
    """A table (as rows of text), its panels and the options of analyse_table."""
    wide = rng.random() < 0.2
    delimiter = rng.choice(list(DELIMITERS))
    decimal_comma = delimiter != ',' and rng.random() < 0.4
    panels_names = rng.sample(['EU', 'us', 'PL2'], rng.randint(1, 2))
    drugs = rng.sample(['TET', 'cip', 'AMP', 'CHL'], rng.randint(1, 3))
    panels, series_of = {}, {}
    for pn in panels_names:
        panels[pn] = {}
        for dg in drugs:
            if rng.random() < 0.04 * mess:
                continue                                                    # not declared
            series = rng.choice(BAD_SERIES) if rng.random() < 0.04 * mess else rng.choice(SERIES)
            panels[pn][dg.upper() if rng.random() < 0.3 else dg] = series
            series_of[(pn, dg)] = series if series in SERIES else SERIES[0]
    species = rng.sample(['Salmonella', 'E. coli', 'C. jejuni', 'ß-strain'], rng.randint(1, 2))
    use_panel = rng.random() < 0.9
    use_unit = rng.random() < 0.35
    strata_names = rng.choice([[], [], ['year'], ['farm', 'year']])
    use_mic_unit = rng.random() < 0.08
    header = ['species'] + (['panel'] if use_panel else []) + (['isolate'] if use_unit else []) + strata_names + (['mic_unit'] if use_mic_unit else [])
    if wide:
        header += [d for d in drugs]
    else:
        header += ['drug', 'mic']
    rows, isolate = [], 0
    for sp in species:
        for pn in (panels_names if use_panel else [panels_names[0]]):
            n = rng.choice([1, 2, 5, 12, 30, 36, 61, 100, 161, 250, 400])
            share = rng.choice([0, 0.02, 0.06, 0.1, 0.12, 0.2, 0.5, 0.9])
            for _ in range(n):
                isolate += 1
                base = [sp if rng.random() > 0.01 * mess else ''] + ([pn] if use_panel else [])
                base += ([f'iso{rng.randint(1, max(1, n // 2))}' if rng.random() < 0.9 else ''] if use_unit else [])
                base += [rng.choice(['2020', '2021', '']) if rng.random() < 0.97 else '' for _ in strata_names]
                base += (['mg/L' if rng.random() < 0.95 else rng.choice(['', 'mM'])] if use_mic_unit else [])
                if wide:
                    cells = []
                    for dg in drugs:
                        s = series_of.get((pn, dg), SERIES[0])
                        cells.append(make_reading(rng, s, decimal_comma, mess) if rng.random() > share / 3 else f'>{fmt(rng, s[-1], decimal_comma)}')
                    rows.append(base + cells)
                else:
                    for dg in drugs:
                        s = series_of.get((pn, dg), SERIES[0])
                        reading = f'>{fmt(rng, s[-1], decimal_comma)}' if rng.random() < share else make_reading(rng, s, decimal_comma, mess)
                        rows.append(base + [dg, reading])
    if rng.random() < 0.15:
        rows.insert(rng.randrange(len(rows) + 1), [''] * len(header))
    if rng.random() < 0.05 * mess:
        rows.insert(rng.randrange(len(rows) + 1), [rng.choice(['x', 'y'])] * (len(header) + 1))     # a row with too many fields
    options = dict(wide=wide, iid=rng.random() < 0.8, alpha=rng.choice(['0.025', '0.025', '0.05']), designEffect=rng.choice([1, 1, 1, 1.65, 3.69, 2, 7.5]))
    if wide:
        options['drugColumns'] = list(drugs)
    if use_unit:
        options['unitColumn'] = 'isolate'
    if strata_names:
        options['groupBy'] = strata_names
    if rng.random() < 0.3:
        options['ps'] = rng.sample([0.9, 0.95, 0.99], rng.randint(1, 3))
    return dict(header=header, rows=rows, delimiter=DELIMITERS[delimiter], panels=panels, options=options)


def table_text(case):
    out = io.StringIO(newline='')
    writer = csv.writer(out, delimiter=case['delimiter'], lineterminator='\r\n')
    writer.writerow(case['header'])
    writer.writerows(case['rows'])
    return out.getvalue()


def page_json_reader():
    """The words of the page's reader of JSON panel files, as embedded when the page was built."""
    from page_support import PAGE
    return json.loads(re.search(r'const JSON_READER = (\{.*?\});\n', PAGE.read_text(encoding='utf-8')).group(1))


def python_json_message(text):
    """The words of the JSON error that this Python gives for a text (None when it reads it)."""
    try:
        json.loads(text)
    except json.JSONDecodeError as exc:
        return exc.msg
    return None


def json_panel_files():
    """Panel files as bytes: some read as they are, some refused by the command line for their encoding, their JSON or
    a key given twice in one object."""
    good = '{"P1": {"TET": [0.25, 0.5, 1, 2, 4, 8, 16]}}'
    texts = {
        'plain': good, 'bom': '\ufeff' + good, 'crlf': good.replace(', ', ',\r\n  ').replace('{"TET"', '{\r\n "TET"') + '\r\n',
        'cr': good.replace(', ', ',\r'), 'escapes': '{"P\\u0031": {"T\\u0045T": [2.5e-1, 0.5E0, 1, 2.0, 4e+0, 8, 1.6e1]}, "\\ud835\\udcdf\\n\\"": {}}',
        'nested_space': ' \t\r\n' + good.replace(':', ' :\t') + ' \n\t',
        'duplicate': '{"P1": {"TET": [1, 2]}, "P1": {"TET": [0.25, 0.5, 1, 2, 4, 8, 16]}}',
        'duplicate_same': good[:-1] + ', "P1": {"TET": [0.25, 0.5, 1, 2, 4, 8, 16]}}',
        'duplicate_inner': '{"P1": {"TET": [1, 2], "TET": [0.25, 0.5, 1, 2, 4, 8, 16]}}',
        'duplicate_inner_first': '{"P1": {"TET": [1]}, "P1": {"CIP": [1], "CIP": [2]}}',
        'nan': '{"P1": {"TET": [NaN, 1]}}', 'infinity': '{"P1": {"TET": [1, Infinity]}}', 'minus_infinity': '{"P1": {"TET": [-Infinity, 1]}}',
        'constant_before_duplicate': '{"P1": {"TET": [1]}, "P1": {"TET": [NaN]}}',
        'empty': '', 'blank': '  \r\n ', 'open': '{', 'name': '{P1: {}}', 'colon': '{"P1" {}}', 'comma': '{"P1": {"TET": [1 2]}}',
        'comma_object': '{"P1": {"TET": [1]} "P2": {}}', 'extra': good + ' {}', 'value': '{"P1": {"TET": [1, -]}}', 'point': '{"P1": {"TET": [.5]}}',
        'leading_zero': '{"P1": {"TET": [01]}}', 'exponent': '{"P1": {"TET": [1e]}}', 'word': '{"P1": nul}', 'unterminated': '{"P1',
        'unterminated_escape': '{"P1\\', 'control': '{"P\t1": {}}', 'escape': '{"P\\x1": {}}', 'unicode': '{"P\\u00G1": {}}',
        'unicode_short': '{"P1": "\\u004', 'pair_bad': '{"\\ud835\\udcz1": {}}', 'second_bom': '\ufeff' + good,
        'line_three': '{\r\n  "P1": {\r\n    "TET": [1 2]\r\n  }\r\n}', 'astral_column': '{"\U0001d4df\U0001d4df": [1 2]}',
        'cr_line': '{\r"P1":\r x}', 'not_an_object': '[1, 2]', 'drugs_not_an_object': '{"P1": [1, 2]}',
    }
    files = {k: ('\ufeff' if k == 'second_bom' else '') + t for k, t in texts.items()}
    files = {k: t.encode('utf-8') for k, t in files.items()}
    files['utf16'] = good.encode('utf-16')
    files['utf16be'] = b'\xfe\xff' + good.encode('utf-16-be')
    files['latin1'] = '{"Pé": {"TET": [1]}}'.encode('latin-1')
    files['bad_bytes'] = good.encode('utf-8')[:10] + b'\xc3' + good.encode('utf-8')[10:]
    if python_json_message('"\\u0041') == page_json_reader()['unicode']:
        # a string that ends just after a \\uXXXX escape: the page says that the escape is invalid, as Python 3.11,
        # 3.12 and the earlier releases of 3.13 do; later releases of 3.13 say that the string is unterminated. Both
        # refuse the file.
        files['unicode_end'] = b'"\\u0041'
    if page_json_reader()['comma_object'] == (None if sys.version_info < (3, 13) else 'Illegal trailing comma before end of object'):
        # where Python reports a comma before } or ] changed in 3.13; the page says what the Python that built it says
        files['trailing_object'] = b'{"P1": {"TET": [1, 2]},\n}'
        files['trailing_array'] = b'{"P1": {"TET": [1, 2, ]}}'
    return files


# ---------- written readings with their own rules, and Sensititre SWIN exports ----------

#: Written forms read as missing readings (nan, not tested, n.t.), refused with their own message (spreadsheet errors,
#: interpretations) or read with the operator =>, and forms close to them that stay unreadable.
NEW_MISSING = ['nan', 'NaN', ' NAN ', 'not tested', 'Not tested', 'NOT  TESTED', 'not\ttested', 'n.t.', 'N.T.']
NEW_REFUSED = ['#N/A', '#n/a', ' #VALUE! ', '#DIV/0!', '#REF!', '#NAME?', '#NUM!', '#NULL!', '#SPILL!', '#CALC!', 'R', 's', 'I', 'SDD', 'ns',
               'Resistant', 'susceptible', 'INTERMEDIATE', 'N.T', 'n. t.', '> =16', '= >16']
NEW_OPERATOR = ['=>', '=> ', ' =>']

#: The drugs of the synthetic exports, their concentrations (made up, as the test plate TESTPLATE1 of tests/data/swin)
SWIN_GRID = {'AMPICI': [1, 2, 4, 8, 16, 32], 'TETRAC': [2, 4, 8, 16, 32], 'CIPROF': [0.015, 0.03, 0.06, 0.12, 0.25, 0.5, 1, 2, 4, 8],
             'GENTAM': [0.25, 0.5, 1, 2, 4, 8, 16]}
SWIN_ENCODINGS = ['utf-8', 'utf-8-bom', 'utf-16-le-bom', 'utf-16-be-bom', 'utf-16-le', 'cp1250']


def swin_mic(rng, grid, mess):
    """A MIC field as SWIN writes it (an operator and the value right-aligned in eight places), or one of the forms that
    are no reading or cannot be read."""
    r = rng.random()
    if r < 0.04 * mess:
        return rng.choice(['', '   ', '=       -', ' =       -', '=', '-', 'NT', 'nan', 'not tested', 'n.t.'])
    if r < 0.06 * mess:
        return rng.choice(['#N/A', 'R', 'S', '?4', 'abc', '1,024', ' =     0.3', '>   1000'])
    op = rng.choices(['', '<=', '>', '=>', '>=', '≤'], weights=[70, 15, 8, 2, 3, 2])[0]
    value = grid[0] if op in ('<=', '≤') else grid[-1] if op in ('>', '=>', '>=') and rng.random() < 0.8 else rng.choice(grid)
    text = f'{value:g}'
    return (f' ={text:>8}' if op == '' else f'{op}{text:>8}') if rng.random() < 0.9 else op + text


def swin_time(rng, day, minute, style):
    """A test time of 14 to 20 January 2026 in one of the styles of SWIN exports."""
    d, h = 14 + day, 9 + minute // 60
    m = minute % 60
    if style == 'iso':
        return f'2026-01-{d:02d} {h:02d}:{m:02d}:00' if rng.random() < 0.7 else f'2026-1-{d} {h}:{m:02d}'
    if style == 'md':
        return f'1/{d}/26 {h}:{m:02d}' if rng.random() < 0.6 else f'01/{d}/2026 {h % 12 or 12}:{m:02d} {"PM" if h >= 12 else "AM"}'
    if style == 'dm':
        return f'{d}.01.2026 {h:02d}:{m:02d}' if rng.random() < 0.6 else f'{d}/1/26 {h}:{m:02d}:30'
    return f'{1 + day % 3}/{2 + day % 5}/26 {h}:{m:02d}'        # day and month both 12 or less: the order is not known


def make_swin(rng, mess=1.0):
    """A synthetic SWIN export: (bytes, suffix, panels, page options, kind of case). Layout extended or compact, any of
    the encodings, tab or comma, NUL padding, blank rows, retests (later, at the same time, a later test without a
    reading), rows without an accession or an organism, and now and then a row or a time that stops the whole file."""
    layout = rng.choice(['extended', 'extended', 'compact'])
    encoding = rng.choice(SWIN_ENCODINGS)
    sep = '\t' if layout == 'compact' or rng.random() < 0.6 else ','
    style = rng.choice(['iso', 'iso', 'md', 'dm', 'unknown'])
    drugs = rng.sample(list(SWIN_GRID), rng.randint(1, 3))
    plates = rng.sample(['TESTPLATE1', 'EUVSEC3', 'GPALL1F'], rng.randint(1, 2))
    species = rng.sample(['ECOLI', 'SALM', 'STAAUR', 'KLEPNE'], rng.randint(1, 2))
    n = rng.choice([5, 12, 30, 40, 61, 100])
    accession = 'ŁÓDŹ' if encoding == 'cp1250' else rng.choice(['ISO', 'A-', 'pl'])
    rows, kind = [], 'clean'
    for i in range(n):
        plate, org = rng.choice(plates), rng.choice(species)
        acc = f'{accession}{i:03d}' if rng.random() > 0.02 * mess else ''
        if rng.random() < 0.01 * mess:
            org = ''
        tests = [(rng.randrange(4) if style == 'unknown' else 0, i % 50)]
        r = rng.random()
        if r < 0.08:
            tests.append((1 + rng.randrange(3), rng.randrange(50)))           # tested again later
        elif r < 0.10:
            tests.append(tests[0])                                           # again at the same time
        for day, minute in tests:
            triplets = []
            for drug in drugs:
                mic = swin_mic(rng, SWIN_GRID[drug], mess)
                interpretation = rng.choice(['SUSC', 'RESIST', 'NOINTP', 'SUSIE', ''])
                if mic.strip() in ('', '=       -', '=') or rng.random() < 0.01:
                    interpretation = 'NOMIC'
                triplets += [drug, mic, interpretation]
            time = swin_time(rng, day, minute, style)
            if layout == 'extended':
                row = [''] * 39
                row[0], row[1], row[3], row[6], row[7], row[9], row[10], row[11] = '1', '9001', '2026-01-12', acc, plate, org, 'C', 'ANIMAL'
                row = row + [time] + triplets
                row += [''] * max(0, rng.choice([0, 88]) - len(row))
            else:
                row = ['001', '002', acc, 'A', org, 'ANY', 'ANIMAL', '0', '0', time] + triplets
            rows.append(row)
    rng.shuffle(rows) if rng.random() < 0.3 else None
    if rng.random() < 0.2:
        rows.insert(rng.randrange(1, len(rows) + 1), [''] * len(rows[0]))        # a blank record
    if rng.random() < 0.1 * mess:
        k = rng.randrange(1, len(rows))
        rows[k] = rows[k][:9] if rng.random() < 0.5 else rows[k][:-3] + ['RESIST', 'x', 'y']      # a row that does not fit
        kind = 'bad row'
    elif rng.random() < 0.05 * mess:
        k = rng.randrange(len(rows))
        position = 9 if layout == 'compact' else 39
        rows[k][position] = rng.choice(['2026-13-01 10:00', '2026-01-14 25:00', '1/14/26 13:00 PM', '0/5/26 9:00'])
        kind = 'bad time'
    elif style in ('md', 'dm') and rng.random() < 0.05 * mess:
        k = rng.randrange(len(rows))
        position = 9 if layout == 'compact' else 39
        rows[k][position] = '1/14/26 9:00' if style == 'dm' else '14/1/26 9:00'
        kind = 'two orders'
    pad = '\x00' if encoding.startswith('utf-16') and rng.random() < 0.5 else ''
    text = ''.join(sep.join((f or pad) if not any(c in f for c in ',"\n') else '"' + f.replace('"', '""') + '"' for f in row) + '\r\n' for row in rows)
    codec, bom = {'utf-8': ('utf-8', b''), 'utf-8-bom': ('utf-8', b'\xef\xbb\xbf'), 'utf-16-le-bom': ('utf-16-le', b'\xff\xfe'),
                  'utf-16-be-bom': ('utf-16-be', b'\xfe\xff'), 'utf-16-le': ('utf-16-le', b''), 'cp1250': ('cp1250', b'')}[encoding]
    data = bom + text.encode(codec, errors='replace')        # Windows-1250 has no ≤: it becomes ? (a lost sign)
    panels = {plate: {drug: SWIN_GRID[drug] for drug in drugs} for plate in plates} if layout == 'extended' else {'PLATE': {drug: SWIN_GRID[drug] for drug in drugs}}
    options = dict(iid=rng.random() < 0.85, alpha=rng.choice(['0.025', '0.025', '0.05']), designEffect=rng.choice([1, 1, 1, 1.65, 3.69]))
    if layout == 'compact':
        options['panelName'] = 'PLATE'
    if rng.random() < 0.3:
        options['ps'] = sorted(rng.sample([0.9, 0.95, 0.99], rng.randint(1, 3)))
    suffix = rng.choice(['.txt', '.csv', '.tsv'] if sep == '\t' else ['.csv', '.txt'])
    return data, suffix, panels, options, kind
