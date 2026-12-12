import gzip
import io
import json
import math
import zipfile

import pytest

from reproduce import compare
from reproduce.compare import DIFFERS, IDENTICAL, WITHIN, TOL_REL


def test_tolerance_is_the_fixed_value():
    assert TOL_REL == 1e-12


# ---------------------------------------------------------------- numbers
def test_float_difference_equal_values():
    assert compare.float_difference(1.5, 1.5) == (True, 0.0)
    assert compare.float_difference(math.nan, math.nan) == (True, 0.0)
    assert compare.float_difference(math.inf, math.inf) == (True, 0.0)


def test_float_difference_relative():
    equal, rel = compare.float_difference(1.0 + 4e-13, 1.0)
    assert not equal and rel == pytest.approx(4e-13, rel=1e-3)


def test_float_difference_zero_expected_needs_exact_zero():
    assert compare.float_difference(1e-300, 0.0) == (False, math.inf)
    assert compare.float_difference(0.0, 0.0) == (True, 0.0)


def test_float_difference_nan_against_number():
    assert compare.float_difference(math.nan, 1.0) == (False, math.inf)
    assert compare.float_difference(math.inf, -math.inf) == (False, math.inf)


@pytest.mark.parametrize('found, expected, differing, failed', [
    ('0.0029570825609107096', '0.0029570825609107148', 1, 0),     # relative difference 1.76e-15
    ('1.000000000002', '1.0', 0, 1),                              # relative difference 2e-12
    ('1.0', '1.00', 0, 0),                                        # same value written differently
    ('12', '13', 0, 1),                                           # integers are exact
    ('12', '12.0', 0, 1),                                         # an integer against a decimal number
    ('abc', 'abd', 0, 1),                                         # text is exact
    ('nan', 'NaN', 0, 0),
    ('1e-5', 'x', 0, 1),
])
def test_compare_number_text(found, expected, differing, failed):
    res = compare.Result('values')
    compare.compare_number_text(res, 'cell', found, expected)
    assert (res.differing, res.failed) == (differing, failed)


# ---------------------------------------------------------------- JSON
def _json(value):
    return json.dumps(value).encode()


def test_json_identical_bytes():
    res = compare.compare_json_bytes(_json({'a': 1}), _json({'a': 1}))
    assert res.verdict == IDENTICAL and res.basis == 'bytes'


def test_json_within_tolerance():
    res = compare.compare_json_bytes(_json({'a': [1.0, 2.0000000000000004]}), _json({'a': [1.0, 2.0]}))
    assert res.verdict == WITHIN
    assert (res.values, res.differing, res.failed) == (2, 1, 0)
    assert 0 < res.max_rel <= TOL_REL
    assert '/a/1' in res.first


def test_json_beyond_tolerance():
    res = compare.compare_json_bytes(_json({'a': 2.00000000001}), _json({'a': 2.0}))
    assert res.verdict == DIFFERS and res.failed == 1


def test_json_same_values_other_bytes_is_not_identical():
    res = compare.compare_json_bytes(b'{"a": 1, "b": 2}', b'{"b":2,"a":1}')
    assert res.verdict == WITHIN and res.differing == 0 and res.failed == 0


@pytest.mark.parametrize('found, expected', [
    ({'a': 1}, {'a': 1.0}),             # integer against float
    ({'a': 1}, {'a': 2}),               # integers are exact
    ({'a': 'x'}, {'a': 'y'}),           # text is exact
    ({'a': True}, {'a': 1}),            # boolean against integer
    ({'a': None}, {'a': 0}),
    ({'a': 1}, {'a': 1, 'b': 2}),       # key missing
    ({'a': 1, 'b': 2}, {'a': 1}),       # key not in the reference
    ({'a': [1, 2]}, {'a': [1, 2, 3]}),  # array length
    ({'a': [1, 2]}, {'a': {'0': 1}}),   # array against object
    ([1], {'a': 1}),
])
def test_json_structure_and_exact_types(found, expected):
    assert compare.compare_json_bytes(_json(found), _json(expected)).verdict == DIFFERS


