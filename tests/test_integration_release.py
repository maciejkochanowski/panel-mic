"""Regression specifications for the public interface."""
import json
import pytest
from panel_mic.errors import ValidationError
from panel_mic.request import analyze, load_ref

@pytest.mark.parametrize('reference', [
 {'thresholds':[1], 'counts':[36,0], 'iid':True, 'metadata':{'original_n':50}},
 {'thresholds':[1], 'counts':[36,0], 'observations':[{'point':1,'count':36}], 'iid':True},
 {'thresholds':[1], 'counts':[36,0], 'unresolved_count':14, 'iid':True},
 {'thresholds':[1], 'counts':[36,0], 'intervals':[{'point':1,'count':36}], 'iid':True},
])
def test_reference_contradictions(reference):
    with pytest.raises(ValidationError):
        load_ref(reference)

def test_unknown_operation_parameter_is_not_ignored():
    with pytest.raises(ValidationError):
        analyze({'reference':{'thresholds':[1],'counts':[36,0],'iid':True}, 'percentiles':[.9], 'parameters':{'typo':2}})

def test_cli_and_table_preserve_denominator(tmp_path,capsys):
    from panel_mic.cli import main
    p=tmp_path/'lab.csv'; p.write_text('species,drug,panel,id,mic\n'+'E. coli,TET,A,i1,\nE. coli,TET,A,i1,1\n'+''.join(f'E. coli,TET,A,i{i},1\n' for i in range(2,37)))
    d=tmp_path/'panels.json'; d.write_text(json.dumps({'A':{'TET':[1,2,4]}}))
    o=tmp_path/'out.json'
    assert main(['analyse',str(p),'--panels',str(d),'--iid','--unit-column','id','--percentile','.9','--output',str(o),'--json'])==0
    cell=json.loads(o.read_text(encoding='utf-8'))['cells'][0]
    # i1: the first row is selected before its reading is examined; it is missing, so not counted
    assert cell['n']==35 and cell['missing_readings']==1 and cell['duplicates_removed']==1
    r=cell['results'][0]
    assert (r['possible'],r['decision'],r['unresolved_type'])==(0,'unresolved','too few isolates')


def test_interval_request_needs_fixed_grid_even_when_thresholds_can_be_inferred():
    for alias in ('intervals','observations'):
        with pytest.raises(ValidationError,match='Declare the tested concentrations'):
            analyze({'reference':{alias:[{'point':1,'count':36}],'iid':True},'percentiles':[.9]})


def test_tabular_declared_bounds_and_missing_units(tmp_path):
    from panel_mic.lab_table import analyse_table
    p=tmp_path/'s.csv';p.write_text('species,drug,panel,id,mic\nE. coli,TET,A,i1,>4\nE. coli,TET,A,i2,>=4\nE. coli,TET,A,i3,<=2\nE. coli,TET,A,i4,\nE. coli,TET,A,i5,2\nSalmonella,TET,A,,\n')
    z=analyse_table(p,{'A':{'TET':[1,2,4]}},iid=True,unit_column='id',ps=[.9])
    c=z['cells'][0];r=c['results'][0]
    assert c['n']==4 and c['missing_readings']==1 and (r['A'],r['M'],r['possible'])==(1,1,2)
    assert z['cells'][1]['status']=='REFUSED' and 'MISSING_UNIT' in z['cells'][1]['reason']
    assert z['cohorts_invalid']==1


def test_no_inference_without_iid(tmp_path,capsys):
    from panel_mic.cli import main
    p=tmp_path/'r.json';p.write_text(json.dumps({'reference':{'thresholds':[1],'counts':[36,0]}}))
    assert main(['analyse',str(p)])==0
    msg=' '.join(capsys.readouterr().out.split())
    assert 'Declare that the isolates are independent and representative' in msg and 'Version 3.0.0 wording:' not in msg


def test_wide_excel_matches_csv(tmp_path):
    from panel_mic.lab_table import analyse_table
    from openpyxl import Workbook
    rows=[['species','panel','id','year','TET','AMP'],['E. coli','A','one',2020,1,None],['E. coli','A','two',2020,'>4',2],['E. coli','A','three',2020,'>=4','<=1']]
    w=Workbook();ws=w.active;ws.title='MIC'
    for r in rows:ws.append(r)
    f=tmp_path/'lab.xlsx';w.save(f)
    import csv
    p=tmp_path/'lab.csv'
    with p.open('w',newline='') as h:csv.writer(h).writerows(rows)
    d={'A':{'TET':[1,2,4],'AMP':[1,2,4]}}
    kw=dict(wide=True,unit_column='id',drug_columns=['TET','AMP'],group_by=['year'],iid=True,ps=[.9])
    a=analyse_table(f,d,sheet='MIC',**kw);b=analyse_table(p,d,**kw)
    assert a['cells']==b['cells']
    assert a['cells'][1]['missing_readings']==1 and a['cells'][1]['n']==2


