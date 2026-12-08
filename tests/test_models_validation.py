"""models.py: validation of numbers, grids and references, with every refusal message asserted exactly."""
import math
import re
from fractions import Fraction

import pytest

from panel_mic import Interval, Reference, numerics
from panel_mic.errors import ValidationError
from panel_mic.models import MAX_INTEGER, grid, integer, real

MAX = 2**53 - 1


def refused(message, call, *args, **kwargs):
    with pytest.raises(ValidationError, match='^' + re.escape(message) + '$') as info:
        call(*args, **kwargs)
    return info.value


def test_M_a_real_ranges():
    """Closed ends accept the end value, open ends refuse it; values beyond an end are refused with its message."""
    assert real(1, 'x', minimum=0, maximum=1) == 1.0 and isinstance(real(1, 'x', minimum=0, maximum=1), float)
    assert real(0, 'x', minimum=0, maximum=1) == 0.0
    assert real(Fraction(1, 2), 'x', minimum=0, maximum=1) == 0.5
    assert real(-7.5, 'x') == -7.5
    refused('x is above its permitted range', real, 2, 'x', minimum=0, maximum=1)
    refused('x is above its permitted range', real, 1, 'x', minimum=0, maximum=1, open_max=True)
    refused('x is above its permitted range', real, math.nextafter(1, 2), 'x', maximum=1)
    refused('x is below its permitted range', real, 0, 'x', minimum=0, open_min=True)
    refused('x is below its permitted range', real, -1e-300, 'x', minimum=0)
    refused('y is below its permitted range', real, -1, 'y', minimum=0, maximum=1, open_max=True)
    assert real(math.nextafter(1, 0), 'x', minimum=0, maximum=1, open_min=True, open_max=True) == math.nextafter(1, 0)
    assert real(5e-324, 'x', minimum=0, open_min=True) == 5e-324
    assert real(-3, 'x', maximum=-3) == -3.0
    for bad in (math.inf, -math.inf, math.nan, True, False, '1', None, 1j):
        refused('x must be a finite real number', real, bad, 'x', minimum=0)


def test_M_a_public_probability_layer():
    refused('q is above its permitted range', numerics.probability, 1.0, 'q')
    refused('alpha is above its permitted range', numerics.error_probability, 0.5)
    refused('alpha is above its permitted range', numerics.error_probability, 0.6)
    assert numerics.error_probability(0.4999) == 0.4999


def test_integer_bounds_and_messages():
    assert MAX_INTEGER == MAX
    assert integer(MAX, 'k') == MAX and integer(0, 'k') == 0 and integer(5, 'k', 5) == 5
    assert type(integer(True + 0, 'k')) is int
    refused(f'k must be an exact integer in [0, {MAX}]', integer, MAX + 1, 'k')
    refused(f'k must be an exact integer in [0, {MAX}]', integer, -1, 'k')
    refused(f'n must be an exact integer in [1, {MAX}]', integer, 0, 'n', 1)
    refused(f'n must be an exact integer in [5, {MAX}]', integer, 4, 'n', 5)
    for bad in (True, False, 1.0, '3', None, Fraction(3, 1)):
        refused(f'k must be an exact integer in [0, {MAX}]', integer, bad, 'k')


def test_grid_validation():
    assert grid([0.5, 1, 2]) == (0.5, 1.0, 2.0)
    assert grid((3,)) == (3.0,)
    assert grid(x for x in (1, 4)) == (1.0, 4.0)
    error = refused('concentrations must be a sequence', grid, 5)
    assert isinstance(error.__cause__, TypeError)
    refused('concentrations must be a sequence', grid, None)
    refused('concentrations must be nonempty, strictly increasing and distinct', grid, [])
    refused('concentrations must be nonempty, strictly increasing and distinct', grid, [1, 1])
    refused('concentrations must be nonempty, strictly increasing and distinct', grid, [1, 2, 2])
    refused('concentrations must be nonempty, strictly increasing and distinct', grid, [2, 1])
    refused('concentration is below its permitted range', grid, [0, 1])
    refused('concentration must be a finite real number', grid, [1, math.inf])
    refused('concentration must be a finite real number', grid, [True, 2])


def test_reference_construction_and_fields():
    r = Reference([1, 2], [5, 3, 2])
    assert (r.thresholds, r.thresholds_declared, r.n, r.iid, r.label, r.unit, r.metadata) == ((1.0, 2.0), True, 10, False, '', 'mg/L', {})
    assert r.intervals == (Interval(0.0, 1.0, 5, False), Interval(1.0, 2.0, 3, False), Interval(2.0, math.inf, 2, False))
    assert Interval(1, 2, 3).lower_closed is False
    s = Reference([4], [0, 1], iid=True, label='group', unit='ug/mL', metadata={'source': ['a', 1]})
    assert (s.n, s.iid, s.label, s.unit, s.metadata) == (1, True, 'group', 'ug/mL', {'source': ['a', 1]})
    assert Reference([1], [2, 0], metadata={'original_n': 2}).metadata == {'original_n': 2}