def test_json_not_json():
    assert compare.compare_json_bytes(b'{', b'{}').verdict == DIFFERS


def test_json_mask_ignores_only_the_named_field():
    stored = {'provenance': {'wheel_sha256': 'old', 'python': '3.13.15'}, 'x': 1.0}
    new = {'provenance': {'wheel_sha256': 'new', 'python': '3.13.15'}, 'x': 1.0}
    res = compare.compare_json_bytes(_json(new), _json(stored), ['/provenance/wheel_sha256'])
    assert res.verdict == IDENTICAL and res.masked == ['/provenance/wheel_sha256']
    assert compare.compare_json_bytes(_json(new), _json(stored)).verdict == DIFFERS
    new['provenance']['python'] = '3.13.13'
    assert compare.compare_json_bytes(_json(new), _json(stored), ['/provenance/wheel_sha256']).verdict == DIFFERS


def test_json_at():
    doc = {'a': [{'b/c': 5}], 'd~e': 1}
    assert compare.json_at(doc, '/a/0/b~1c') == 5
    assert compare.json_at(doc, '/d~0e') == 1
    assert compare.json_at(doc, '') is doc


# ---------------------------------------------------------------- CSV
REF_CSV = b'name,n,p\nA,10,0.5\nB,20,0.25\n'


def test_csv_identical():
    assert compare.compare_csv_bytes(REF_CSV, REF_CSV).verdict == IDENTICAL


def test_csv_within_tolerance_names_line_and_column():
    res = compare.compare_csv_bytes(b'name,n,p\nA,10,0.5\nB,20,0.25000000000000006\n', REF_CSV)
    assert res.verdict == WITHIN
    assert (res.values, res.differing, res.failed) == (6, 1, 0)
    assert res.first.startswith('line 3, column p')


def test_csv_same_number_written_differently_is_not_identical():
    res = compare.compare_csv_bytes(b'name,n,p\nA,10,0.50\nB,20,0.25\n', REF_CSV)
    assert res.verdict == WITHIN and res.differing == 0


@pytest.mark.parametrize('found', [
    b'name,n,p\nA,10,0.5\nB,20,0.2500001\n',      # beyond tolerance
    b'name,n,p\nA,11,0.5\nB,20,0.25\n',           # integer differs
    b'name,n,p\nA,10,0.5\nC,20,0.25\n',           # text differs
    b'name,n,q\nA,10,0.5\nB,20,0.25\n',           # header differs
    b'name,n,p\nA,10,0.5\n',                      # row missing
    b'name,n,p\nA,10,0.5\nB,20\n',                # cell missing
    b'',
])
def test_csv_differs(found):
    assert compare.compare_csv_bytes(found, REF_CSV).verdict == DIFFERS


def test_csv_masked_column():
    stored = b'k,wheel_sha256,v\n1,old,0.5\n'
    new = b'k,wheel_sha256,v\n1,new,0.5\n'
    res = compare.compare_csv_bytes(new, stored, ['wheel_sha256'])
    assert res.verdict == IDENTICAL and res.masked == ['column wheel_sha256'] and res.values == 2
    assert compare.compare_csv_bytes(new, stored).verdict == DIFFERS
    assert compare.compare_csv_bytes(b'k,wheel_sha256,v\n2,new,0.5\n', stored, ['wheel_sha256']).verdict == DIFFERS
    within = compare.compare_csv_bytes(b'k,wheel_sha256,v\n1,new,0.50000000000000011\n', stored, ['wheel_sha256'])
    assert within.verdict == WITHIN


def _gz(data, level=9):
    buf = io.BytesIO()
    with gzip.GzipFile(filename='', mode='wb', fileobj=buf, mtime=0, compresslevel=level) as fh:
        fh.write(data)
    return buf.getvalue()


