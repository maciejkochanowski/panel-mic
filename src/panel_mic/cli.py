"""The panel-mic command: analyse and certify."""
import argparse
import csv
import io
import json
from pathlib import Path
import sys
from ._version import __version__
from .errors import ValidationError, PanelMICError
from .request import analyze, read_json, DEFAULT_PERCENTILES
from .lab_table import analyse_table
from .wording import name

PUBLIC={'analyse':'report','analyze':'report','certify':'certify'}
NOTE=('Decisions assume independent, representative isolates and correct readings; each group and percentile '
      'is tested separately. Research use, not a clinical interpretation.')


def _request(doc,operation,iid,ps,deff=None):
    if not isinstance(doc,dict):raise ValidationError('supply a JSON request object')
    doc=dict(doc)
    existing=doc.get('operation')
    if existing is not None and PUBLIC.get(existing,existing)!=operation:
        raise ValidationError('JSON operation conflicts with the CLI command')
    doc['operation']=operation
    if not isinstance(doc.get('reference'),dict):raise ValidationError('request requires a reference object')
    doc['reference']=dict(doc['reference'])
    if iid:
        if doc['reference'].get('iid',True) is not True:
            raise ValidationError('--iid conflicts with JSON iid=false; resolve the sampling declaration')
        doc['reference']['iid']=True
    if ps:
        if operation!='report':raise ValidationError('--percentile is for analyse; set p in JSON parameters for certify')
        if 'percentiles' in doc and tuple(doc['percentiles'])!=tuple(ps):
            raise ValidationError('--percentile conflicts with JSON percentiles')
        doc['percentiles']=ps
    if deff is not None:
        if operation!='report':raise ValidationError('--design-effect is for analyse')
        args=dict(doc.get('parameters') or {})
        if 'design_effect' in args and args['design_effect']!=deff:
            raise ValidationError('--design-effect conflicts with JSON parameters')
        args['design_effect']=deff
        doc['parameters']=args
    return doc


def _counts(c):
    return f"n = {c['n']}, A = {c['A']}, M = {c['M']}"


def _decision(c):
    return c['decision']+(f" ({c['unresolved_type']})" if c['unresolved_type'] else '')


def _result(r):
    at=f"{r['threshold']:g} {r['unit']}"
    if r['decision'] is None:
        sample=f"; sample {r['quantile']} {r['sample']} {r['unit']}" if r['sample'] is not None else ''
        return [f"{r['quantile']} at {at}: {_counts(r)}{sample}; no decision without the --iid declaration"]
    deff=f"; design effect {r['design_effect']:g}, effective n = {r['effective_n']:.4g}" if r['design_effect']!=1 else ''
    return [f"{r['quantile']} {_decision(r)} at {at} ({_counts(r)}{deff})",
            f"  Report as: {r['report_as']}",
            f"  Next step: {r['next_step']}"]


def _certify_text(c):
    lines=[f"{name(c['p'])} at {c['threshold']:g} {c['unit']}: {_decision(c) if c['decision'] else 'no decision without the --iid declaration'}",
           _counts(c)]
    if c['q_bounds'] is not None:
        lo,hi=c['q_bounds']
        lines.append(f"Exact {1-2*c['alpha']:.0%} limits for the proportion above {c['threshold']:g} {c['unit']}: {lo:.4g} to {hi:.4g}")
    n0=c['minimum_n_zero_exceedances']
    lines.append(f"Fewest isolates that can place {name(c['p'])} at or below a tested concentration: {n0 if n0 is not None else 'not computed'}")
    return lines


def _group(c):
    return ' | '.join([c['species'],c['drug'],c['panel']]+[f'{k}={v}' for k,v in c['strata'].items()])


def explain(result,operation):
    lines=[f'Panel-MIC {__version__}']
    if isinstance(result,dict) and 'cells' in result:
        for c in result['cells']:
            lines.append('')
            lines.append(_group(c))
            counted=f"n = {c['n']} readings" if c['n'] is not None else 'not counted'
            lines.append(f"{c['status']}; {counted}; empty or missing readings not counted: {c['missing_readings']}; "
                         f"duplicates removed: {c['duplicates_removed']}")
            if c['reason']:lines.append(c['reason'])
            for r in c['results']:lines.extend(_result(r))
    elif operation=='report':
        if result and result[0]['label']:lines.append(result[0]['label'])
        for r in result:lines.extend(_result(r))
    else:
        lines.extend(_certify_text(result))
    lines.append(NOTE)
    return '\n'.join(lines)+'\n'


