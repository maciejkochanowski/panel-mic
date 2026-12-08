"""The observation model: intervals, endpoints and metadata."""
import math

import pytest

from panel_mic import Reference, ValidationError


def test_points_and_closed_lower_endpoints_have_exact_tail_indicators():
    r=Reference.from_intervals([{'point':2.,'count':3},
        {'lower':2.,'upper':4.,'count':2},
        {'lower':2.,'upper':None,'lower_closed':True,'count':1},
        {'lower':0.,'upper':None,'count':1}])
    assert r.n==7
    assert r.tail_counts(2.)==(2,4)
    assert r.tail_counts(1.5)==(6,7)
    assert r.tail_counts(4.)==(0,2)
    assert r.tail_counts(0.)==(7,7)

@pytest.mark.parametrize('row',[
    {'point':0,'count':1},{'point':True,'count':1},
    {'point':math.inf,'count':1},{'point':1,'lower':0,'count':1},
    {'lower':2,'upper':2,'lower_closed':False,'count':1},
    {'lower':0,'upper':2,'lower_closed':True,'count':1},
    {'lower':1,'upper':2,'lower_closed':1,'count':1}])
def test_invalid_endpoint_contract_is_rejected(row):
    with pytest.raises(ValidationError):Reference.from_intervals([row])


@pytest.mark.parametrize('metadata', [
    {'source_score': math.inf}, {'nested': [math.nan]}, {'unsupported': object()},
])
def test_metadata_cannot_break_promised_json_output(metadata):
    with pytest.raises(ValidationError):
        Reference([1], [2000, 0], iid=True, metadata=metadata)

def test_nested_metadata_keys_cannot_silently_collide():
    with pytest.raises(ValidationError):
        Reference([1], [1, 0], metadata={'source': {1: 'discarded', '1': 'retained'}})

def test_metadata_nested_input_is_copied():
    original = {'source': {'labels': ['initial']}}
    reference = Reference([1], [1, 0], metadata=original)
    original['source']['labels'].append('later')
    assert reference.metadata == {'source': {'labels': ['initial']}}