def test_csv_gz():
    assert compare.compare_csv_gz_bytes(_gz(REF_CSV), _gz(REF_CSV)).verdict == IDENTICAL
    other_container = compare.compare_csv_gz_bytes(_gz(REF_CSV, 1), _gz(REF_CSV, 9))
    if _gz(REF_CSV, 1) != _gz(REF_CSV, 9):
        assert other_container.verdict == WITHIN and other_container.differing == 0
    assert compare.compare_csv_gz_bytes(_gz(b'name,n,p\nA,11,0.5\nB,20,0.25\n'), _gz(REF_CSV)).verdict == DIFFERS
    assert compare.compare_csv_gz_bytes(b'not gzip', _gz(REF_CSV)).verdict == DIFFERS


def test_csv_streams_agree_with_csv_bytes():
    stored = b'k,wheel_sha256,v\n1,old,0.5\n2,old,0.25\n'
    for new, verdict in ((b'k,wheel_sha256,v\n1,new,0.5\n2,new,0.25\n', IDENTICAL),
                         (b'k,wheel_sha256,v\n1,new,0.5\n2,new,0.25000000000000006\n', WITHIN),
                         (b'k,wheel_sha256,v\n1,new,0.5\n3,new,0.25\n', DIFFERS),
                         (b'k,wheel_sha256,v\n1,new,0.5\n', DIFFERS)):
        res = compare.compare_csv_streams(io.BytesIO(new), io.BytesIO(stored), ['wheel_sha256'])
        assert res.verdict == verdict
        assert compare.compare_csv_bytes(new, stored, ['wheel_sha256']).verdict == verdict


# ---------------------------------------------------------------- text
def test_text():
    ref = b'one\ntwo\nthree\n'
    assert compare.compare_text_bytes(ref, ref).verdict == IDENTICAL
    crlf = compare.compare_text_bytes(b'one\r\ntwo\r\nthree\r\n', ref)
    assert crlf.verdict == WITHIN and crlf.failed == 0
    changed = compare.compare_text_bytes(b'one\ntwo\nthee\n', ref)
    assert changed.verdict == DIFFERS and changed.first.startswith('line 3')
    assert compare.compare_text_bytes(b'one\ntwo\n', ref).verdict == DIFFERS


def test_text_masked_line():
    ref = b'title\nPanel-MIC 3.0.0 from `a.whl` (SHA-256 old)\nbody\n'
    new = b'title\nPanel-MIC 3.0.0 from `a.whl` (SHA-256 new)\nbody\n'
    pattern = compare.CLUSTER_MASKS['work/hp/out/cluster_report.md']['line_regex']
    res = compare.compare_text_bytes(new, ref, pattern)
    assert res.verdict == IDENTICAL and res.masked == ['line 2']
    assert compare.compare_text_bytes(new, ref).verdict == DIFFERS
    assert compare.compare_text_bytes(new.replace(b'body', b'bodies'), ref, pattern).verdict == DIFFERS


def test_bytes_and_sha256():
    assert compare.compare_bytes(b'a', b'a').verdict == IDENTICAL
    assert compare.compare_bytes(b'a', b'b').verdict == DIFFERS
    digest = compare.sha256_bytes(b'page')
    assert compare.compare_sha256(b'page', digest, 4).verdict == IDENTICAL
    res = compare.compare_sha256(b'pagf', digest, 4)
    assert res.verdict == DIFFERS and digest in res.first


# ---------------------------------------------------------------- masked digest
def test_masked_csv_digest_restores_the_recorded_bytes():
    old, new = 'a' * 64, 'b' * 64
    original = f'k,wheel_sha256,v\n1,{old},0.5\n2,{old},"x,y"\n'.encode()
    rerun = original.replace(old.encode(), new.encode())
    digest, size, rows, replaced, problems = compare.masked_csv_digest(io.BytesIO(rerun), 'wheel_sha256', new, old)
    assert (digest, size, rows, replaced, problems) == (compare.sha256_bytes(original), len(original), 2, 2, [])


