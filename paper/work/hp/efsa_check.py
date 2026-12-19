"""Rebuilds data/efsa_2018_occres_clean.csv from the workbooks it comes from and compares the two row by row.

The workbooks are Campylobacter_2018.xlsx, E.coli_2018.xlsx and Salmonella_2018.xlsx of the 2017/2018 annexes of the
European Union Summary Report on Antimicrobial Resistance (EFSA and ECDC, doi:10.5281/zenodo.3628719, version 1,
CC BY 4.0), kept unchanged in data/efsa_2018/. Their sheets of the occurrence of resistance hold one table for each
programme, matrix and bacterium; each table has a row for every reporting country, first the EU Member States and then
the other countries, and three columns for every drug: the number of isolates tested (headed n), the number resistant
(headed N) and their proportion (headed %). The table keeps the rows of the EU Member States and leaves out the other
countries and the totals. Every proportion is checked against its two counts.

    python3 work/hp/efsa_check.py

The last line it prints is "rows that differ from the workbooks: N".
"""
import sys

import openpyxl
import pandas as pd

WORKBOOKS = 'data/efsa_2018/'
TABLE = 'data/efsa_2018_occres_clean.csv'
SHEETS = {'Salmonella': ['Occ Res'],
          'E.coli': ['Occ Res', 'Occ Res_ESBL_animals', 'Occ Res_ESBL_meat'],
          'Campylobacter': ['Occ Res_mand.', 'Occ Res_not mand.']}
COLUMNS = ['file', 'sheet', 'matrix', 'matrix_det', 'agent', 'programme', 'drug', 'country', 'Ntest', 'nres']


def tables(file, sheet):
    """One row of COLUMNS for each country and drug of every table of the sheet, and the number of percentages that
    do not agree with their two counts."""
    rows = list(openpyxl.load_workbook(WORKBOOKS + file + '_2018.xlsx', read_only=True)[sheet].iter_rows(values_only=True))
    head, drugs, bad, out, block = {}, None, 0, [], None
    for row in rows:
        first = row[0] if isinstance(row[0], str) else None
        if first and ':' in first and drugs is None:
            key, _, value = first.partition(':')
            head[key.strip()] = value.strip()
        elif first == 'EU/NonEU':
            drugs = [(j, row[j]) for j in range(3, len(row)) if row[j] is not None]
        elif drugs is not None and row[2] == 'Metrics':
            assert all(row[j:j + 3] == ('n', 'N', '%') for j, _ in drugs), (file, sheet, row)
        elif drugs is not None and row[1] is not None:
            if row[0] is not None:
                block = row[0]
                assert block in ('EU', 'non EU'), (file, sheet, row[:2])
            if row[1] == 'Total' or block != 'EU':
                continue
            agent = next(v for k, v in head.items() if k.startswith('AMR Zoonotic agent'))
            for j, drug in drugs:
                tested, resistant, percent = row[j:j + 3]
                if tested is None:
                    continue
                if tested > 0 and abs(resistant / tested - percent) > 1e-9:
                    bad += 1
                out.append([file, sheet, head['Matrix'], head['Matrix detailed'], agent, head['Programme code'], drug,
                            row[1], float(tested), float(resistant)])
        elif drugs is not None and all(v is None for v in row):
            continue
        elif first == 'Page by:':
            head, drugs = {}, None
    return out, bad


def rebuild():
    out, bad = [], 0
    for file, sheets in SHEETS.items():
        for sheet in sheets:
            rows, bad_here = tables(file, sheet)
            out += rows
            bad += bad_here
    return pd.DataFrame(out, columns=COLUMNS), bad


if __name__ == '__main__':
    new, bad = rebuild()
    print(f'proportions that do not agree with their counts: {bad}')
    old = pd.read_csv(TABLE, dtype={c: str for c in COLUMNS[:8]})
    print(f'rows rebuilt from the workbooks: {len(new)}; rows in {TABLE}: {len(old)}')
    key = COLUMNS[:8]
    m = new.merge(old, on=key, how='outer', suffixes=('_new', '_old'), indicator=True)
    differ = m[(m['_merge'] != 'both') | (m['Ntest_new'] != m['Ntest_old']) | (m['nres_new'] != m['nres_old'])]
    print(f'duplicate keys: rebuilt {new.duplicated(key).sum()}, stored {old.duplicated(key).sum()}')
    print(f'rows that differ from the workbooks: {len(differ)}')
    sys.exit(1 if len(differ) or bad else 0)