def test_declared_grid_required_and_invalid_rows_refused(tmp_path):
    from panel_mic.lab_table import analyse_table
    p=tmp_path/'lab.csv';p.write_text('species,drug,panel,mic\nE. coli,TET,A,1\nE. coli,TET,A,3\nSalmonella,TET,B,1\n')
    with pytest.raises(ValidationError):analyse_table(p,None,iid=True)
    z=analyse_table(p,{'A':{'TET':[1,2,4]}},iid=True,ps=[.9]);assert z['cohorts_invalid']==2
    assert 'READING_NOT_ON_PANEL' in z['cells'][0]['reason']
    assert 'PANEL_NOT_DECLARED' in z['cells'][1]['reason']


def test_duplicate_json_and_unknown_parameters_fail_without_traceback(tmp_path,capsys):
    from panel_mic.cli import main
    p=tmp_path/'r.json'
    for text in ['{"reference":{},"reference":{}}','{"reference":{"thresholds":[1],"counts":[36,0],"iid":true},"parameters":{"extra":1}}']:
        p.write_text(text)
        with pytest.raises(SystemExit) as e:main(['analyse',str(p)])
        assert e.value.code==2 and 'Traceback' not in capsys.readouterr().err


def test_outputs_do_not_replace_input_or_existing_files(tmp_path,capsys):
    from panel_mic.cli import main
    p=tmp_path/'r.json';p.write_text(json.dumps({'reference':{'thresholds':[1],'counts':[36,0],'iid':True}}))
    orig=p.read_bytes();q=tmp_path/'out.json';q.write_text('previous')
    for dst in (p,q):
        with pytest.raises(SystemExit) as e:main(['analyse',str(p),'--output',str(dst)])
        assert e.value.code==2
    assert p.read_bytes()==orig and q.read_text()=='previous'


def test_public_python_api_requires_explicit_reporting_grid_for_interval_data():
    from panel_mic import Reference,report
    r=Reference.from_intervals([{'point':1,'count':36}],iid=True)
    with pytest.raises(ValidationError,match='Declare the tested concentrations'):
        report(r,.9)
    assert report(r,.9,grid=[1,2])['decision']=='within the panel'


def test_text_and_table_use_the_decision_words(tmp_path,capsys):
    from panel_mic.cli import main
    p=tmp_path/'lab.csv'; p.write_text('species,drug,panel,mic\n'+'C. jejuni,CIP,EU,>16\n'*19+'C. jejuni,CIP,EU,0.25\n'*142)
    d=tmp_path/'panels.json'; d.write_text(json.dumps({'EU':{'CIP':[0.12,0.25,0.5,1,2,4,8,16]}}))
    t=tmp_path/'out.tsv'
    assert main(['analyse',str(p),'--panels',str(d),'--iid','--percentile','.9','--table',str(t)])==0
    text=' '.join(capsys.readouterr().out.split())
    assert '161 isolates tested; 19 read above 16 mg/L, 0 unclear at 16 mg/L (n = 161, A = 19, M = 0)' in text
    assert 'MIC90 not determined' in text and 'Decision: unresolved (readings above U)' in text
    assert 'Version 3.0.0 wording: not determined: 19 of 161 readings above 16 mg/L' in text
    head,row=[line.split('\t') for line in t.read_text(encoding='utf-8').splitlines()[:2]]
    cell=dict(zip(head,row))
    assert (cell['A'],cell['M'],cell['possible'],cell['verdict'],cell['decision'],cell['unresolved_type'])==('19','0','19','UNDECIDED','unresolved','readings above U')
    assert cell['report_as']=='not determined: 19 of 161 readings above 16 mg/L' and cell['sample']=='>16'


def test_nonfinite_json_constants_are_refused(tmp_path,capsys):
    from panel_mic.cli import main
    p=tmp_path/'r.json'
    for text in ['{"reference":{"thresholds":[1],"counts":[36,0],"iid":true},"threshold":NaN}',
                 '{"reference":{"thresholds":[1],"counts":[36,0],"iid":true,"metadata":{"x":Infinity}}}']:
        p.write_text(text)
        with pytest.raises(SystemExit) as e:main(['analyse',str(p)])
        err=capsys.readouterr().err
        assert e.value.code==2 and 'nonfinite JSON constant' in err and 'Traceback' not in err


def test_removed_commands_are_refused(tmp_path,capsys):
    from panel_mic.cli import main
    p=tmp_path/'r.json'; p.write_text('{"reference":{"thresholds":[1],"counts":[36,0],"iid":true}}')
    for op in ('assess-upper','design-upper','frontier-upper','diagnose-upper','protocol-assurance','batch','plan','design'):
        with pytest.raises(SystemExit) as e:main([op,str(p)])
        assert e.value.code==2 and 'is not a command' in capsys.readouterr().err
