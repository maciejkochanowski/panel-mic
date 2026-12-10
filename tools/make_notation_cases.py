"""Write src/panel_mic/reference/reading_notation.csv: how each written reading of a fixed list must be read.

This is the reference for the reading notation in ``panel-mic selftest``. It is made outside Panel-MIC: this script
imports nothing from panel_mic and has its own implementation of the notation rules (a cell of a table, and a MIC
field of a Sensititre SWIN export with its interpretation code), written from the rules as stated, not from the
package's code. The self-test reads every case with the package's own reader and compares the outcomes field by field.

Run from the repository root:
    python tools/make_notation_cases.py            writes the file and prints its SHA-256
    python tools/make_notation_cases.py --check    exits 1 when the file differs from what this script writes
The SHA-256 printed goes into SELFTEST['notation']['sha256'] of src/panel_mic/shared.py.
"""
import csv
import hashlib
import io
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / 'src' / 'panel_mic' / 'reference' / 'reading_notation.csv'
HEADER = ['case', 'context', 'text', 'interpretation', 'outcome', 'operator', 'value', 'second', 'why']

#: Written readings of a cell of a table, in this order.
TABLE_CASES = [
    "0.5", "8", "0.015", "0,5", "0,5 mg/L", "0.5mg/l", "0.5 µg/mL", "0.5 μg/ml", "0.5 ug/ml", "0.5 mcg/mL", "<=0.25",
    "<= 0.25", "≤0.25", "=<0.25", "<0.25", ">16", "> 16", ">=16", "≥16", "=>16", "=> 16", "=8", " =       8",
    "<=    0.25", ">      16", "4/2", "4 / 76", "<=0.5/9.5", "=>2/38", ".5", "5.", "1e-3", "1E+3", "0.000001", "1000000",
    "0.0000001", "2000000", "4/0", "1,024", "1.024", "2.048", ">=1,024", "=>1,024", "", " ", "NA", "na", "N/A", "n/a",
    "ND", "NT", "nt", "-", "--", "–", "—", ".", "null", "NULL", "None", "nan", "NaN", "NAN", " NaN ",
    "not tested", "Not tested", "NOT TESTED", "not  tested", "not\ttested", "n.t.", "N.T.", "N.T", "n. t.", "#N/A",
    "#n/a", " #N/A ", "#VALUE!", "#DIV/0!", "#REF!", "#NAME?", "#NUM!", "#NULL!", "#SPILL!", "#CALC!", "R", "r", "S",
    "s", "I", "i", "SDD", "sdd", "NS", "Resistant", "susceptible", "INTERMEDIATE", "SUSC", "RESIST", "2016-01-04",
    "2016-01-04 00:00:00", "?4", "? 0.5", "abc", "4/", "> =16", "= >16", "=  -", "=       -", "1/2", "0.5 (S)",
    "R (>16)", " 0.5 ", "0.5 ", "٠.٥", "１６",
]

#: MIC fields of a Sensititre SWIN export with their interpretation codes, in this order.
SWIN_CASES = [
    ("", "NOMIC"), ("   ", "NOMIC"), (" =       -", "NOMIC"), ("=       -", "SUSC"), (" =       8", "SUSC"),
    (" =       8", "NOMIC"), ("<=    0.25", "SUSC"), (">      16", "RESIST"), ("=>      16", "RESIST"),
    ("NT", "NOINTP"), ("nan", ""), ("R", "RESIST"), ("-", "NOINTP"), ("=", "NOINTP"), (" =       8", "nomic"),
]

# ---------------------------------------------------------------- the notation rules, written here independently

#: Cells that hold no reading, compared after: strip, inner white space as one space, lower case.
NO_READING = {'', 'na', 'n/a', 'nd', 'nt', '-', '--', '–', '—', '.', 'null', 'none', 'nan', 'not tested',
              'n.t.'}
#: Error values of a spreadsheet formula, compared the same way.
FORMULA_ERRORS = {'#n/a', '#value!', '#div/0!', '#ref!', '#name?', '#num!', '#null!', '#spill!', '#calc!'}
#: Interpretations instead of MIC readings, compared the same way.
INTERPRETATIONS = {'s', 'i', 'r', 'sdd', 'ns', 'susceptible', 'intermediate', 'resistant'}
#: Units that may follow a reading (any case), with or without white space before them.
UNITS = ('mg/l', 'µg/ml', 'μg/ml', 'ug/ml', 'mcg/ml')
#: Operators in the order they are tried, and the operator of the rule each one stands for.
OPERATORS = [('<=', '<='), ('=<', '<='), ('=>', '>='), ('>=', '>='), ('≤', '<='), ('≥', '>='), ('<', '<='),
             ('>', '>'), ('=', '=')]
LOWEST, HIGHEST = 0.000001, 1000000
ASCII_DIGITS = '0123456789'


def key(text):
    """strip; each run of white space inside as one space; lower case"""
    return ' '.join(text.split()).lower()


def without_unit(text):
    """The text stripped, with one unit at its end removed (and the white space before the unit)."""
    text = text.strip()
    for unit in UNITS:
        if text[-len(unit):].lower() == unit:
            return text[:len(text) - len(unit)].rstrip()
    return text


def digits(text, i):
    """The end of a run of ASCII digits that starts at i."""
    while i < len(text) and text[i] in ASCII_DIGITS:
        i += 1
    return i