def test_reference_refusals():
    refused('counts must be a sequence', Reference, [1], 5)
    refused('count must be an exact integer in [0, 9007199254740991]', Reference, [1], [1, -1])
    refused('m thresholds require exactly m+1 counts, including both censored tails', Reference, [1, 2], [1, 2])
    refused('m thresholds require exactly m+1 counts, including both censored tails', Reference, [1], [1, 2, 3])
    refused(f'reference denominator must be an exact integer in [1, {MAX}]', Reference, [1], [0, 0])
    refused('iid must be a Boolean declaration', Reference, [1], [2, 0], iid=1)
    refused('iid must be a Boolean declaration', Reference, [1], [2, 0], iid=None)
    refused('label and a nonempty unit must be strings', Reference, [1], [2, 0], label=None)
    refused('label and a nonempty unit must be strings', Reference, [1], [2, 0], unit='  ')
    refused('label and a nonempty unit must be strings', Reference, [1], [2, 0], unit=1)
    refused('metadata must be an object', Reference, [1], [2, 0], metadata=[1])
    refused('metadata must be an object', Reference, [1], [2, 0], metadata='x')
    refused('metadata must contain only finite JSON-compatible values', Reference, [1], [2, 0], metadata={'x': math.nan})
    error = refused('metadata must contain only finite JSON-compatible values', Reference, [1], [2, 0],
                    metadata={'a': [{'b': {3: 'x'}}]})
    assert str(error.__cause__) == 'metadata keys must be strings at every depth'
    error = refused('metadata must contain only finite JSON-compatible values', Reference, [1], [2, 0],
                    metadata={'a': ({1: 2},)})
    assert str(error.__cause__) == 'metadata keys must be strings at every depth'
    refused('original_n conflicts with the measured-cohort denominator', Reference, [1], [2, 0], metadata={'original_n': 3})
    refused(f'original_n must be an exact integer in [1, {MAX}]', Reference, [1], [2, 0], metadata={'original_n': 0})
    refused(f'original_n must be an exact integer in [1, {MAX}]', Reference, [1], [2, 0], metadata={'original_n': 2.0})


def test_M_b_lower_closed_must_be_boolean():
    """lower_closed is a declaration: only True or False is accepted (1, 0, strings, None and NumPy booleans are not)."""
    import numpy
    for v in (1, 0, 'True', None, numpy.bool_(True)):
        refused('lower_closed must be Boolean', Reference.from_intervals,
                [{'lower': 1, 'upper': 2, 'count': 1, 'lower_closed': v}])
    closed = Reference.from_intervals([{'lower': 1, 'upper': 2, 'count': 1, 'lower_closed': True}])
    open_ = Reference.from_intervals([{'lower': 1, 'upper': 2, 'count': 1, 'lower_closed': False}])
    assert closed.intervals == (Interval(1.0, 2.0, 1, True),) and open_.intervals == (Interval(1.0, 2.0, 1, False),)
    assert closed.tail_counts(1) == (0, 1) and open_.tail_counts(1) == (1, 1)


def test_from_intervals_rows_and_fields():
    r = Reference.from_intervals([{'point': 2, 'count': 3}, {'lower': None, 'upper': 1, 'count': 4},
                                  {'lower': 4, 'upper': None, 'count': 1}, {'lower': None, 'upper': None, 'count': 2}],
                                 iid=True, label='L', unit='ug/mL', metadata={'k': 'v'})
    assert r.intervals == (Interval(2.0, 2.0, 3, True), Interval(0.0, 1.0, 4, False), Interval(4.0, math.inf, 1, False),
                           Interval(0.0, math.inf, 2, False))
    assert r.thresholds == (1.0, 2.0, 4.0) and r.thresholds_declared is False
    assert (r.n, r.iid, r.label, r.unit, r.metadata) == (10, True, 'L', 'ug/mL', {'k': 'v'})
    assert Reference.from_intervals([{'lower': 1, 'upper': None, 'count': 1}]).thresholds == (1.0,)
    assert Reference.from_intervals([{'lower': 3, 'upper': 3, 'lower_closed': True, 'count': 1},
                                     {'lower': 1, 'upper': 2, 'count': 2}]).thresholds == (1.0, 2.0, 3.0)
    d = Reference.from_intervals([{'lower': None, 'upper': 2, 'count': 1}])
    assert (d.iid, d.label, d.unit, d.metadata) == (False, '', 'mg/L', {})


