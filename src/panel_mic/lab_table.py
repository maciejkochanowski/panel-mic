"""Laboratory tables: one reference per species, drug, panel and stratum, analysed with the counting rule.

An empty or missing reading is not a reading: it is left out of n and counted separately.
Invalid cohorts remain visible in the output with named reasons.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path
from ._version import __version__
from .errors import ValidationError, PanelMICError
from .request import analyze, percentiles, DEFAULT_PERCENTILES
from .models import grid as validate_grid
from .wording import check_design_effect
from . import table_input as old


def _reference(cell, declared, iid):
    if not cell.species or not cell.drug:
        raise ValidationError('MISSING_SPECIES_OR_DRUG')
    if any(not v for v in cell.strata):
        raise ValidationError('MISSING_STRATUM')
    if cell.problems:
        raise ValidationError(', '.join(f'{k}:{v}' for k,v in sorted(cell.problems.items())))
    panel=declared.get(old._key(cell.panel),{})
    if old._key(cell.drug) not in panel:
        raise ValidationError('PANEL_NOT_DECLARED')
    raw=panel[old._key(cell.drug)]
    # Validate first without float coercion: booleans, malformed values and duplicates fail.
    validate_grid(raw)
    series=old._declared_series(raw)
    if series is None:
        raise ValidationError('INVALID_DECLARED_PANEL')
    observations=Counter()
    partners=[];with_partner=0;aliases={};issues=Counter()
    for value in cell.readings:
        parsed=old._parse(value)
        if parsed is None:
            issues['UNPARSEABLE_READING']+=1
            continue
        op,v,partner=parsed
        if partner is not None:
            if not 0<partner<float('inf'):
                issues['INVALID_SECOND_COMPONENT']+=1;continue
            partners.append((v,partner));with_partner+=1
        i=old._declared_index_of(v,series)
        if i is None:
            issues['READING_NOT_ON_PANEL']+=1;continue
        c=series[i]
        if v!=c:aliases[old._format(v)]=old._format(c)
        # As in v1, a numerical panel reading denotes the tested interval.
        # Signed results retain their literal bound; '<' is conservatively closed.
        if op=='=':lo,hi,closed=(series[i-1] if i else 0.),c,False
        elif op in ('<=','<'):lo,hi,closed=0.,c,False
        else:lo,hi,closed=c,None,op=='>='
        observations[(lo,hi,closed)]+=1
    if partners and (with_partner!=len(cell.readings) or not old._consistent_partner(partners)):
        issues['INCONSISTENT_OR_MISSING_SECOND_COMPONENT']+=1
    if issues:
        raise ValidationError(', '.join(f'{k}:{v}' for k,v in sorted(issues.items())))
    n=len(cell.readings)
    if n<1:raise ValidationError('NO_READINGS')
    rows=[dict(lower=lo,upper=hi,count=count,lower_closed=closed)
          for (lo,hi,closed),count in observations.items()]
    ref={'intervals':rows,'iid':iid,'unit':'mg/L','label':' | '.join((cell.species,cell.drug,cell.panel,*cell.strata)),
         'metadata':{'original_n':n,'missing_readings':cell.missing,'concentration_aliases':aliases,
                     'observation_scheme':'TRUTHFUL_PANEL_INTERVALS','concentrations_source':'DECLARED'}}
    return ref,series


def analyse_table(path,panels,*,wide=False,unit_column=None,drug_columns=None,group_by=None,
                  sheet=None,iid=False,ps=DEFAULT_PERCENTILES,alpha=.025,design_effect=1):
    """Return every species/drug/panel/stratum, including refused cells."""
    if type(iid) is not bool:raise ValidationError('iid must be Boolean')
    ps=percentiles(ps)
    design_effect=check_design_effect(design_effect)
    if panels is None:raise ValidationError('a declared panel map is required; do not infer physical limits from observed MICs')
    if wide and not drug_columns:raise ValidationError('--wide requires explicit --drug-column declarations')
    if not wide and drug_columns:raise ValidationError('--drug-column requires --wide')
    if group_by and len(set(x.strip().casefold() for x in group_by))!=len(group_by):raise ValidationError('duplicate grouping columns')
    if drug_columns and len(set(x.strip().casefold() for x in drug_columns))!=len(drug_columns):raise ValidationError('duplicate drug columns')
    try:
        declared=old._normalise_panels(panels)
        cells=old.read_long_table(path,wide=wide,unit_column=unit_column,drug_columns=drug_columns,
                                  group_by=group_by,sheet=sheet)
    except PanelMICError as exc:
        raise ValidationError(str(exc)) from exc
    if not cells:raise ValidationError('no data rows')
    out=[]
    for cell in cells.values():
        row={'species':cell.species,'drug':cell.drug,'panel':cell.panel,
             'strata':dict(zip(group_by or [],cell.strata)), 'n':None,
             'n_input_rows':len(cell.readings)+cell.missing+cell.duplicates_removed+sum(cell.problems.values()),
             'missing_readings':cell.missing,'duplicates_removed':cell.duplicates_removed,
             'iid_declared':iid,'unit_selection':'FIRST_ROW_BEFORE_MIC' if unit_column else 'NONE',
             'reference':None,'grid':None,'results':[],'status':'REFUSED','reason':None}
        try:
            ref,g=_reference(cell,declared,iid)
            row.update(n=ref['metadata']['original_n'],reference=ref,grid=g)
            row['results']=analyze({'operation':'report','reference':ref,'grid':g,
                                    'percentiles':ps,'parameters':{'alpha':alpha,'design_effect':design_effect}})
            row['status']='ANALYSED' if iid else 'IID_NOT_DECLARED'
        except (ValidationError,PanelMICError,OverflowError) as exc:
            row['reason']=str(exc)
        out.append(row)
    refused=sum(r['status']=='REFUSED' for r in out)
    return {'schema_version':'panel_mic.table/v3','software_version':__version__,
            'status':'COMPLETED_WITH_ERRORS' if refused else 'COMPLETED','cohorts_invalid':refused,
            'input':{'filename':Path(path).name,'sha256':hashlib.sha256(Path(path).read_bytes()).hexdigest(),
                     'panel_map_sha256':hashlib.sha256(json.dumps(panels,sort_keys=True,allow_nan=False).encode()).hexdigest(),
                     'unit_column':unit_column,'sheet':sheet,'wide':wide,'drug_columns':drug_columns,
                     'group_by':group_by or [],'mic_unit':'mg/L (ug/mL equivalent)'},
            'scope':'Each group and percentile is tested separately, without correction for multiple testing. Independence is a user declaration.',
            'cells':out}