def test_masked_csv_digest_detects_another_change():
    old, new = 'a' * 64, 'b' * 64
    original = f'k,wheel_sha256,v\n1,{old},0.5\n'.encode()
    rerun = f'k,wheel_sha256,v\n1,{new},0.6\n'.encode()
    digest = compare.masked_csv_digest(io.BytesIO(rerun), 'wheel_sha256', new, old)[0]
    assert digest != compare.sha256_bytes(original)


def test_masked_csv_digest_value_in_another_column_is_a_problem():
    old, new = 'a' * 64, 'b' * 64
    rerun = f'k,wheel_sha256,v\n{new},{old},0.5\n'.encode()
    problems = compare.masked_csv_digest(io.BytesIO(rerun), 'wheel_sha256', new, old)[4]
    assert problems and 'line 2' in problems[0]
    assert compare.masked_csv_digest(io.BytesIO(b'k,v\n1,2\n'), 'wheel_sha256', new, old)[4] == ['no column wheel_sha256']


def test_mask_list_names_only_provenance_fields():
    allowed = {'panel_mic', 'wheel', 'wheel_sha256', 'platform', 'sha256', '0', '1', 'max_rel_diff'}
    for path, mask in compare.CLUSTER_MASKS.items():
        assert path.startswith('work/hp/out/cluster_')
        assert set(mask) <= {'json', 'csv_columns', 'line_regex'}
        for pointer in mask.get('json', []):
            assert pointer.rsplit('/', 1)[1] in allowed
        assert mask.get('csv_columns', ['panel_mic_version', 'wheel_sha256']) == ['panel_mic_version', 'wheel_sha256']
    assert compare.CLUSTER_MASKS['work/hp/out/cluster_gates.json']['json'] == ['/G8_consistency/provenance/0/0',
                                                                             '/G8_consistency/provenance/0/1']
    provenance = ['/provenance/panel_mic', '/provenance/wheel', '/provenance/wheel_sha256', '/provenance/platform']
    assert compare.CLUSTER_MASKS['work/hp/out/cluster_summary.json']['json'] == provenance
    # cluster_checks.json: the same, and the largest relative difference of the self-test (computer-dependent)
    assert compare.CLUSTER_MASKS['work/hp/out/cluster_checks.json']['json'] == provenance + ['/selftest/max_rel_diff']
    assert compare.SELFTEST_FILE == 'work/hp/out/cluster_checks.json'
    assert [p for m in compare.CLUSTER_MASKS.values() for p in m.get('json', []) if 'max_rel_diff' in p] == [
        compare.SELFTEST_POINTER + '/' + compare.SELFTEST_RESIDUAL]
    assert compare.EXCLUDED_MASK_COLUMNS == ['wheel_sha256', 'panel_mic_version']
    assert compare.STUDY_PANEL_MIC_VERSION == '3.0.0'


# ---------------------------------------------------------------- Panel-MIC 3.1.0 against the stored 3.0.0 fields
def test_report_line_of_another_panel_mic_version_is_masked_only_with_the_mask():
    ref = b'title\nPanel-MIC 3.0.0 from `panel_mic-3.0.0-py3-none-any.whl` (SHA-256 old)\nbody\n'
    new = b'title\nPanel-MIC 3.1.0 from `panel_mic-3.1.0-py3-none-any.whl` (SHA-256 new)\nbody\n'
    pattern = compare.CLUSTER_MASKS['work/hp/out/cluster_report.md']['line_regex']
    res = compare.compare_text_bytes(new, ref, pattern)                       # full-cluster mode
    assert res.verdict == IDENTICAL and res.masked == ['line 2']
    res = compare.compare_text_bytes(new, ref)                                # every other mode
    assert res.verdict == DIFFERS and res.first.startswith('line 2')
    other = b'title\nPanel-MIC 3.1.0 is used here\nbody\n'                    # not the provenance line
    assert compare.compare_text_bytes(other, ref, pattern).verdict == DIFFERS