def test_from_intervals_refusals():
    shape = 'each observation requires point/count or lower/upper/count with optional lower_closed'
    refused(shape, Reference.from_intervals, [{}])
    refused(shape, Reference.from_intervals, [{'lower': 1, 'count': 2}])
    refused(shape, Reference.from_intervals, [{'lower': 1, 'upper': 2, 'count': 2, 'extra': 0}])
    refused(shape, Reference.from_intervals, [{'point': 1, 'count': 2, 'lower': 0}])
    refused(shape, Reference.from_intervals, [[1, 2, 3]])
    refused('intervals must be a sequence', Reference.from_intervals, None)
    refused('intervals must be a sequence', Reference.from_intervals, 3)
    refused('point is below its permitted range', Reference.from_intervals, [{'point': 0, 'count': 1}])
    refused('point must be a finite real number', Reference.from_intervals, [{'point': math.inf, 'count': 1}])
    refused('count must be an exact integer in [0, 9007199254740991]', Reference.from_intervals, [{'point': 1, 'count': -1}])
    refused('count must be an exact integer in [0, 9007199254740991]', Reference.from_intervals,
            [{'lower': 1, 'upper': 2, 'count': 1.5}])
    refused('lower is below its permitted range', Reference.from_intervals, [{'lower': -1, 'upper': 2, 'count': 1}])
    refused('upper is below its permitted range', Reference.from_intervals, [{'lower': None, 'upper': 0, 'count': 1}])
    support = 'observation must be nonempty with positive outcome support'
    refused(support, Reference.from_intervals, [{'lower': 2, 'upper': 1, 'count': 1}])
    refused(support, Reference.from_intervals, [{'lower': 2, 'upper': 2, 'count': 1}])
    refused(support, Reference.from_intervals, [{'lower': 2, 'upper': 2, 'count': 1, 'lower_closed': False}])
    refused(support, Reference.from_intervals, [{'lower': 0, 'upper': 2, 'count': 1, 'lower_closed': True}])
    refused(support, Reference.from_intervals, [{'lower': None, 'upper': 2, 'count': 1, 'lower_closed': True}])
    refused(f'reference denominator must be an exact integer in [1, {MAX}]', Reference.from_intervals,
            [{'point': 1, 'count': 0}])
    refused('iid must be a Boolean declaration', Reference.from_intervals, [{'point': 1, 'count': 1}], iid='yes')
    refused('original_n conflicts with the measured-cohort denominator', Reference.from_intervals,
            [{'point': 1, 'count': 1}], metadata={'original_n': 2})
    assert Reference.from_intervals([{'lower': 2, 'upper': 2, 'count': 1, 'lower_closed': True}]).n == 1
    assert Reference.from_intervals([{'lower': 0, 'upper': 2, 'count': 1}]).intervals == (Interval(0.0, 2.0, 1, False),)


def test_tail_counts_by_endpoint_rule():
    """A reading counts as definitely above t when its lower end exceeds t, or equals t and is open; it may lie
    above t when its upper end exceeds t. Checked by brute force on a grid of thresholds."""
    rows = [{'point': 2., 'count': 3}, {'lower': 2., 'upper': 4., 'count': 5}, {'lower': 2., 'upper': None, 'lower_closed': True, 'count': 7},
            {'lower': None, 'upper': 2., 'count': 11}, {'lower': 4., 'upper': None, 'count': 13}, {'lower': None, 'upper': None, 'count': 17}]
    r = Reference.from_intervals(rows)
    for t in (0., 1., 2., 3., 4., 5.):
        above = possible = 0
        for row in rows:
            lo = 2. if 'point' in row else (0. if row['lower'] is None else row['lower'])
            hi = 2. if 'point' in row else (math.inf if row['upper'] is None else row['upper'])
            closed = 'point' in row or row.get('lower_closed', False)
            above += row['count'] * (lo > t or (lo == t and not closed))
            possible += row['count'] * (hi > t)
        assert r.tail_counts(t) == (above, possible), t
    assert r.tail_counts(2.) == (5 + 13, 5 + 7 + 13 + 17)
    refused('threshold is below its permitted range', r.tail_counts, -1)
    refused('threshold must be a finite real number', r.tail_counts, math.nan)


def test_reference_is_frozen():
    r = Reference([1], [1, 1])
    with pytest.raises(AttributeError):
        r.n = 5