def _table(result):
    rows=[]
    for cell in result['cells']:
        base={k:cell[k] for k in ('species','drug','panel','n','n_input_rows','missing_readings','duplicates_removed','status','reason','iid_declared')}
        base['strata']=json.dumps(cell['strata'],ensure_ascii=False,sort_keys=True)
        for r in cell['results'] or [None]:
            r=r or {}
            rows.append(dict(base,**{k:r.get(k) for k in ('quantile','p','threshold','unit','A','M','possible','design_effect','decision',
                                                          'unresolved_type','verdict','report_as','next_step','sample',
                                                          'interval_lower','interval_upper','p_above','p_inside')},
                             software_version=__version__))
    f=io.StringIO(newline='');w=csv.DictWriter(f,fieldnames=list(rows[0]),delimiter='\t');w.writeheader();w.writerows(rows)
    return f.getvalue()


def main(argv=None):
    argv=list(sys.argv[1:] if argv is None else argv)
    parser=argparse.ArgumentParser(description='Panel-MIC: decide whether MIC90, P95 and P99 lie within the dilution panel',
                                   epilog='analyse takes a JSON request or a CSV/XLSX laboratory table with a declared panel map; certify takes a JSON request.')
    parser.add_argument('--version',action='version',version=f'panel-mic {__version__}')
    parser.add_argument('operation',choices=list(PUBLIC))
    parser.add_argument('input',type=Path,help='JSON request, or a laboratory table (.csv, .tsv, .xlsx) for analyse')
    parser.add_argument('--output',type=Path,help='new output file (JSON with --json, otherwise text)')
    parser.add_argument('--json',action='store_true',help='machine-readable output')
    parser.add_argument('--text',action='store_true',help='human-readable output (default)')
    parser.add_argument('--iid',action='store_true',help='declare independent, representative isolates; not checked by the program')
    parser.add_argument('--percentile',type=float,action='append',help='analyse only; repeat for several percentiles (default 0.9, 0.95, 0.99)')
    parser.add_argument('--design-effect',type=float,metavar='D',
                        help="analyse only: design effect D from 1 to 100 for isolates clustered by farm, flock or region: "
                             "n and A + M are divided by D for 'within', n and A by 1 + 1.2 (D - 1) for 'above'; default 1")
    parser.add_argument('--panels',type=Path,help='declared panel -> drug -> tested concentrations JSON (mg/L)')
    parser.add_argument('--wide',action='store_true',help='table with one row per isolate and one column per drug; name each drug column with --drug-column')
    parser.add_argument('--drug-column',action='append',help='with --wide: a column holding the readings of one drug; repeat for each drug')
    parser.add_argument('--unit-column',help='first row per unit and group, selected before its reading is examined')
    parser.add_argument('--by',action='append',help='additional grouping column, such as source or year; repeat for several')
    parser.add_argument('--sheet',help='XLSX sheet name; default first sheet')
    parser.add_argument('--table',type=Path,help='new TSV with one row per group and percentile (table input only)')
    a=parser.parse_args(argv)
    operation=PUBLIC[a.operation]
    try:
        if a.json and a.text:raise ValidationError('choose --json or --text')
        targets=[x for x in (a.output,a.table) if x is not None]
        inputs=[x.resolve() for x in (a.input,a.panels) if x is not None]
        if len({x.resolve() for x in targets})!=len(targets) or any(x.exists() or x.resolve() in inputs for x in targets):
            raise ValidationError('output paths must be distinct, new files and must not replace input')
        if a.input.suffix.lower() in ('.csv','.tsv','.xlsx','.xlsm'):
            if operation!='report':raise ValidationError('table input is for analyse; use its exported reference in JSON for certify')
            if not a.panels:raise ValidationError('--panels required for table input')
            result=analyse_table(a.input,read_json(a.panels),wide=a.wide,unit_column=a.unit_column,
                                 drug_columns=a.drug_column,group_by=a.by,sheet=a.sheet,iid=a.iid,
                                 ps=a.percentile or DEFAULT_PERCENTILES,
                                 design_effect=1 if a.design_effect is None else a.design_effect)
        else:
            if a.panels or a.wide or a.drug_column or a.unit_column or a.by or a.sheet or a.table:
                raise ValidationError('table options require CSV/XLSX input')
            result=analyze(_request(read_json(a.input),operation,a.iid,a.percentile,a.design_effect))
        payload=json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False)+'\n' if a.json else explain(result,operation)
        outputs=[]
        if a.output:outputs.append((a.output,payload.encode('utf-8')))
        if a.table:outputs.append((a.table,_table(result).encode('utf-8')))
        # Serialize all outputs before creating files. Refuse existing paths.
        created=[]
        try:
            for path,data in outputs:
                with path.open('xb') as f:
                    created.append(path);f.write(data)
        except OSError:
            for path in created:path.unlink(missing_ok=True)
            raise
        if not a.output:
            if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
            sys.stdout.write(payload)
        return 2 if isinstance(result,dict) and result.get('cohorts_invalid',0) else 0
    except (OSError,ValueError,TypeError,OverflowError,PanelMICError) as exc:
        parser.exit(2,f'Panel-MIC: {exc}\n')

if __name__=='__main__':sys.exit(main())