def test_csv_that_differs_only_in_the_panel_mic_version_is_masked():
    mask = compare.CLUSTER_MASKS['work/hp/out/cluster_mc.csv']['csv_columns']
    stored = b'k,v,panel_mic_version,wheel_sha256\n1,0.5,3.0.0,old\n2,0.25,3.0.0,old\n'
    rerun = b'k,v,panel_mic_version,wheel_sha256\n1,0.5,3.1.0,new\n2,0.25,3.1.0,new\n'
    res = compare.compare_csv_bytes(rerun, stored, mask)
    assert res.verdict == IDENTICAL and res.masked == ['column panel_mic_version', 'column wheel_sha256']
    assert compare.compare_csv_bytes(rerun, stored).verdict == DIFFERS     # compared when the mask is off
    changed = rerun.replace(b'0.25', b'0.3')                                 # another column differs as well
    res = compare.compare_csv_bytes(changed, stored, mask)
    assert res.verdict == DIFFERS and 'column v' in res.first


def test_masked_digest_sets_back_both_columns():
    study_wheel, s2_wheel = compare.STUDY_WHEEL_SHA256, 'c' * 64
    original = (f'n,W,B,panel_mic_version,wheel_sha256\n1,-1,2,3.0.0,{study_wheel}\n'
                f'2,0,3,3.0.0,{study_wheel}\n').encode()
    rerun = original.replace(study_wheel.encode(), s2_wheel.encode()).replace(b'3.0.0', b'3.1.0')
    digest, size, rows, replaced, problems = compare.masked_csv_digest_columns(
        io.BytesIO(rerun), [('wheel_sha256', s2_wheel, study_wheel),
                            ('panel_mic_version', '3.1.0', compare.STUDY_PANEL_MIC_VERSION)])
    assert (digest, size, rows, problems) == (compare.sha256_bytes(original), len(original), 2, [])
    assert replaced == {'wheel_sha256': 2, 'panel_mic_version': 2}
    one_column = compare.masked_csv_digest_columns(io.BytesIO(rerun), [('wheel_sha256', s2_wheel, study_wheel)])
    assert one_column[0] != compare.sha256_bytes(original)                   # the version alone is not set back
    changed = rerun.replace(b'1,-1,2,', b'1,-1,3,')
    assert compare.masked_csv_digest_columns(
        io.BytesIO(changed), [('wheel_sha256', s2_wheel, study_wheel),
                              ('panel_mic_version', '3.1.0', '3.0.0')])[0] != compare.sha256_bytes(original)
    misplaced = rerun.replace(b'2,0,3,', b'2,3.1.0,3,')                      # the version in another column
    problems = compare.masked_csv_digest_columns(io.BytesIO(misplaced), [('panel_mic_version', '3.1.0', '3.0.0')])[4]
    assert problems == ['line 3: the value to mask is not in column panel_mic_version only']
    assert compare.masked_csv_digest_columns(io.BytesIO(b'k\n1\n'), [('panel_mic_version', '3.1.0', '3.0.0')])[4] == \
        ['no column panel_mic_version']


# ---------------------------------------------------------------- workbooks
CORE = ('<?xml version="1.0"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/'
        'core-properties" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        '<dcterms:created xsi:type="dcterms:W3CDTF">{t}</dcterms:created>'
        '<dcterms:modified xsi:type="dcterms:W3CDTF">{t}</dcterms:modified></cp:coreProperties>')
MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
RELS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'


