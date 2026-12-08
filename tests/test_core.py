import math
from fractions import Fraction
from math import comb
import pytest

def test_reference_rejects_silent_count_casts():
    from panel_mic import Reference, ValidationError
    for counts in ([.9,200.9,0],[True,2,0],[-1,3,0],[1.0,2,0],['1',2,0]):
        with pytest.raises(ValidationError): Reference([1,2],counts,iid=True)

def test_reference_endpoints():
    from panel_mic import Reference
    r=Reference([1,2],[5,3,2],iid=True)
    assert r.n==10
    assert r.tail_counts(1)==(5,5)
    assert r.tail_counts(2)==(2,2)
    assert r.tail_counts(1.5)==(2,5)
    assert r.tail_counts(4)==(0,2)
    z=Reference([.1,.3,2.7],[1,2,3,4],iid=True)
    assert z.thresholds==(.1,.3,2.7)
    assert z.tail_counts(.3)==(7,7)

@pytest.mark.parametrize('t,c',[([1,1],[1,2,3]),([2,1],[1,2,3]),([0],[1,2]),([math.nan],[1,2]),([1],[0,0]),([1],[1])])
def test_bad_reference(t,c):
    from panel_mic import Reference,ValidationError
    with pytest.raises(ValidationError): Reference(t,c)

def test_missing_outcomes_retained():
    from panel_mic import Reference
    r=Reference.from_intervals([{'lower':None,'upper':None,'count':3},{'lower':1,'upper':2,'count':7}],iid=True)
    assert r.n==10 and r.tail_counts(2)==(0,3)

def test_exact_cutoffs():
    from panel_mic.numerics import binomial_cutoff
    for n,q,k in [(367,.01,None),(368,.01,0),(1000,.01,3),(3687,.001,None),(3688,.001,0)]:
        assert binomial_cutoff(n,q,.025)==k
    assert binomial_cutoff(1,.75,.25)==0
    assert binomial_cutoff(2,.75,.4375)==1
    for k,expected in [(3,True),(4,False)]:
        v=sum(Fraction(comb(1000,j)*99**(1000-j),100**1000) for j in range(k+1))
        assert (v<=Fraction(1,40))==expected

def test_one_ulp_probability_boundary_uses_exact_small_sample_comparison():
    from panel_mic.numerics import binomial_cutoff
    assert binomial_cutoff(2,.75,math.nextafter(.4375,0))==0
    assert binomial_cutoff(2,.75,.4375)==1

@pytest.mark.parametrize('kwargs',[{'iid':'yes'},{'unit':''},{'label':False},{'metadata':[]},{'metadata':{'original_n':5}}])
def test_reference_declarations_and_denominator(kwargs):
    from panel_mic import Reference,ValidationError
    with pytest.raises(ValidationError):Reference([1],[2,0],**kwargs)

@pytest.mark.parametrize('rows',[None,[{}],[{'lower':2,'upper':1,'count':2}],[{'lower':0,'upper':1,'count':-1}]])
def test_bad_interval_rows(rows):
    from panel_mic import Reference,ValidationError
    with pytest.raises(ValidationError):Reference.from_intervals(rows)


def test_minimum_reference():
    from panel_mic.numerics import minimum_reference
    q=.002297595743084674  # future tail target for 1,000 isolates (version 2.0)
    assert minimum_reference(q)==1303
    assert minimum_reference((q-.001)/.999)==2305
    assert minimum_reference((q-.002)/.998)==10045


def test_nonsequence_inputs_and_parameter_guards():
    from panel_mic import Reference,ValidationError
    from panel_mic.numerics import cp_upper,minimum_reference
    for t,c in [(None,[1,0]),([1],None)]:
        with pytest.raises(ValidationError):Reference(t,c)
    with pytest.raises(ValidationError):cp_upper(3,2,.05)
    assert minimum_reference(0) is None
