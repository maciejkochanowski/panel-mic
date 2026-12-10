"""The exact numbers and text conventions of the page's script against Python: float text, correctly rounded
fractions, exact binomial tails and SHA-256."""
import hashlib
import math
import random
import struct
from fractions import Fraction

import pytest

from page_support import needs_node, node_json

pytestmark = needs_node


def bits(x):
    return struct.unpack('>Q', struct.pack('>d', x))[0]


def float_cases():
    rng = random.Random(20261209)
    values = [0.0009765625, 1e-05, 1e6, 100000.0, 16.0, 0.125, 0.0625, 0.015625, 0.03125, 5e-324, 2.2250738585072014e-308, 1.7976931348623157e308,
              0.1, 0.3, 1 / 3, 2 / 3, 123456.5, 1234565.0, 0.00012345650000000001, 999999.5, 9999995.0, 0.0001, 0.00009999995, 1e15, 1e16, 1e17, 123456789012345678.0,
              2.5, 0.5, 1.5, 1e-4, 1e-5, 1.25e-5, 0.2, 4.35, 8.5e-7]
    values += [2.0 ** k for k in range(-30, 30)] + [3 * 2.0 ** k for k in range(-30, 30)]
    values += [k / 2 ** m for m in range(1, 24) for k in (1, 3, 5, 7, 9, 11, 13, 17, 31, 33, 99, 101, 1001)]   # exact binary fractions: ties at 6 digits happen here
    values += [float(f'{rng.randint(1, 10 ** 7)}e{rng.randint(-12, 12)}') for _ in range(1500)]
    values += [rng.random() * 10 ** rng.randint(-20, 20) for _ in range(1500)]
    values += [struct.unpack('>d', struct.pack('>Q', rng.randrange(1, 0x7FF0000000000000)))[0] for _ in range(1500)]
    return values


def test_fmtg_and_repr_equal_python(tmp_path):
    values = float_cases()
    cases = [[str(bits(x)), prec] for x in values for prec in (6, 15)]
    out = node_json('fmtg.js', cases, tmp_path)
    assert len(out) == len(cases)
    for (x, prec), (g, rep) in zip(((x, prec) for x in values for prec in (6, 15)), out):
        assert g == format(x, 'g' if prec == 6 else '.15g'), (repr(x), prec)
        assert rep == repr(x), repr(x)
    assert len(values) > 4000


def test_known_ties():
    assert format(0.0009765625, 'g') == '0.000976562'  # the exact tie that JavaScript toPrecision rounds up


def test_rat_to_double_equals_fraction_float(tmp_path):
    rng = random.Random(7)
    cases = [(1, 2 ** 1075 + 1), (1, 2 ** 1075), (3, 2 ** 1075), (1, 2 ** 1074), (1, 2 ** 1076), (2 ** 1074 + 1, 2 ** 2148), (1, 3), (2, 3), (1, 1), (0, 5),
             (10 ** 400 + 1, 10 ** 400 * 3), (1, 10 ** 320), (7, 10 ** 323), (2 ** 53 + 1, 2 ** 54), (2 ** 53 + 3, 2 ** 54), (2 ** 54 - 1, 2 ** 54), (1, 2 ** 1022), (3, 2 ** 1023),
             (2 ** 52 + 1, 2 ** 1074 * 2 ** 52), (5, 2 ** 1074 * 10)]
    for _ in range(3000):
        d = rng.getrandbits(rng.randint(1, 3000)) | 1
        e = rng.randint(0, 1100)
        n = rng.getrandbits(rng.randint(1, 60))
        cases.append((min(n, d), d) if rng.random() < 0.5 else (n, d * 2 ** e))
    out = node_json('numbers.js', [['rat', str(n), str(d)] for n, d in cases], tmp_path)
    for (n, d), got in zip(cases, out):
        assert got == float(Fraction(n, d)), (n, d)


def exact_oracle(n, p):
    """P(X <= k) for X ~ Binomial(n, 1 - p), exact, with p as the decimal text."""
    eps = 1 - Fraction(str(p))
    term, cumulative, total = (1 - eps) ** n, [], Fraction(0)
    for k in range(n + 1):
        total += term
        cumulative.append(total)
        term = term * (n - k) / (k + 1) * eps / (1 - eps) if k < n else term
    assert cumulative[-1] == 1
    return cumulative


def test_exact_tails_equal_an_independent_fraction_sum(tmp_path):
    cases, expected = [], []
    for p in ('0.9', '0.95', '0.99', '0.5', '0.999'):
        for n in list(range(1, 61)) + [100, 161, 368, 500, 1000, 2500, 5000]:
            cdf = exact_oracle(n, p)
            ks = range(n + 1) if n <= 40 else sorted({0, 1, 2, 3, n // 20, n // 10, n // 5, n // 2, n - 1, n})
            for above in ks:
                for possible in ks:
                    cases.append(['exact', n, above, possible, p])
                    expected.append((float(1 - (cdf[above - 1] if above else 0)), float(cdf[possible])))
    out = node_json('numbers.js', cases, tmp_path)
    assert len(out) == len(cases) > 20000
    for case, got, want in zip(cases, out, expected):
        assert tuple(got) == want, case


def test_exact_tails_large_group(tmp_path):
    out = node_json('numbers.js', [['exact', 20000, 2100, 2100, '0.9']], tmp_path)
    cdf = exact_oracle(20000, '0.9')
    assert out[0] == [float(1 - cdf[2099]), float(cdf[2100])]


def test_sha256_equals_hashlib(tmp_path):
    rng = random.Random(3)
    blobs = [bytes(rng.randrange(256) for _ in range(k)) for k in list(range(0, 201)) + [1000, 4095, 4096, 65537, 300000]]
    blobs += [b'abc', 'Salmonella enterica, tetracycline; 0,25\r\n'.encode(), bytes(1000)]
    out = node_json('numbers.js', [['sha', b.hex()] for b in blobs], tmp_path)
    assert out == [hashlib.sha256(b).hexdigest() for b in blobs]
