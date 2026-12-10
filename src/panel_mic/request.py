"""Validated JSON requests for analyse and certify."""
import json
from pathlib import Path
from . import shared
from .shared import message
from .models import Reference, real, grid as validate_grid
from .integrated import certify, n_zero
from .wording import report
from .errors import ValidationError
from ._version import __version__

DEFAULT_PERCENTILES = tuple(shared.DEFAULT_PERCENTILES)
OPERATIONS = {'analyse':'report','analyze':'report','report':'report','certify':'certify'}


def reference_from_dict(doc):
    if not isinstance(doc,dict): raise ValidationError('reference must be an object')
    allowed={'thresholds','counts','intervals','iid','label','unit','metadata'}
    if set(doc)-allowed: raise ValidationError('unknown reference fields: '+', '.join(sorted(set(doc)-allowed)))
    common={k:doc[k] for k in ('iid','label','unit','metadata') if k in doc}
    if 'intervals' in doc:
        if 'thresholds' in doc or 'counts' in doc: raise ValidationError('supply intervals or thresholds/counts, not both')
        return Reference.from_intervals(doc['intervals'],**common)
    if 'thresholds' not in doc or 'counts' not in doc: raise ValidationError('reference needs thresholds and counts, or intervals')
    return Reference(doc['thresholds'],doc['counts'],**common)


def _pairs(pairs):
    result={}
    for k,v in pairs:
        if k in result: raise ValidationError('duplicate JSON key: '+k)
        result[k]=v
    return result


def _constant(value):
    raise ValidationError('nonfinite JSON constant: '+value)


def read_json(path):
    with Path(path).open(encoding='utf-8-sig') as handle:
        return json.load(handle, object_pairs_hook=_pairs, parse_constant=_constant)


def load_ref(x):
    """Use the v2 contract; retain the rc1 observations alias, without ambiguity."""
    if not isinstance(x,dict):
        raise ValidationError('reference must be an object')
    x=dict(x)
    if 'observations' in x:
        if 'intervals' in x:
            raise ValidationError('supply observations or intervals, not both')
        x['intervals']=x.pop('observations')
    return reference_from_dict(x)


def percentiles(values):
    if not isinstance(values,(list,tuple)) or not values:
        raise ValidationError(message('percentiles_empty'))
    ps=tuple(real(p,'p',minimum=0,maximum=1,open_min=True,open_max=True) for p in values)
    if len(set(ps))!=len(ps):
        raise ValidationError(message('percentiles_distinct'))
    return ps


def certify_request(ref,t,p,alpha=.025):
    out=certify(ref,t,p,alpha)
    out.update(unit=ref.unit,label=ref.label,iid=ref.iid,software_version=__version__,
               minimum_n_zero_exceedances=n_zero(p,alpha),
               scope='Fixed threshold and percentile; IID assay units and truthful observations required.')
    return out


def analyze(x):
    """Run an analyse or certify request, rejecting unused or conflicting fields."""
    if not isinstance(x,dict):
        raise ValidationError('request must be an object')
    op=x.get('operation','report')
    if not isinstance(op,str) or op not in OPERATIONS:
        raise ValidationError('unknown operation')
    op=OPERATIONS[op]
    args=x.get('parameters',{})
    if not isinstance(args,dict):
        raise ValidationError('parameters must be an object')
    allowed={'operation','parameters','reference'}
    if op=='report':
        allowed.update(('grid','percentiles'))
    unknown=set(x)-allowed
    if unknown:
        raise ValidationError('unknown request fields: '+', '.join(sorted(unknown)))
    try:
        ref=load_ref(x.get('reference'))
        if op=='report':
            if set(args)-{'alpha','design_effect'}:
                raise ValidationError('analyse parameters may contain alpha and design_effect only')
            if ('intervals' in x['reference'] or 'observations' in x['reference']) and 'grid' not in x:
                raise ValidationError('Declare the tested concentrations (grid) for interval input; do not infer them from the readings.')
            g=validate_grid(x.get('grid',ref.thresholds))
            alpha,d=args.get('alpha',.025),args.get('design_effect',1)
            return [dict(report(ref,p,alpha=alpha,grid=g,design_effect=d),label=ref.label,iid=ref.iid,software_version=__version__)
                    for p in percentiles(x.get('percentiles',DEFAULT_PERCENTILES))]
        return certify_request(ref,**args)
    except (TypeError,KeyError) as exc:
        raise ValidationError(str(exc)) from exc