def number(text, i, exponent):
    """The end of a number that starts at i (ASCII digits with at most one point and at least one digit after it, and
    with ``exponent`` an optional e or E, sign and digits), or None. Like a regular expression, a point that is not
    followed by a digit is not taken."""
    j = digits(text, i)
    if j < len(text) and text[j] == '.' and digits(text, j + 1) > j + 1:
        j = digits(text, j + 1)
    elif j == i:
        return None
    if exponent and j < len(text) and text[j] in 'eE':
        k = j + 1
        if k < len(text) and text[k] in '+-':
            k += 1
        if digits(text, k) > k:
            j = digits(text, k)
    return j


def spaces(text, i):
    while i < len(text) and text[i].isspace():
        i += 1
    return i


def reading(text):
    """(operator, value, second) of a written reading without its unit and with a decimal comma read as a point, or
    None when it is not of the form: operator, number, optionally a slash and a second number."""
    starts = [(written, op) for written, op in OPERATORS if text.startswith(written)] + [('', '=')]
    for written, op in starts:
        i = spaces(text, len(written))
        end = number(text, i, True)
        if end is None:
            continue
        value = float(text[i:end])
        second = None
        j = spaces(text, end)
        if j < len(text) and text[j] == '/':
            k = spaces(text, j + 1)
            end2 = number(text, k, False)
            if end2 is not None:
                second = float(text[k:end2])
                j = spaces(text, end2)
        if j == len(text):
            return op, value, second
    return None


def ambiguous(text):
    """A thousands separator or a decimal mark that cannot be told apart: operator, 1 to 3 digits (the first not 0), a
    point or a comma, exactly three digits."""
    for written, _ in OPERATORS + [('', '')]:
        if text.startswith(written):
            rest = text[len(written):].strip()
            if (len(rest) >= 5 and rest[-4] in '.,' and rest[0] in '123456789'
                    and all(c in ASCII_DIGITS for c in rest[:-4] + rest[-3:]) and 1 <= len(rest[:-4]) <= 3):
                return True
    return False


def is_date(text):
    """yyyy-mm-dd or yyyy-mm-dd hh:mm:ss, ASCII digits."""
    shape = 'dddd-dd-dd' if len(text) == 10 else 'dddd-dd-dd dd:dd:dd' if len(text) == 19 else None
    return shape is not None and all((c in ASCII_DIGITS) if s == 'd' else c == s for c, s in zip(text, shape))


def lost_sign(text):
    """A question mark, optional white space, an ASCII digit (and anything after it)."""
    if not text.startswith('?'):
        return False
    i = spaces(text, 1)
    return i < len(text) and text[i] in ASCII_DIGITS


def outcome_of_cell(text):
    """(outcome, operator, value, second, why) of a cell of a table."""
    if key(text) in NO_READING:
        return 'missing', '', '', '', ''
    plain = without_unit(text)
    if ambiguous(plain):
        return 'refused', '', '', '', 'ambiguous'
    if ',' in plain and '.' not in plain:
        plain = plain.replace(',', '.')
    found = reading(plain)
    if found is not None:
        op, value, second = found
        if not LOWEST <= value <= HIGHEST:
            return 'refused', '', '', '', 'range'
        if second is not None and not second > 0:
            return 'refused', '', '', '', 'second'
        return 'reading', op, repr(value), '' if second is None else repr(second), ''
    stripped = text.strip()
    if key(text) in FORMULA_ERRORS:
        return 'refused', '', '', '', 'excel_error'
    if key(text) in INTERPRETATIONS:
        return 'refused', '', '', '', 'interpretation'
    if is_date(stripped):
        return 'refused', '', '', '', 'date'
    if lost_sign(stripped):
        return 'refused', '', '', '', 'lost_sign'
    return 'refused', '', '', '', 'text'


def outcome_of_swin(text, interpretation):
    """(outcome, ...) of a MIC field of a SWIN export: no reading when the interpretation is NOMIC, or the field holds
    nothing, "=" or "-" (with or without "=" before it); else as a cell of a table."""
    if interpretation.strip().upper() == 'NOMIC':
        return 'missing', '', '', '', ''
    plain = text.strip()
    if plain.startswith('='):
        plain = plain[1:].strip()
    if plain in ('', '-'):
        return 'missing', '', '', '', ''
    return outcome_of_cell(text)


def table():
    """The reference file as text."""
    handle = io.StringIO()
    writer = csv.writer(handle, lineterminator='\n')
    writer.writerow(HEADER)
    case = 0
    for text in TABLE_CASES:
        case += 1
        writer.writerow([case, 'table', json.dumps(text), json.dumps(None), *outcome_of_cell(text)])
    for text, interpretation in SWIN_CASES:
        case += 1
        writer.writerow([case, 'swin', json.dumps(text), json.dumps(interpretation),
                         *outcome_of_swin(text, interpretation)])
    return handle.getvalue()


def main(argv):
    data = table().encode('utf-8')
    if argv[1:] == ['--check']:
        same = OUT.is_file() and OUT.read_bytes() == data
        print(('same as ' if same else 'DIFFERENT from ') + str(OUT.name))
        return 0 if same else 1
    OUT.write_bytes(data)
    print(f'{OUT.name}: {hashlib.sha256(data).hexdigest()}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