def workbook(value='0.5', text='label', when='2026-01-01T00:00:00Z', date=(2026, 1, 1, 0, 0, 0), extra_cell=''):
    sheet = (f'<worksheet xmlns="{MAIN}"><dimension ref="A1:B1"/><sheetData><row r="1">'
             f'<c r="A1" t="inlineStr"><is><t>{text}</t></is></c><c r="B1" t="n"><v>{value}</v></c>{extra_cell}'
             f'</row></sheetData></worksheet>')
    parts = [
        ('docProps/core.xml', CORE.format(t=when)),
        ('xl/workbook.xml', f'<workbook xmlns="{MAIN}" xmlns:r="{RELS}"><sheets>'
                            f'<sheet name="Data" sheetId="1" r:id="rId1"/></sheets></workbook>'),
        ('xl/_rels/workbook.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
                                       'relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>'),
        ('xl/worksheets/sheet1.xml', sheet),
    ]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, content in parts:
            z.writestr(zipfile.ZipInfo(name, date_time=date), content)
    return buf.getvalue()


def test_mask_core_removes_only_the_times():
    a = CORE.format(t='2026-01-01T00:00:00Z').encode()
    b = CORE.format(t='2027-05-05T05:05:05Z').encode()
    assert a != b and compare.mask_core(a) == compare.mask_core(b)
    assert b'dcterms:created' in compare.mask_core(a)


def test_workbook_written_at_another_time_is_identical_in_content():
    ref = workbook()
    new = workbook(when='2027-05-05T05:05:05Z', date=(2027, 5, 5, 5, 5, 4))
    assert ref != new
    res = compare.compare_xlsx_members(new, compare.xlsx_digest(ref))
    assert res.verdict == IDENTICAL and res.values == 4 and res.masked


def test_workbook_with_another_value_differs_by_members():
    res = compare.compare_xlsx_members(workbook(value='0.6'), compare.xlsx_digest(workbook()))
    assert res.verdict == DIFFERS and 'xl/worksheets/sheet1.xml' in res.first


def test_workbook_member_missing_or_not_a_workbook():
    digest = compare.xlsx_digest(workbook())
    digest['member_order'].append('xl/styles.xml')
    assert compare.compare_xlsx_members(workbook(), digest).verdict == DIFFERS
    assert compare.compare_xlsx_members(b'not a zip', compare.xlsx_digest(workbook())).verdict == DIFFERS


def test_workbook_cells():
    ref = workbook()
    assert compare.compare_xlsx_cells(workbook(when='2027-05-05T05:05:05Z'), ref).verdict == IDENTICAL
    within = compare.compare_xlsx_cells(workbook(value='0.50000000000000011'), ref)
    assert within.verdict == WITHIN and within.differing == 1 and 'cell B1' in within.first
    assert compare.compare_xlsx_cells(workbook(value='0.6'), ref).verdict == DIFFERS
    assert compare.compare_xlsx_cells(workbook(text='other'), ref).verdict == DIFFERS
    extra = compare.compare_xlsx_cells(workbook(extra_cell='<c r="C1" t="n"><v>1</v></c>'), ref)
    assert extra.verdict == DIFFERS and 'C1' in extra.first


def test_xlsx_cells_reads_types_and_values():
    cells = compare.xlsx_cells(workbook())['Data']['cells']
    assert cells['A1'][:2] == ('inlineStr', 'label') and cells['B1'][:2] == ('n', '0.5')


# ---------------------------------------------------------------- verdicts
def test_worst():
    assert compare.worst([IDENTICAL, WITHIN]) == WITHIN
    assert compare.worst([IDENTICAL, DIFFERS, WITHIN]) == DIFFERS
    assert compare.worst([IDENTICAL]) == IDENTICAL
    assert compare.worst([]) is None


def test_result_close_rules():
    assert compare.Result('bytes').close(bytes_equal=True).verdict == IDENTICAL
    assert compare.Result('values').close().verdict == WITHIN          # bytes differ: never identical
    assert compare.Result('values').close(by_design=True).verdict == IDENTICAL
    res = compare.Result('values')
    res.soft('x', 1.0, 1.0, 1e-15)
    assert res.close(by_design=True).verdict == WITHIN
    res.hard('y', 1, 2)
    assert res.close(bytes_equal=True).verdict == DIFFERS
