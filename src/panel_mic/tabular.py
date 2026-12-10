"""Delimited text as records and fields, and the checks of a table's structure before any row becomes a dictionary.

One rule for every delimited text, the same in Python and in the page: the text is decoded as UTF-8 (a
byte-order mark is dropped; UTF-16 is refused with its own message); a double quote toggles "inside quotes" and a
record ends at LF, CRLF or CR outside quotes, so a quoted cell may hold line breaks; the separator of a record is a
tab if it holds one outside quotes, else a semicolon if it holds one, else a comma. A field is quoted when its first
character after spaces is a double quote: it ends at the closing quote, which only spaces and the separator (or the
end of the record) may follow, and ``""`` inside it is one quote. Rows are numbered as the records of the file, the
first record being row 1 (as a spreadsheet program numbers them).
"""
import re
from collections import Counter

from . import shared
from .errors import TableValidationError as ValidationError
from .shared import message

_QUOTE_OR_BREAK = re.compile(r'"|\r\n|\r|\n')
UTF16_BOMS = (b'\xff\xfe', b'\xfe\xff')


def decode(data, file):
    """The text of a file of bytes: UTF-8 with or without a byte-order mark; UTF-16 and other bytes are refused."""
    if data.startswith(UTF16_BOMS):
        raise ValidationError(message('utf16', file=file))
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        raise ValidationError(message('not_utf8', file=file)) from exc


def records(text, file):
    """The records of the text, in order (record i is row i + 1). A line break inside double quotes belongs to the
    record; a quote left open at the end of the text is an error naming the row where it opened."""
    out, start, inside, opened = [], 0, False, 0
    for match in _QUOTE_OR_BREAK.finditer(text):
        if match.group() == '"':
            inside = not inside
            if inside:
                opened = len(out) + 1
        elif not inside:
            out.append(text[start:match.start()])
            start = match.end()
    if inside:
        raise ValidationError(message('quote_unpaired', file=file, row=opened))
    if start < len(text):
        out.append(text[start:])
    return out


def holds(record, separator):
    """Whether the separator occurs in the record outside double quotes."""
    inside = False
    for char in record:
        if char == '"':
            inside = not inside
        elif char == separator and not inside:
            return True
    return False


def separator(record):
    """The separator of a record: tab, else semicolon, else comma (the order of shared.SEPARATORS)."""
    return next((s for s in shared.SEPARATORS[:-1] if holds(record, s)), shared.SEPARATORS[-1])


def split(record, sep, number, file):
    """The fields of a record, as written (a quoted field without its quotes). Text after a closing quote other than
    spaces and the separator is an error naming the row."""
    fields, i, n = [], 0, len(record)
    while True:
        j = i
        while j < n and record[j] == ' ':
            j += 1
        if j < n and record[j] == '"':
            parts, k = [], j + 1
            while True:
                q = record.find('"', k)
                if q + 1 < n and record[q + 1] == '"':
                    parts.append(record[k:q + 1])
                    k = q + 2
                    continue
                parts.append(record[k:q])
                k = q + 1
                break
            while k < n and record[k] == ' ':
                k += 1
            if k < n and record[k] != sep:
                raise ValidationError(message('quote_unpaired', file=file, row=number))
            fields.append(''.join(parts))
        else:
            k, inside = i, False
            while k < n and (inside or record[k] != sep):
                if record[k] == '"':
                    inside = not inside
                k += 1
            fields.append(record[i:k])
        if k >= n:
            return fields
        i = k + 1


def check_header(names, file, header):
    """Blank headings may contain only blank data; nonblank headings must be unique."""
    seen = Counter(name.strip().casefold() for name in names if name.strip())
    repeated = sorted(name for name, count in seen.items() if count > 1)
    if repeated:
        raise ValidationError(message('header_repeats', file=file, header=header,
                                      names=shared.MESSAGES['list_separator'].join(repeated)))


def checked_row(names, values, number, file, header):
    """Reject structural ambiguity and return all named fields of a nonempty row (None for a blank row)."""
    if not any(value.strip() for value in values):
        return None
    if len(values) != len(names):
        raise ValidationError(message('row_fields', file=file, row=number, got=len(values), want=len(names),
                                      header=header))
    if any(value.strip() for name, value in zip(names, values) if not name.strip()):
        raise ValidationError(message('row_unnamed', file=file, row=number, header=header))
    return {name: value for name, value in zip(names, values) if name.strip()}
