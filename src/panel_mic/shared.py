"""Everything the Python package and the calculator page share, defined once.

The data here are rules and words, not procedure: column aliases, missing-value tokens, reading patterns, the operator
map, unit names, the printed concentration aliases, the panel table's header names, the template of the panel table,
the names of the result columns, every message about the input (a table that cannot be read, a refused group, a row
with a problem), every string and template of the report, of its figures, of the workbook and of the command line,
and the report's CSS and document skeleton. The Python modules import their rules and words from here, and
``tools/build_page.py`` embeds ``as_json()`` in the page, so a word or a rule changed here changes both.

Patterns are written in the syntax common to Python ``re`` and JavaScript ``RegExp`` (``PATTERN_FLAGS`` lists the flag
``i`` where it applies). ``\\s`` in a pattern means the characters of ``TRIM_CHARS``, the characters Python's
``str.strip`` and ``\\s`` treat as white space; the page replaces ``\\s`` by that explicit class. Python uses the
patterns unchanged; ``PATTERNS['reading']`` and ``['ambiguous']`` are the 3.0.0 patterns with the operator => added
(read as >=), and ``['unit']`` is the 3.0.0 pattern character for character. Python's ``$`` also matches before a final
line break, JavaScript's only at the end of the text: a pattern anchored at both ends without ``\\s*`` before its ``$``
(``iso_datetime``) is matched with ``fullmatch`` in Python, which is what the page's RegExp matches.

Templates are plain strings with ``{name}`` or ``{name:formatter}`` placeholders; ``{{`` and ``}}`` are literal braces.
The formatters are ``int`` (thousands separators), ``pct1`` (one decimal, half up, with %), ``g`` (Python's ``'g'``
format), ``g4`` (Python's ``'.4g'`` format), ``i`` (a plain integer, as in the coordinates of a figure) and ``text``
(the default); ``html`` escapes ``& < > " '``. ``fill`` fills a template and fails on a value that is missing or
None; the page has the same function. Which template is used (a singular or a plural word, one variant of a message or
another) is decided by the code that fills it: ``messages.py`` and ``report.py``, and the same choice on the page. In
the source of this module the character U+2423 stands for the no-break space U+00A0, which joins a number and its unit
("32 mg/L") and "n = 30" so that a line is never broken there; it is replaced when the module is imported.
"""
import json
import re

from ._version import __version__

VERSION = __version__

#: The no-break space of the templates (U+00A0), written U+2423 in this source.
NB = ' '

#: The characters that Python's str.strip() and the pattern class \s treat as white space (str.isspace()).
TRIM_CHARS = ('\t\n\x0b\x0c\r\x1c\x1d\x1e\x1f \x85\xa0          '
              '      　')

# ---------------------------------------------------------------- reading the table

#: Accepted column names, matched without regard to case. For the readings, a column called ``mic`` is used when there
#: is one; only when there is none are the other names tried (MIC_ALIAS_NORMALISATION), and two of them are an error.
COLUMN_ALIASES = {
    'species': ['species', 'organism'],
    'drug': ['drug', 'antimicrobial', 'agent', 'antibiotic'],
    'mic': ['mic', 'mic_value', 'mic value', 'mic (mg/l)', 'mic_mg_l', 'mic mg/l', 'mic result', 'result'],
    'panel': ['panel', 'plate'],
}
MIC_ALIAS_NORMALISATION = 'strip, case-fold, replace each underscore by a space, collapse runs of spaces to one space'

#: The rule of a header of MIC readings: case-fold; '_', '(', ')', '[', ']', ',', ';' and ':' become
#: spaces, so a unit may follow the name in brackets or after a comma ("MIC (mg/L)", "MIC, mg/L"); spaces are
#: collapsed and stripped; one unit token at the end (after a space) is removed; what is left is one of MIC_HEADERS.
MIC_HEADER_RULE = ('case-fold; replace _ ( ) [ ] , ; : by spaces; collapse and strip spaces; remove one unit token of '
                   'UNIT_TOKENS at the end; the rest is one of MIC_HEADERS')
MIC_HEADER_CHARS = '_()[],;:'
UNIT_TOKENS = ['mg/l', 'mg l', 'µg/ml', 'μg/ml', 'ug/ml', 'ug ml', 'µg ml', 'μg ml', 'mcg/ml', 'mcg ml']
MIC_HEADERS = ['mic', 'mic value', 'mic result', 'result']

#: Rows examined for the column names: the first record (row) whose fields name the required roles is the header; the
#: records above it are title rows.
HEADER_SEARCH_ROWS = 20
#: Rows and share used to recognise columns that look like the readings of one drug (the hint for --wide).
READING_COLUMN_ROWS = 200
READING_COLUMN_SHARE = 0.8
#: Most column names listed in the --wide hint before "and k more".
HINT_COLUMNS = 8

#: Separators of delimited text, in the order they are tried on a record.
SEPARATORS = ['\t', ';', ',']

#: How a cell is compared with the tokens below (token_key): stripped of white space (TRIM_CHARS), each run of white
#: space inside it as one space, lower case.
TOKEN_RULE = 'strip; each run of white space inside as one space; lower case'
#: Printed tokens that mean "no reading" (compared by TOKEN_RULE).
MISSING_TOKENS = sorted({'', 'na', 'n/a', 'nd', 'nt', '-', '--', '–', '—', '.', 'null', 'none', 'nan', 'not tested',
                         'n.t.'})
#: Error values of a spreadsheet formula (compared by TOKEN_RULE): a reading that cannot be read, with its own message.
EXCEL_ERRORS = sorted({'#n/a', '#value!', '#div/0!', '#ref!', '#name?', '#num!', '#null!', '#spill!', '#calc!'})
#: Interpretations instead of MIC readings (compared by TOKEN_RULE): a reading that cannot be read, with its own message.
INTERPRETATION_TOKENS = sorted({'s', 'i', 'r', 'sdd', 'ns', 'susceptible', 'intermediate', 'resistant'})

PATTERNS = {
    # operator, number, optional second component after a slash
    'reading': r'^\s*(<=|=<|=>|>=|≤|≥|<|>|=)?\s*([0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)(?:\s*/\s*([0-9]*\.?[0-9]+))?\s*$',
    # 1,024 or 2.048: a thousands separator or a decimal mark cannot be told apart
    'ambiguous': r'^\s*(<=|=<|=>|>=|≤|≥|<|>|=)?\s*[1-9][0-9]{0,2}[.,][0-9]{3}\s*$',
    'unit': r'\s*(mg/l|µg/ml|μg/ml|ug/ml|mcg/ml)\s*$',
    # a reading whose sign was replaced by a question mark when the file was saved in a legacy code page
    'lost_sign': r'^\?\s*[0-9]',
    # unit words removed from a cell of tested concentrations
    'unit_words': r'mg/l|ug/ml|µg/ml|μg/ml|mcg/ml',
    # the separators of a cell of tested concentrations
    'concentration_separators': r'(?:;|\s)+',
    # one token of a cell of tested concentrations (whole token), its ambiguous and its decimal-comma forms
    'concentration_token': r'[0-9]*\.?[0-9]+([eE][-+]?[0-9]+)?',
    'concentration_ambiguous': r'[1-9][0-9]{0,2}[.,][0-9]{3}',
    'decimal_comma': r'[0-9]+,[0-9]+',
    # how a spreadsheet program shows a date or date and time that it made of a reading such as 1/2
    'iso_datetime': r'^[0-9]{4}-[0-9]{2}-[0-9]{2}( [0-9]{2}:[0-9]{2}:[0-9]{2})?$',
    # the leading binomial of a species or label, for italics (ROMAN_WORDS end it)
    'binomial': r'^([A-Z][a-z]+|[A-Z]\.)((?: [a-z]+)*)',
    # a column name that may name the isolates: isolate, strain or the word id (also "SampleID", "isolateId")
    'isolate_header': r'isolate|strain|(^|[^a-z0-9])id([^a-z0-9]|$)',
    'isolate_header_camel': r'[a-z](ID|Id)([^a-z]|$)',
    # Sensititre SWIN exports: a test time written year first, or day and month first (either order), with an
    # optional am or pm; a drug code; a MIC field that holds no reading ("=       -", "=", "-" or nothing)
    'swin_time_iso': (r'^([0-9]{4})-([0-9]{1,2})-([0-9]{1,2})[ T]+([0-9]{1,2}):([0-9]{2})(?::([0-9]{2}))?'
                      r'(?: *([AaPp][Mm]))?$'),
    'swin_time_slash': (r'^([0-9]{1,2})[./-]([0-9]{1,2})[./-]([0-9]{2}|[0-9]{4})[ T]+([0-9]{1,2}):([0-9]{2})'
                        r'(?::([0-9]{2}))?(?: *([AaPp][Mm]))?$'),
    'swin_drug_code': r'^[A-Za-z][A-Za-z0-9._/-]{1,14}$',
    'swin_no_mic': r'^=?\s*-?$',
}
PATTERN_FLAGS = {'unit': 'i', 'unit_words': 'i', 'isolate_header': 'i'}

#: A column that is not used is pointed out as a possible isolate column when its name matches
#: PATTERNS['isolate_header'] or ['isolate_header_camel'], or when some value of it repeats within a group while at
#: most one row in ISOLATE_HINT_RATIO of the rows with a value repeats an earlier value of its group (a column of
#: isolate names with a retest; a column that repeats on most rows, such as a programme or a farm, is not one).
ISOLATE_HINT_RATIO = 10

#: Words that end the italic part of a species name ("Salmonella enterica serovar Typhimurium").
ROMAN_WORDS = ['sp.', 'spp.', 'subsp.', 'ssp.', 'var.', 'serovar', 'group', 'complex']

#: The operator of a printed reading, as the rule uses it; '' is no operator.
OPERATORS = {'': '=', '=': '=', '<=': '<=', '=<': '<=', '≤': '<=', '<': '<=', '>': '>', '>=': '>=', '=>': '>=',
             '≥': '>='}

#: Accepted spellings of the unit of a MIC unit column, after: strip, lower case, µ and μ as u, remove spaces.
UNITS = ['mg/l', 'ug/ml', 'mcg/ml']
UNIT_COLUMN_NAMES = ['mic_unit', 'mic_units', 'concentration_unit', 'unit', 'units']

#: Declared and printed concentrations must lie in this range (mg/L).
CONCENTRATION_LIMITS = [1e-6, 1e6]
#: Rounded partner ratios and separation of declared concentrations (log2).
LOG2_TOLERANCE = 0.1

#: The printed spellings of the standard twofold series below 0.25 mg/L (CLSI and EUCAST) and the power of two each
#: prints: [printed, standard]. Any other value is taken as written.
PRINTED_ALIASES = [[0.12, 0.125], [0.06, 0.0625], [0.03, 0.03125], [0.015, 0.015625], [0.016, 0.015625],
                   [0.008, 0.0078125], [0.004, 0.00390625], [0.002, 0.001953125], [0.001, 0.0009765625],
                   [0.0005, 0.00048828125]]

#: Names of panels, drugs and species are compared after this rule.
NAME_KEY_RULE = 'strip, then case-fold (so that the German sharp s is ss)'

# ---------------------------------------------------------------- Sensititre SWIN exports

#: The native export of Sensititre SWIN has no row of column names. Positions are 1-based fields of a record, as in the
#: author's MICprecheck reader: compact layout (isolate, species, test time, first drug code; at least min_fields
#: fields) and extended layout (isolate, plate, species; the test time is the first field from time_from that is a
#: time). After the time come groups of three fields: drug code, MIC, interpretation (never used). A drug code that is
#: one of result_codes is not a drug code. A file is tried as a SWIN export only when the table reader cannot use it.
#: utf16_probe and utf16_min: bytes looked at, and the fewest needed, to recognise UTF-16 without a byte-order mark;
#: year_base: added to a year written with two digits; encodings: the words of the report for each decoding.
SWIN = {'compact': {'isolate': 3, 'species': 5, 'time': 10, 'first_drug': 11, 'min_fields': 10},
        'extended': {'isolate': 7, 'panel': 8, 'species': 10, 'time_from': 13, 'min_fields': 13},
        # the options that do not apply to an export, whose columns are fixed, in the order they are named
        'options': ['--wide', '--drug-column', '--isolate-column', '--by', '--sheet', '--mic-column', '--column',
                    '--ignore-column'],
        'result_codes': ['INEV', 'INTER', 'NOIMAT', 'NOINTP', 'NOMIC', 'RESIST', 'SUSC', 'SUSIE'],
        'no_mic_interpretation': 'NOMIC', 'separators': ['\t', ','],
        'utf16_probe': 512, 'utf16_min': 20, 'year_base': 2000, 'suffixes': ['.csv', '.tsv', '.txt'],
        'encodings': {'utf-8': 'UTF-8', 'utf-8-bom': 'UTF-8 with byte-order mark',
                      'utf-16-le-bom': 'UTF-16 with byte-order mark',
                      'utf-16-be-bom': 'UTF-16 big-endian with byte-order mark',
                      'utf-16-le': 'UTF-16 without byte-order mark', 'cp1250': 'Windows-1250'}}
#: The column of a reading, an isolate, a species and a plate in a SWIN export, for messages and the report; {letters}
#: is the spreadsheet column of the field (1 A, 26 Z, 27 AA).
SWIN_LABELS = {'reading': '{letters} ({drug} MIC)', 'isolate': '{letters} (accession)',
               'species': '{letters} (organism code)', 'panel': '{letters} (plate code)'}
#: The bytes Windows-1250 leaves undefined; they stand for themselves (U+0081 and so on) in CP1250.
_CP1250_UNDEFINED = (0x81, 0x83, 0x88, 0x90, 0x98)
#: Windows-1250: character i of this text is byte i (the page decodes by this table).
CP1250 = ''.join(chr(b) if b in _CP1250_UNDEFINED else bytes([b]).decode('cp1250') for b in range(256))

#: Roles a column can take, in the order of the report's Columns line and of --column.
ROLES = ['species', 'drug', 'panel', 'mic']

#: Header names of the panel table, compared after MIC_ALIAS_NORMALISATION.
PANEL_TABLE_ALIASES = {
    'panel': ['panel', 'plate'],
    'drug': ['drug', 'antimicrobial', 'agent', 'antibiotic'],
    'concentrations': ['concentrations', 'concentrations (mg/l)', 'concentrations mg/l', 'tested concentrations',
                       'tested concentrations (mg/l)'],
}
PANEL_TEMPLATE = {
    'columns': ['panel', 'drug', 'concentrations (mg/L)', 'readings', 'note'],
    'note': ('Type the concentrations this panel tested for this drug, in mg/L, lowest first, separated by spaces (for '
             'example 4 8 16 32). Panel-MIC never takes them from the readings.'),
    'sheet': 'Panels',
    'widths': [18, 18, 36, 10, 90],
    # tested concentrations written into a panel table are separated by this
    'separator': ' ',
}

# ---------------------------------------------------------------- the rule and its names

PERCENTILE_NAMES = {'0.5': 'MIC50', '0.9': 'MIC90', '0.95': 'P95', '0.99': 'P99'}
QUANTILE_LABELS = {'0.5': 'MIC50', '0.9': 'MIC90', '0.95': 'P95', '0.99': 'P99', '0.999': 'P99.9'}
#: Numbers of isolates in a next step are searched up to this n (up to 2n for larger groups).
NMAX = 5000
#: Slope of the 'above' design effect D_above = 1 + ABOVE_SLOPE (D - 1).
ABOVE_SLOPE = 1.2
DEFAULT_PERCENTILES = [0.9, 0.95, 0.99]
#: The name of a percentile that has no name of its own (3.0.0: P followed by the percent, 'g' format).
PERCENTILE_NAME_OTHER = 'P{percent:g}'
#: Separator of species, drug, panel and grouping values in the label of a group's reference (3.0.0).
LABEL_SEPARATOR = ' | '
#: The percentile whose results lead the summary when it is requested; else the lowest requested percentile.
LEAD_PERCENTILE = 'MIC90'
#: Confidence levels offered by --confidence (percent -> alpha of each tail).
CONFIDENCE_LEVELS = {'95': 0.025, '90': 0.05}

#: Names a --by column may not use (the columns of the version 1 batch table).
RESERVED_BASE_COLUMNS = ['species', 'drug', 'panel', 'status', 'reason', 'n', 'n_readings', 'missing_readings',
                         'duplicates_removed', 'independence', 'problem_rows', 'concentrations',
                         'concentrations_source', 'filled_concentrations', 'counts', 'share_above_top', 'reach',
                         'share_above_min', 'concentration_aliases', 'range (mg/l)', 'range source', '% above top']
RESERVED_SUFFIXES = ['above_pvalue', 'inside_pvalue', 'above_lowest_pvalue', 'bounded', 'set', 'range', 'report_as',
                     'isolates_needed', 'point_release']

#: The columns of the results table, in order, with their type: int, float, str, bool or json.
RESULT_COLUMNS = [['species', 'str'], ['drug', 'str'], ['panel', 'str'], ['n', 'int'], ['n_input_rows', 'int'],
                  ['missing_readings', 'int'], ['duplicates_removed', 'int'], ['status', 'str'], ['reason', 'str'],
                  ['iid_declared', 'bool'], ['strata', 'json'], ['quantile', 'str'], ['p', 'float'],
                  ['threshold', 'float'], ['unit', 'str'], ['A', 'int'], ['M', 'int'], ['possible', 'int'],
                  ['design_effect', 'float'], ['decision', 'str'], ['unresolved_type', 'str'], ['verdict', 'str'],
                  ['report_as', 'str'], ['next_step', 'str'], ['sample', 'str'], ['interval_lower', 'str'],
                  ['interval_upper', 'str'], ['p_above', 'float'], ['p_inside', 'float'],
                  ['software_version', 'str']]

# ---------------------------------------------------------------- input that cannot be used

#: Messages about input that stops the analysis (a table or panel file that cannot be read, options that do not fit
#: the table) and about values that cannot be used. {file} is the file as given (the page: its name, or the label of
#: a pasted table). The texts of value_real, value_below, value_above, grid_sequence, grid_order, percentiles_empty,
#: percentiles_distinct, deff_range, iid_boolean, panels_required, panels_shape, panels_twice, wide_needs_columns,
#: columns_need_wide, duplicate_grouping and duplicate_drug are those of 3.0.0 (some appear in the refusal reasons of a
#: group). The keys at the end are used by the page only (its own reader of workbooks, its limits and labels).
MESSAGES = {
    'in_file': '{file}: {message}',
    # files
    'file_not_found': '{file}: file not found. Check the name and the folder.',
    'file_folder': '{file} is a folder. Give the file of readings (.csv, .tsv, .txt or .xlsx) or a JSON request.',
    'file_permission': '{file} cannot be opened: permission denied.',
    'file_unreadable': '{file} cannot be read ({error}).',
    'file_json': '{file} is not valid JSON ({message} at line {line}, column {column}).',
    'not_utf8': '{file} is not UTF-8 text. In Excel use Save As, "CSV UTF-8 (Comma delimited)", and run again.',
    'utf16': ('{file} is saved as UTF-16 text (Excel "Unicode Text"). Save it again as "CSV UTF-8" or "Text (Tab '
              'delimited)", or paste the cells.'),
    'xls_input': '{file} is an old Excel file (.xls). Save it as .xlsx, or as "CSV UTF-8", and run again.',
    'excel_needs_openpyxl': 'reading or writing .xlsx needs openpyxl. Install it with: pip install "panel-mic[excel]"',
    'excel_unreadable': ('{file} cannot be read as an Excel workbook ({error}). Save it again as .xlsx or as '
                         '"CSV UTF-8".'),
    'not_workbook': '{file} is not an Excel workbook (.xlsx). Save the sheet as .xlsx or as "CSV UTF-8".',
    'password': '{file} is password protected. Save an unprotected copy as .xlsx or as "CSV UTF-8".',
    'compression': ('{file} uses a compression method that cannot be read here. Save the sheet as .xlsx or as '
                    '"CSV UTF-8".'),
    'no_worksheet': '{file} has no worksheet.',
    'sheet_damaged': '{file} is damaged: the sheet {sheet} is missing. Save it again, or as "CSV UTF-8".',
    'sheet_unknown': '{file} has no sheet "{sheet}" (sheets: {sheets}).',
    'sheet_not_excel': '--sheet applies to an Excel workbook (.xlsx); {file} is not one.',
    # the shape of the table
    'quote_unpaired': ('{file}, row {row}: a double quote is not closed, or text follows a closing quote. Put a cell '
                       'that holds quotes, separators or line breaks in double quotes, with each quote inside written '
                       'twice.'),
    'header_repeats': '{file}: row {header} names the column {names} more than once. Keep one column for each name.',
    'row_fields': ('{file}, row {row}: {got} fields, but row {header} names {want} columns. Check the quotes and '
                   'separators of row {row}.'),
    'row_unnamed': ('{file}, row {row}: a value stands in a column that has no name in row {header}. Name the column '
                    'or delete the value.'),
    'header_formula': '{file}, row {row}: the column names hold a formula. Write the names as text.',
    'row_formula_unnamed': '{file}, row {row}: a formula stands in a column without a name. Delete it or name the column.',
    'row_formula_uncached': ('{file}, row {row}, column {column}: a formula without a saved value. Open the file in '
                             'Excel, save it, and run again.'),
    'no_rows': '{file}: the table has no rows of readings.',
    # columns and options of the readings
    'alias_clash': '{file}: the columns {names} all name the {field}. Keep one of them, or name the right one with {option}.',
    'panel_alias_clash': '{file}: the columns {names} all name the {field}. Keep one of them.',
    'column_none': ('{file}: none of the first {rows:int} rows names the columns Panel-MIC needs (row 1 holds: {found}). '
                    'The row of column names needs a species, a drug and an MIC column; name a column that is not '
                    'recognised with --column ROLE=NAME.'),
    'column_required': ('{file} has no column for the {fields} (columns found: {found}). Accepted names: {names}. Name '
                        'the column with --column ROLE=NAME.'),
    'column_required.wide': ('{file} has no column for the species (columns found: {found}). With --wide the table '
                             'needs a species column and one column per drug.'),
    'column_mic_one': ('{file} has no column of MIC readings (columns found: {found}). The column {column} looks like '
                       'the readings: name it with {option}.'),
    'column_mic_wide': ('{file}: no column of MIC readings was found, but the columns {columns} each look like the '
                        'readings of one drug. If every column is one drug, run with --wide{drug_options}. Otherwise '
                        'name the readings column with --mic-column.'),
    'column_mic_none': ('{file} has no column of MIC readings (columns found: {found}). Accepted names: {names}. Name '
                        'the column with --mic-column NAME.'),
    'column_unknown': '{option} {name}: {file} has no such column (columns found: {found}).',
    'column_role_unknown': ('--column {text}: write ROLE=NAME, where ROLE is species, drug, panel or mic, for example '
                            '--column drug=Antibiotic.'),
    'column_role_twice': '--column gives the role {role} twice. Give each role once.',
    'mic_column_wide': ('--mic-column is for a table with one reading per row; with --wide name the drug columns with '
                        '--drug-column.'),
    'panel_name_with_column': ('--panel-name {name}: {file} has a panel column ({column}); --panel-name is only for a '
                               'table without one. Remove --panel-name, or set the column aside with --ignore-column.'),
    'group_reserved': '--by {column}: the name clashes with a column of the results table. Rename the column.',
    'no_drug_columns': '{file}: --wide found no column of readings of a drug. Name them with --drug-column.',
    'unit_unsupported': ('{file}, row {row}: the MIC unit in column {column} is missing or is not mg/L or µg/mL. '
                         'Convert the readings to mg/L.'),
    # Sensititre SWIN exports (no row of column names); {layout} is REPORT_TEMPLATES swin.layout.*, {time}
    # and {column} are spreadsheet column letters
    'swin_row': ('{file}, row {row}: this row does not have the layout of the first row of this Sensititre SWIN export '
                 '({layout} layout: a test time in column {time} followed by groups of three columns, drug code, MIC and '
                 'interpretation). Export the file again from SWIN, or delete the row.'),
    'swin_time': '{file}, row {row}: the test time "{time}" is not a valid date and time. Export the file again from SWIN.',
    'swin_date_order': ('{file}: the test dates are written day first in row {day_row} and month first in row '
                        '{month_row}. Export the file again with one date format.'),
    'swin_option': '{option}: {file} is a Sensititre SWIN export, whose columns are fixed. Run without {option}.',
    'swin_panel_name_needed': ('{file} is a Sensititre SWIN export in the compact layout, which does not name the '
                               'plate. Name the panel of all rows with --panel-name, as it is named in the panel '
                               'declaration.'),
    'swin_panel_name_extended': ('--panel-name {name}: {file} is a Sensititre SWIN export in the extended layout, which '
                                 'names the plate of every row (column {column}). Run without --panel-name.'),
    'list_separator': ', ',
    'parts_separator': '; ',
    'and': ' and ',
    'or': ' or ',
    'more': '{list} and {k:int} more',
    'none': 'none',
    # the analysis of a table (3.0.0 texts)
    'iid_boolean': 'iid must be Boolean',
    'panels_required': 'a declared panel map is required; do not infer physical limits from observed MICs',
    'panels_shape': '--panels must map each panel name to an object of drug -> concentrations',
    'panels_twice': '--panels declares {panel}/{drug} twice (names differ only in case)',
    'wide_needs_columns': '--wide requires explicit --drug-column declarations',
    'columns_need_wide': '--drug-column requires --wide',
    'duplicate_grouping': 'duplicate grouping columns',
    'duplicate_drug': 'duplicate drug columns',
    # values (3.0.0 texts; name is the name of the value, such as concentration, p or design_effect)
    'value_real': '{name} must be a finite real number',
    'value_below': '{name} is below its permitted range',
    'value_above': '{name} is above its permitted range',
    'grid_sequence': 'concentrations must be a sequence',
    'grid_order': 'concentrations must be nonempty, strictly increasing and distinct',
    'percentiles_empty': 'percentiles must be a nonempty array',
    'percentiles_distinct': 'percentiles must be distinct',
    'deff_range': 'design_effect must be between 1 and 100',
    # the panel table
    'panel_columns_missing': ('{file}: a panel table needs the columns panel, drug and concentrations (mg/L); found: '
                              '{found}. "panel-mic template READINGS" writes one to fill in.'),
    'panel_drug_empty': '{file}, row {row}: the drug is empty. Name the drug or delete the row.',
    'concentration_unsplittable': ('{file}, row {row} (panel {panel}, drug {drug}): "{token}" cannot be split into '
                                   'concentrations. Separate them with spaces or semicolons, and write decimals with '
                                   'a point or a single comma.'),
    'concentration_not_number': ('{file}, row {row} (panel {panel}, drug {drug}): "{token}" is not a concentration. '
                                 'Write numbers such as 0.25 or 8, in mg/L, separated by spaces or semicolons.'),
    'panel_duplicate': ('{file}: rows {first} and {second} both declare panel {panel}, drug {drug}. Keep one row for '
                        'each panel and drug.'),
    'panel_no_rows': '{file}: the panel table has no rows. Give one row for each panel and drug.',
    # used by the page only: its reader of workbooks, the values it offers, its labels
    'xlsx_needs_decompression': ('This browser cannot open .xlsx files here. Save the sheet as CSV UTF-8, or '
                                 'select the cells in Excel and paste them into the box.'),
    'zip64': '{file} uses the zip64 format, which this page does not read. Save the sheet as "CSV UTF-8".',
    'percentiles_domain': 'this page computes MIC90, P95 and P99; use the panel-mic command for other percentiles',
    'alpha_domain': 'the confidence must be two-sided 95% or 90%',
    'percentile_decimal': 'the percentile {p} is not a decimal number',
    'n_limit_reason': 'n above {limit:int}: analyse this group with the panel-mic command',
    'deff_format': ('The design effect is a number from 1 to 100 with at most two decimals, written with a point or '
                    'a comma (for example 1.65).'),
    'panel_table_label': 'the panel table',
    'pasted_label': 'the pasted table',
}

# ---------------------------------------------------------------- problems of rows and groups

#: What is wrong with a row or a group, and what to do. {where} is "Row N, column C: " (or "Row N: "), or nothing for
#: a record of the whole group. Several rows with the same problem, column and reading are shown as one entry headed
#: by where.rows.
PROBLEM_MESSAGES = {
    'where.row': 'Row {row:int}, column {column}: ',
    'where.row.only': 'Row {row:int}: ',
    'where.rows': 'Rows {list}, column {column}: ',
    'where.rows.only': 'Rows {list}: ',
    'where.line': 'Line {row:int} of the pasted table, column {column}: ',
    'where.line.only': 'Line {row:int} of the pasted table: ',
    'UNPARSEABLE_READING.text': ('{where}"{reading}" is not a reading. Write it as your laboratory system prints it, for '
                                 'example 0.5, <=0.25 or >16, or leave the cell empty (or write NT) if there is no '
                                 'reading.'),
    'UNPARSEABLE_READING.ambiguous': ('{where}"{reading}" can be read as a thousand or as a decimal (1,024 or 1.024). '
                                      'Write decimals with a point or a comma and no thousands separator.'),
    'UNPARSEABLE_READING.range': ('{where}"{reading}" is outside the concentrations Panel-MIC reads (0.000001 to '
                                  '1,000,000␣mg/L). Correct the reading.'),
    'UNPARSEABLE_READING.date': ('{where}"{reading}" looks like a date: the spreadsheet program has probably turned a '
                                 'reading such as 4/2 into a date. Format the column as text, enter the readings again '
                                 'and save the file.'),
    'UNPARSEABLE_READING.second': ('{where}"{reading}" has a second number after the slash that is not above 0. Correct '
                                   'the reading.'),
    'UNPARSEABLE_READING.lost_sign': ('{where}the reading "{reading}" has lost its ≤ or ≥ sign, probably because the '
                                      'file was saved as plain CSV. Save it as CSV UTF-8 and run again.'),
    'UNPARSEABLE_READING.excel_error': ('{where}"{reading}" is a spreadsheet formula error, not a reading. Replace it '
                                        'with the reading as your laboratory system printed it, or leave the cell '
                                        'empty if there is no reading.'),
    'UNPARSEABLE_READING.interpretation': ('{where}"{reading}" is an interpretation (S, I or R), not an MIC reading. '
                                           'Export the MIC values from your laboratory system, for example 0.5, <=0.25 '
                                           'or >16, and run again.'),
    'READING_NOT_ON_PANEL.above': ('{where}the reading "{reading}" is not a concentration tested for {drug} on '
                                   '{panel_text} ({grid}␣mg/L). This panel stops at {u}: if the isolate grew in every '
                                   'well, the reading is >{u}. Check the plate layout; the tested concentrations come '
                                   'from the layout, never from the readings.'),
    'READING_NOT_ON_PANEL.below': ('{where}the reading "{reading}" is not a concentration tested for {drug} on '
                                   '{panel_text} ({grid}␣mg/L). The lowest concentration tested is {low}␣mg/L: if no '
                                   'well showed growth, the reading is ≤{low}. If this plate also tested {value}␣mg/L, '
                                   'add {value} to the tested concentrations of {drug} on {panel_text}.'),
    'READING_NOT_ON_PANEL.between': ('{where}the reading "{reading}" is not a concentration tested for {drug} on '
                                     '{panel_text} ({grid}␣mg/L): {value}␣mg/L lies between two tested concentrations. '
                                     'Check the reading against the plate, and the tested concentrations declared for '
                                     '{drug} on {panel_text}.'),
    'panel_text.named': 'panel {panel}',
    'panel_text.unnamed': 'the panel',
    'INVALID_SECOND_COMPONENT': ('{where}the second number after the slash in "{reading}" is too large to use. Correct '
                                 'the reading.'),
    'INCONSISTENT_OR_MISSING_SECOND_COMPONENT.row': ('{where}"{reading}" has no second number after a slash, but other '
                                                     'readings of this group have one (such as 4/76). Give every '
                                                     'reading of the group its second number, or none of them.'),
    'INCONSISTENT_OR_MISSING_SECOND_COMPONENT.group': ('The second numbers after the slash differ between the readings '
                                                       'of this group; they must be all equal, or all in the same ratio '
                                                       'to the first number. Check the readings of this group.'),
    'INCONSISTENT_OR_MISSING_SECOND_COMPONENT.unread': ('Readings of this group have a second number after a slash, and '
                                                        'the readings that cannot be read cannot be checked for theirs. '
                                                        'Correct the readings listed for this group.'),
    'MISSING_UNIT': ('{where}the isolate column is empty, so the row cannot be matched to an isolate. Fill it in or '
                     'delete the row.'),
    'MISSING_SPECIES_OR_DRUG': ('{where}column {columns} {is_are} empty. Fill {it_them} in or delete the row; every '
                                'reading needs its species and its drug.'),
    'MISSING_STRATUM': ('{where}column {columns} {is_are} empty. Fill {it_them} in or delete the row; every row needs '
                        'a value in each grouping column.'),
    'MISSING_STRATUM.column': 'grouping column',
    'COUNTED': '{count:int} rows of this group have the problem {code}.',
    'PANEL_NOT_DECLARED.panel': ('Panel "{panel}" is not declared (declared: {panels}). Add the concentrations tested '
                                 'for {drug} on panel {panel}, from the plate layout, to the panel declaration, or '
                                 'correct the panel name in the readings.'),
    'PANEL_NOT_DECLARED.drug': ('{drug} is not declared for panel "{panel}" (declared for it: {drugs}). Add its tested '
                                'concentrations, from the plate layout, to the panel declaration, or correct the drug '
                                'name in the readings.'),
    'PANEL_NOT_DECLARED.nopanel': ('The readings have no panel column, and no concentrations are declared without a '
                                   'panel name (declared: {panels}). Declare the tested concentrations of {drug} '
                                   'without a panel name (in a panel table, leave the panel cell empty), add a panel '
                                   'column to the readings, or name the panel of all rows with --panel-name.'),
    'INVALID_DECLARED_PANEL': ('The concentrations declared for {drug} on {panel_text} ({grid}␣mg/L) cannot be used: '
                               'they must lie between 0.000001 and 1,000,000␣mg/L, rise from one to the next, and each '
                               'be more than 1.15 times the one before. Correct the panel declaration.'),
    'INVALID_DECLARED_PANEL.empty': ('No tested concentrations are declared for {drug} on {panel_text}. Fill them in '
                                     'from the plate layout, lowest first, separated by spaces or semicolons, and run '
                                     'the analysis again.'),
    'NO_READINGS': ('This group has no readings: all {rows:int} of its rows are empty or marked as missing. Check the '
                    'column of the readings.'),
    'NOT_ANALYSED': 'This group could not be analysed: {reason}.',
    'OUTSIDE_PAGE_DOMAIN.n': ('This group has {n:int} isolates; the page analyses up to {limit:int} per group. Analyse '
                              'the table on the command line: {command}'),
    'OUTSIDE_PAGE_DOMAIN.missing': ('This group has {n:int} isolates with a reading and {k:int} without; the page '
                                    'analyses up to {limit:int} per group, counting those without a reading. Analyse '
                                    'the table on the command line: {command}'),
    'RETEST_ORDER_UNKNOWN': ('{where}isolate {isolate} was tested more than once, and its test dates ({times}) can be '
                             'read day first or month first, which changes which test is the latest. Export the file '
                             'with the year first (for example 2026-01-14 09:30), or delete the test that is not to be '
                             'used.'),
    'list_separator': ', ',
    'and': ' and ',
    'or': ' or ',
    'none': 'none',
    'is': 'is',
    'are': 'are',
    'it': 'it',
    'them': 'them',
    'quoted': '"{text}"',
    'shortened': '{text}...',
}
#: Longest reading or name shown in full in a message; a longer one is cut there and ends with PROBLEM_MESSAGES
#: 'shortened'.
SHOWN_LENGTH = 60
#: Most row numbers listed in one entry (more: "and k more"), most entries shown per problem code and group.
LISTED_ROWS = 10
SHOWN_PROBLEMS = 50

SCOPE = ('Each group and percentile is tested separately, without correction for multiple testing. '
         'Independence is a user declaration.')

# ---------------------------------------------------------------- the report

NOTE = ('Decisions assume independent, representative isolates and correct readings; each group and percentile '
        'is tested separately. Research use, not a clinical interpretation.')

MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
          'November', 'December']

#: Every string of the report (text, HTML fragment, workbook). Keys ending in .one/.many are chosen by count.
REPORT_TEMPLATES = {
    # header
    'title': 'Panel-MIC report',
    'title.text': 'Panel-MIC {version} report',
    'document.title': 'Panel-MIC report: {name}, {date}',
    'date': '{day:i} {month} {year:i}',
    'subtitle.one': 'Whether {qs} lies within the dilution panel, decided at the highest tested concentration U',
    'subtitle.many': 'Whether {qs} lie within the dilution panel, decided at the highest tested concentration U',
    'version.line': 'Panel-MIC {version}',
    'label.readings': 'Readings',
    'label.request': 'Request',
    'label.panels': 'Panels',
    'label.tested': 'Tested, mg/L',
    'label.columns': 'Columns',
    'label.settings': 'Settings',
    'label.isolates': 'Isolates',
    'label.reproduce': 'To reproduce',
    'label.software': 'Software',
    'field': '{label}: {text}',
    'readings.file': '{name}, {rows:int} {row_w} in {groups:int} {group_w}',
    'readings.pasted': 'pasted table, {rows:int} {row_w} in {groups:int} {group_w}',
    'request.one': '{name}, counts of 1 group',
    'request.name': 'Request',
    'sha.file': 'SHA-256␣{sha}',
    'sha.text': 'SHA-256 of the text␣{sha}',
    'panels.file': '{name}',
    'panels.typed': 'typed on the page',
    'panels.edited': 'typed on the page (started from {name})',
    'source.pasted': 'pasted table',
    'source.typed': 'typed on the page',
    'tested.line': '{panel}: {drugs}',
    'tested.line.nopanel': '{drugs}',
    'tested.drug': '{drug} {list} (U␣{u})',
    'tested.request': '{list} (U␣{u})',
    'columns.as': '{header} as {role}',
    'columns.wide': '; one column of readings per drug: {names}',
    'columns.split': '; groups split by {names}',
    'columns.unit': '; each isolate counted once by {name}',
    'columns.unused': '; not used: {names}',
    'columns.nopanel': '; no panel column',
    'columns.panel_name': '; no panel column, all rows on panel {name}',
    'columns.title_rows.one': '; row 1 is a title, the column names are in row {header:int}',
    'columns.title_rows.many': '; rows 1 to {last:int} are titles, the column names are in row {header:int}',
    # the Columns line of a Sensititre SWIN export ({encoding} from SWIN['encodings'], {separator} separator.*, column
    # letters of the first row of the export)
    'columns.swin.extended': ('Sensititre SWIN export, extended layout ({encoding}, {separator}): isolate from column '
                              '{isolate}, species from column {species}, panel from column {panel}, test time from '
                              'column {time}; readings from the groups of drug code, MIC and interpretation that follow '
                              '(interpretations not used).'),
    'columns.swin.compact': ('Sensititre SWIN export, compact layout ({encoding}, {separator}): isolate from column '
                             '{isolate}, species from column {species}, all rows on panel {name}, test time from column '
                             '{time}; readings from the groups of drug code, MIC and interpretation that follow '
                             '(interpretations not used).'),
    'separator.tab': 'tab-separated',
    'separator.comma': 'comma-separated',
    'swin.layout.compact': 'compact',
    'swin.layout.extended': 'extended',
    'role.species': 'species',
    'role.drug': 'drug',
    'role.panel': 'panel',
    'role.mic': 'MIC readings',
    'level': '{percent:g}%',
    'settings': 'two-sided {level} confidence; {design}; {qs}',
    'settings.d1': 'design effect 1 (no clustering assumed)',
    'settings.d': 'design effect {d:g}',
    'isolates.declared': 'declared independent and representative; Panel-MIC cannot check this',
    'isolates.declared.design': ('declared representative; clustering allowed for by design effect {d:g}; Panel-MIC '
                                 'cannot check this'),
    'isolates.not_declared': 'not declared independent; the report gives counts and sample values, no decisions',
    'software': ('Panel-MIC {version}; the rule and its thresholds are those of version 3.0.0, and the lines marked '
                 'Table 4 wording give the words of Table 4 of the article.'),
    # the reproduce line: each option with a value is written by shell_option (its name, then the value as
    # shell_quote writes it); a readings file whose name starts with - is written as ./name
    'reproduce.line': 'panel-mic analyse {readings}{options}',
    'reproduce.here': './{name}',
    'reproduce.panels': '--panels',
    'reproduce.panel_name': '--panel-name',
    'reproduce.column': '--column',
    'reproduce.column.value': '{role}={header}',
    'reproduce.mic_column': '--mic-column',
    'reproduce.ignore': '--ignore-column',
    'reproduce.wide': ' --wide',
    'reproduce.drug_column': '--drug-column',
    'reproduce.isolate_column': '--isolate-column',
    'reproduce.by': '--by',
    'reproduce.sheet': '--sheet',
    'reproduce.percentile': ' --percentile {v:g}',
    'reproduce.confidence': ' --confidence 90',
    'reproduce.design_effect': ' --design-effect {v:g}',
    'reproduce.iid': ' --independent-isolates',
    'reproduce.pasted': 'readings.csv',
    'reproduce.typed': 'panels.xlsx',   # the panel table the page saves first; its stem names the CSV too
    # sections
    'section.summary': '1 Summary',
    'section.groups': '2 Groups',
    'section.problems': '3 Problems and notes',
    'section.terms': '4 What the terms mean',
    'section.paste': '5 Text to paste',
    'section.record': '6 Record of the run',
    'section.summary.text': '1 SUMMARY',
    'section.groups.text': '2 GROUPS',
    'section.problems.text': '3 PROBLEMS AND NOTES',
    'section.terms.text': '4 WHAT THE TERMS MEAN',
    'section.paste.text': '5 TEXT TO PASTE',
    'section.record.text': '6 RECORD OF THE RUN',
    # 1 summary
    'summary.all': '{groups:int} {group_w} analysed from {rows:int} {row_w}, none refused.',
    'summary.some_refused': ('{analysed:int} of {groups:int} groups analysed from {rows:int} {row_w}; {refused:int} '
                             'refused (see 3 Problems and notes).'),
    'summary.all_refused.one': '1 group from {rows:int} {row_w}, refused (see 3 Problems and notes).',
    'summary.all_refused.many': '{groups:int} groups from {rows:int} {row_w}, all refused (see 3 Problems and notes).',
    'summary.no_iid': ('{groups:int} {group_w} from {rows:int} {row_w}, none refused. No decisions: the isolates were '
                       'not declared independent and representative.'),
    'summary.request.one': '1 group, given as counts in the request.',
    'decisions.title': 'Decisions',
    'decisions.title.text': 'DECISIONS',
    'decisions.col.percentile': 'Percentile',
    'decisions.col.within': 'within the panel',
    'decisions.col.above': 'above the panel',
    'decisions.col.too_few': 'unresolved: too few isolates',
    'decisions.col.above_u': 'unresolved: readings above U',
    'decisions.col.refused': 'refused',
    'lead.title': '{q} for the report',
    'lead.title.text': '{Q} FOR THE REPORT',
    'lead.col.number': '#',
    'lead.col.group': 'Group',
    'lead.col.tested': 'Range tested, mg/L',
    'lead.col.n': 'n',
    'lead.col.a': 'A',
    'lead.col.m': 'M',
    'lead.col.value': '{q}, mg/L',
    'lead.col.interval': '{level} interval, mg/L',
    'lead.col.decision': 'Decision',
    'lead.col.next': 'Next step',
    'lead.brief': 'The value and next step of each group are in the report and the table.',
    'lead.caption': ('n: isolates tested; A: readings above the highest tested concentration U (>U); M: readings '
                     'unclear at U. {q} is the value to report, with its {level} interval when it lies within the '
                     'panel. Range tested gives the concentrations of each panel; the highest, U, is where the panel '
                     'stops, not a {q} value. A sample value describes only the isolates tested.'),
    'lead.text.head': '{number:int}␣␣{name} (n␣=␣{n:int}, A␣=␣{a:int}, M␣=␣{m:int}; tested {tested}␣mg/L)',
    # a refused group: with the tested range when the report has it; without it, "no tested concentrations declared"
    # only when the group was refused because its drug is not declared for its panel, else the name alone
    'lead.text.head.refused': '{number:int}␣␣{name} (tested {tested}␣mg/L)',
    'lead.text.head.undeclared': '{number:int}␣␣{name} (no tested concentrations declared)',
    'lead.text.head.name': '{number:int}␣␣{name}',
    'lead.text.next': 'next step: {next}',
    'tested.range': '{low} to {high}',
    'value.not_determined': 'not determined',
    'value.no_decision': 'no decision',
    'value.not_analysed': 'not analysed',
    'value.sample.short': 'sample {q} {sample} (n␣=␣{n:int})',
    'value.sample.none': 'no sample value (n␣=␣{n:int})',
    'value.within_no_sample': 'depends on unclear readings',
    'interval.both': '{lo} to {hi}',
    'interval.single': '{lo}',
    'interval.up_to': 'up to {hi}',
    'interval.open_above': 'from {lo}, no upper limit',
    'interval.open_both': 'any value',
    'decision.within': 'within the panel',
    'decision.above': 'above the panel',
    'decision.too_few': 'unresolved: too few isolates',
    'decision.above_u': 'unresolved: readings above U',
    'decision.unclear': 'unresolved: readings above U',
    'decision.no_decision': 'no decision',
    'decision.no_decision.table': 'independence not declared',
    'decision.refused': 'refused',
    'decision.text.within': 'within the panel',
    'decision.text.above': 'above the panel',
    'decision.text.too_few': 'unresolved (too few isolates)',
    'decision.text.above_u': 'unresolved (readings above U)',
    'decision.text.unclear': 'unresolved (readings above U)',
    'overview.title': 'Where the population {q} can lie',
    'overview.col.where': 'The {level} interval on each panel, aligned at U',
    'overview.col.interval': '{level} interval, mg/L',
    'overview.caption': ('Each box is the {level} interval of the population {q} on the panel of its group (ticks: '
                         'tested concentrations), drawn with the top of every panel, U, at the dashed line: within the '
                         'panel when the box ends left of the line, above when it lies right of it, unresolved when it '
                         'crosses it. Triangle: sample value; arrow: the interval reaches the end of the panel or has '
                         'no limit on that side.'),
    'dont.no_iid': ('All groups: without the declaration that the isolates are independent and representative, no '
                    'statement about the population is made; a sample value describes only the isolates tested.'),
    'work.title': 'Work list',
    'work.title.text': 'WORK LIST',
    'work.isolates': 'More isolates',
    'work.panel': 'A wider panel',
    'work.reread': 'Re-read or retest unclear readings',
    'work.declare': 'Declare independence',
    'work.fix': 'Fix the problems and run again',
    'work.item': '{number:int} {name}, {qs}: {text}',
    'work.item.group': '{number:int} {name}: {text}',
    'work.isolates.extra': 'test at least {extra:int} more isolates ({need:int} in all) if all of them read at or below {u}',
    'work.isolates.more': 'test more than {n_limit:int} more isolates',
    'work.isolates.projection': ('test at least {more:int} more isolates ({k:int} in all) if the share above {u} stays '
                                 'at {share:pct1}'),
    'work.isolates.share': 'test {more:int} more isolates ({k:int} in all) if the share above {u} stays at {share:pct1}',
    'work.isolates.share.m': ('test {more:int} more isolates ({k:int} in all) if the share above or unclear at {u} stays '
                              'at {share:pct1}'),
    'work.panel.retest': 'retest the {x_text} on a panel that reaches higher',
    'work.reread.item': 're-read or retest the {m:int} unclear readings',
    'work.declare.item': 'declare that the isolates are independent and representative, if they are',
    'work.fix.item': 'see 3 Problems and notes',
    'work.none': 'Nothing to do: every result is within or above the panel.',
    'work.missing': 'Read the missing readings',
    'work.missing.item': 'read or retest the {k:int} isolates without a reading before reporting',
    # 2 groups
    'groups.legend.title': 'How to read the figures',
    'group.title': '{number:int}␣␣{name}',
    'group.title.text': 'Group {number:int} of {groups:int}: {name}',
    'group.separator': ', ',
    'group.panel': 'panel {panel}',
    'group.stratum': '{name} {value}',
    'counts': ('{n:int} {isolate_w} tested; {a:int} read above {u}, {m:int} unclear at {u} (n␣=␣{n:int}, A␣=␣{a:int}, '
               'M␣=␣{m:int}).'),
    'counts.design': ('{n:int} {isolate_w} tested; {a:int} read above {u}, {m:int} unclear at {u} (n␣=␣{n:int}, '
                      'A␣=␣{a:int}, M␣=␣{m:int}; design effect {d:g}, effective n␣=␣{ne:g4}).'),
    'panel.named': 'Panel {panel} tested {drug} at {list}␣mg/L; U␣=␣{u}.',
    'panel.unnamed': 'Tested at {list}␣mg/L; U␣=␣{u}.',
    'rows.unit': ('Rows: {rows:int} in the table, {missing:int} without a reading; {dups:int} repeated {row_w} of an '
                  'isolate set aside (isolate column {column}).'),
    'rows.nounit': ('Rows: {rows:int} in the table, {missing:int} without a reading; repeated isolates not checked (no '
                    'isolate column chosen).'),
    'rows.request': 'Counts as given in the request {name}.',
    'rows.swin': ('Rows: {rows:int} in the export, {missing:int} without a reading; {dups:int} earlier {test_w} of an '
                  'isolate replaced by a later test.'),
    # the line of a group with rows without a reading: the head, then one sentence, or one sentence per
    # set of percentiles with the same outcome (missing.for)
    'missing.head': 'Missing readings: {k:int}, not counted in n.',
    'missing.stays_within': 'Whatever they read, the decision stays within the panel.',
    'missing.stays_within.value': 'The value to report and its interval can still change when they are read.',
    'missing.stays_above': 'Whatever they read, the decision stays above the panel.',
    # a decision that reading them could change: how many of the k must read against it (c), and the share of the n
    # isolates read that did (missing.share); unclear at U counts as above U for within, as at or below U for above
    'missing.could_change.within': ('The decision changes only if at least {c:int} of the {k:int} read above {u}; of '
                                    'the {n:int} isolates read, {share} did.'),
    'missing.could_change.above': ('The decision changes only if at least {c:int} of the {k:int} read at or below {u}; '
                                   'of the {n:int} isolates read, {share} did.'),
    'missing.share': '{share:pct1}',
    'missing.unresolved': 'Reading them adds them to n.',
    'missing.for': '{qs}: {text}',
    'refused.line': 'Refused: no decision for this group. See 3 Problems and notes.',
    'u': '{u:g}␣{unit}',
    'dist.label.mic': 'MIC, mg/L',
    'dist.label.isolates': 'Isolates',
    'dist.label.unclear': 'unclear',
    'dist.label.pooled': 'range',
    'dist.unclear.one': 'The unclear reading may lie at {cells}␣mg/L.',
    'dist.unclear.many': 'The {m:int} unclear readings may lie at {cells}␣mg/L.',
    'dist.pooled.low': '{count:int} readings at or below {hi}␣mg/L are given together, not per concentration.',
    'dist.pooled.range': '{count:int} readings from {lo} to {hi}␣mg/L are given together, not per concentration.',
    'fig.axis.isolates': 'Isolates',
    'fig.axis.unit': 'mg/L',
    'fig.u': 'U␣=␣{u}',
    'fig.am': '{a:int} + {m:int}',
    'fig.pooled.label': '{c:int} readings, not given per concentration',
    'fig.aria': 'MIC distribution of {name} with the {level} interval of {qs}',
    'overview.aria': '{level} interval of the population {q} of {name}',
    'pct.label.decision': 'Decision',
    'pct.label.check': 'Check',
    'pct.label.projection': 'Projection',
    'pct.label.next': 'Next step',
    'pct.label.full': 'Table 4 wording',
    'pct.col.percentile': 'Percentile',
    'pct.col.report': 'Report',
    'pct.col.decision': 'Decision and check',
    'pct.col.next': 'Next step',
    'sample.label': ('Sample value of the {n:int} {isolate_w} tested: {sample}␣{unit} (n␣=␣{n:int}, A␣=␣{a:int}, '
                     'M␣=␣{m:int}); not the population {q}.'),
    'sample.none': ('Sample value: none; it depends on the {m:int} unclear readings (n␣=␣{n:int}, A␣=␣{a:int}, '
                    'M␣=␣{m:int}).'),
    'sample.none.pooled': ('Sample value: none; it depends on readings given only as a range (n␣=␣{n:int}, '
                           'A␣=␣{a:int}, M␣=␣{m:int}).'),
    'meaning.within.one': ('With {level} confidence the population {qs} lies at or below {u}, the highest concentration '
                           'tested, so the panel can locate it: the sample value estimates it and the {level} interval '
                           'bounds it.'),
    'meaning.within.many': ('With {level} confidence the population {qs} lie at or below {u}, the highest concentration '
                            'tested, so the panel can locate them: the sample values estimate them and the {level} '
                            'intervals bound them.'),
    'meaning.above.one': ('With {level} confidence the population {qs} lies above {u}, the highest concentration tested, '
                          'so the panel cannot give its value.'),
    'meaning.above.many': ('With {level} confidence the population {qs} lie above {u}, the highest concentration '
                           'tested, so the panel cannot give their values.'),
    'meaning.too_few.above': ('{a:int} of {n:int} readings {is_are_a} above {u}, and at least {b:int} {is_are_b} needed '
                              'to place {qs} above the panel; {n:int} {isolate_w} {is_are} too few to place {it} within '
                              'the panel, whatever they read.'),
    'meaning.too_few.no_above': ('{n:int} {isolate_w} {is_are} too few to place {qs} within the panel or above it, '
                                 'whatever they read.'),
    'it.one': 'it',
    'it.many': 'them',
    'meaning.above_u.one': 'Too many readings above {u} to place {qs} within the panel, too few to place it above.',
    'meaning.above_u.many': 'Too many readings above {u} to place {qs} within the panel, too few to place them above.',
    'meaning.above_u.m.one': ('Too many readings above or unclear at {u} to place {qs} within the panel, too few above '
                              '{u} to place it above.'),
    'meaning.above_u.m.many': ('Too many readings above or unclear at {u} to place {qs} within the panel, too few above '
                               '{u} to place them above.'),
    'meaning.unclear.one': 'Whether {qs} lies within the panel depends on the {m_text} at {u}.',
    'meaning.unclear.many': 'Whether {qs} lie within the panel depends on the {m_text} at {u}.',
    'meaning.unclear.m.one': 'unclear reading',
    'meaning.unclear.m.many': '{m:int} unclear readings',
    'check.with': 'with {n:int} {isolate_w}{design}, ',
    'check.design': ' and design effect {d:g}',
    'check.within.first': '{q} is within the panel if at most {w:int} read above or unclear at {u}',
    'check.within.next': '{q} if at most {w:int}',
    'check.above.first': '{q} is above the panel if at least {b:int} read above {u}',
    'check.above.next': '{q} if at least {b:int}',
    'check.both': ('{q} is within the panel if at most {w:int} read above or unclear at {u}, and above it if at least '
                   '{b:int} read above {u}'),
    'check.both.no_above': ('{q} is within the panel if at most {w:int} read above or unclear at {u}, and cannot be '
                            'above it with {n:int} isolates'),
    'check.did': '; {x:int} did.',
    'check.did.none': '; none did.',
    'check.did.m': '; {a:int} read above and {m:int} {were_was} unclear.',
    'check.too_few': 'within the panel needs at least {n_min:int} isolates{need}; {above}.',
    'check.too_few.need': ', and with these {x:int} readings above {u} at least {need:int}',
    'check.too_few.need.m': ', and with these {x:int} readings above or unclear at {u} at least {need:int}',
    'check.too_few.need.more': ', and with these {x:int} readings above {u} more than {limit:int}',
    'check.too_few.need.more.m': ', and with these {x:int} readings above or unclear at {u} more than {limit:int}',
    'check.too_few.need.one': ', and with this reading above {u} at least {need:int}',
    'check.too_few.need.m.one': ', and with this reading above or unclear at {u} at least {need:int}',
    'check.too_few.need.more.one': ', and with this reading above {u} more than {limit:int}',
    'check.too_few.need.more.m.one': ', and with this reading above or unclear at {u} more than {limit:int}',
    'check.too_few.no_within': 'no number of isolates up to {limit:int} places {q} within the panel; {above}.',
    'check.too_few.above': 'above the panel needs at least {b:int} readings above {u}, and there {there}',
    'check.too_few.no_above': 'with {n:int} {isolate_w} no count places it above the panel either',
    'there.none': 'are none',
    'there.one': 'is 1',
    'there.many': 'are {a:int}',
    'projection.too_few': ('At an unchanged share of {share:pct1} (limit {share_limit:int}%), {k:int} isolates or more '
                           'would show {q} above the panel, while {extra:int} more isolates are enough for within the '
                           'panel only if all of them read at or below {u}.'),
    'projection.too_few.short': ('At an unchanged share of {share:pct1} (limit {share_limit:int}%), {k:int} isolates or '
                                 'more would show {q} above the panel.'),
    'next.above': 'None needed: report >{u}.',
    'next.too_few': ('Test at least {extra:int} more isolates (enough only if all of them read at or below {u}), or '
                     'report {q} for a larger group, for example several years together, which then describes that '
                     'larger population. A wider panel cannot help.'),
    'next.too_few.more': ('Test more than {n_limit:int} more isolates, or report {q} for a larger group, for example '
                          'several years together, which then describes that larger population.'),
    'next.too_few.projection': ('Test more isolates. At the same share ({share:pct1}), {k:int} isolates in all would '
                                'show {q} above the panel; {q} can be within the panel only with {need:int} isolates in '
                                'all, all of the {extra:int} new ones at or below {u}. Or report {q} for a larger group, '
                                'for example several years together. A wider panel cannot help.'),
    'next.too_few.projection.more': ('Test more isolates. At the same share ({share:pct1}), {k:int} isolates in all '
                                     'would show {q} above the panel; {q} can be within the panel only with more than '
                                     '{limit:int} isolates in all. Or report {q} for a larger group, for example several '
                                     'years together. A wider panel cannot help.'),
    'next.unclear': ('Re-read or retest the {m:int} isolates with unclear readings; {q} is within the panel if at most '
                     '{r:int} of them read above {u}. Replace the old reading in its row; do not add a row.'),
    'next.above_u.panel': ('Retest the {x_text} on a panel that reaches higher: {q} is within the panel if at least '
                           '{wider:int} of them read at or below its top.'),
    'next.above_u.share_within': ' At the same share ({share:pct1}), {k:int} isolates in all would place {q} within the panel.',
    'next.above_u.share_above': ' At the same share ({share:pct1}), {k:int} isolates would show that {q} lies above the panel.',
    'next.x.one': 'isolate above {u}',
    'next.x.many': '{x:int} isolates above {u}',
    'next.x.m.one': 'isolate above or unclear at {u}',
    'next.x.m.many': '{x:int} isolates above or unclear at {u}',
    'next.no_decision': ('Declare that the isolates are independent and representative, if they are '
                         '(--independent-isolates on the command line, the independence box on the page).'),
    'next.no_decision.short': 'Declare that the isolates are independent and representative, if they are.',
    'next.refused': 'See 3 Problems and notes.',
    'group.dont.title': 'What not to conclude',
    'group.dont.above': 'Write >{u}, not {u_plain} or a higher number.',
    'group.dont.too_few': '{sample_text} describes the {n:int} isolates tested, not the population.',
    'group.dont.sample': '{sample}␣{unit}',
    'group.dont.sample.none': 'The sample value, which depends on unclear readings,',
    'group.dont.sample.pooled': 'The sample value, which depends on readings given only as a range,',
    'group.dont.above_u': '{q} is not determined: do not report {u} or >{u} as its value.',
    'group.dont.above_u.sample': '{q} is not determined: do not report the sample value {sample}␣{unit}, {u} or >{u} as its value.',
    'group.dont.unclear': ('Do not count the {m:int} unclear readings as above or at or below {u} until they are re-read '
                           'or retested.'),
    'group.dont.within': 'Report {q} with its {level} interval, not as {u}, the top of the panel.',
    'group.dont.no_decision': 'Without the declaration a sample value describes only the isolates tested.',
    # 3 problems and notes
    'problems.title': 'Problems',
    'problems.title.text': 'PROBLEMS',
    'problems.none.table': 'None: every row was used and every reading is a concentration of its declared panel.',
    'problems.none.notes': 'None: no group was refused.',
    'problems.none.request': 'None.',
    'problems.count': '{refused:int} {group_w} refused because of {rows:int} {row_w}.',
    'problems.count.group': '{refused:int} {group_w} refused.',
    'problems.group': '{name}: refused, no decision.',
    'problems.others.one': 'The other row of this group has no problem.',
    'problems.others.many': 'The other {k:int} rows of this group have no problem.',
    'problems.code': 'Code: {code}',
    'problems.more': '{k:int} more problems with this code are in the Problems sheet of the workbook and in the JSON.',
    'notes.title': 'Notes',
    'notes.title.text': 'NOTES',
    'notes.none': 'No row was set aside: every row of the table was used.',
    'notes.group': '{name}:',
    'notes.duplicate': ('Row {row:int}, isolate {isolate}: not used. Row {kept:int} of the same isolate came first and '
                        'is the one counted; the first row of an isolate is always the one used, chosen before its '
                        'reading is looked at.'),
    'notes.duplicate.lost': ('Row {row:int}, isolate {isolate}: the reading {reading} was not used. Row {kept:int} of '
                             'the same isolate came first and has no reading, so the isolate is counted as without a '
                             'reading. Delete the row you do not want counted.'),
    'notes.retest': ('Row {row:int}, isolate {isolate}: tested again later (row {kept:int}, {kept_time}); this test of '
                     '{time} is not used. The latest test of an isolate is the one counted, chosen by its time before its '
                     'reading is looked at.'),
    'notes.retest.lost': ('Row {row:int}, isolate {isolate}: the reading {reading} of {time} was not used. The later '
                          'test in row {kept:int} ({kept_time}) has no reading, so the isolate is counted as without a '
                          'reading.'),
    'notes.retest.same_time': ('Row {row:int}, isolate {isolate}: not used. Row {kept:int} has the same test time '
                               '({time}) and comes first in the file, so it is the one counted. Check which of the two '
                               'tests is right.'),
    'notes.missing': '{rows}: no reading, not counted in n.',
    'notes.isolate': ('{column} was not used. If it names the isolates, add {option} so that each isolate is counted '
                      'once (on the page: set its menu to Isolate).'),
    'notes.isolate.repeat': ' {value} appears {times} in {group} ({rows}).',
    'notes.isolate.twice': 'twice',
    'notes.isolate.times': '{k:int} times',
    'notes.isolate.rows': 'rows {list}',
    'notes.more': 'and {k:int} more rows; all of them are in the Problems sheet of the workbook and in the JSON.',
    'rows.one': 'Row {row:int}',
    'rows.many': 'Rows {list}',
    'rows.more': '{list} and {k:int} more',
    # 4 terms
    'terms.design.more': ' and design effect {d:g}',
    'minimum.first': '{n:int} isolates for {q}',
    'minimum.next': '{n:int} for {q}',
    'minimum.first.none': 'more than {limit:int} isolates for {q}',
    'minimum.next.none': 'more than {limit:int} for {q}',
    'share.limit': '{share:g}%',
    # 5 text to paste
    'paste.methods.label': 'Methods',
    'paste.references.label': 'References',
    'paste.results.label': 'Results',
    'paste.methods': ('From the number of isolates (n), the number of readings above the highest tested concentration '
                      'U (A) and the number of unclear readings at U (M), {qs} {was_were} classified as within the '
                      'dilution panel, above it or unresolved by the exact counting rule of reference [1], at two-sided '
                      '{level} confidence, {who}. Software: reference [2].'),
    'paste.methods.iid': 'for isolates declared representative of the population and independent',
    'paste.methods.design': 'for isolates declared representative of the population, with a design effect of {d:g}',
    'paste.methods.none': 'No methods sentence: no decision was made.',
    'paste.ref1': ('[1] Kochanowski M, Żmudzki J. Counts at the highest tested concentration show whether MIC90 lies '
                   'within the dilution panel and whether more isolates or wider panels help.'),
    'paste.ref2': ('[2] Kochanowski M. Panel-MIC: deciding whether MIC90, P95 and P99 lie within the dilution panel '
                   '[software]. Version {version}. Zenodo; 2026. doi: 10.5281/zenodo.24989737'),
    'paste.line': '{name} (n␣=␣{n:int}, A␣=␣{a:int}, M␣=␣{m:int}): {phrase}.',
    'paste.line.refused': '{name}: not analysed (refused).',
    'paste.line.no_decision': ('{name} (n␣=␣{n:int}, A␣=␣{a:int}, M␣=␣{m:int}): {q} no decision (independence not '
                               'declared); {sample_text} is not a result for the population.'),
    'paste.sample': 'sample value {sample}␣{unit}',
    'paste.sample.none': 'a sample value cannot be given',
    'phrase.within': '{q} {report_as}',
    'phrase.above': '{q} {report_as}',
    'phrase.too_few': '{q} not determined (too few isolates, {need} needed{sample})',
    'phrase.need': '{n:int}',
    'phrase.need.more': 'more than {n:int}',
    'phrase.too_few.sample': '; sample value {sample}␣{unit}',
    'phrase.above_u': '{q} not determined ({a:int} of {n:int} readings above {u})',
    'phrase.unclear': '{q} not determined until the {m:int} unclear readings are resolved',
    'paste.none': 'None: no group was analysed.',
    # 6 record
    'record.grouping': 'Groups: species, drug and panel{by}; {unit}.',
    'record.grouping.request': 'Groups: one group, given as counts in the request.',
    'record.grouping.by': ', split by {names}',
    'record.unit.yes': 'each isolate counted once by column {name}',
    'record.unit.no': 'no isolate column chosen, so repeated isolates were not checked',
    'record.unit.swin': 'each isolate counted once by its accession, the latest test kept',
    'record.declared_unused': 'Declared but not in the readings: {pairs}.',
    'record.pair': '{drug} on panel {panel}',
    'record.pair.nopanel': '{drug} without a panel name',
    'record.date': 'Date: {date}',
    # words
    'isolate.one': 'isolate',
    'isolate.many': 'isolates',
    'row.one': 'row',
    'row.many': 'rows',
    'group.one': 'group',
    'group.many': 'groups',
    'is.one': 'is',
    'is.many': 'are',
    'was.one': 'was',
    'was.many': 'were',
    'pair.one': 'pair',
    'pair.many': 'pairs',
    'test.one': 'test',
    'test.many': 'tests',
    'join.and': ' and ',
    'join.comma': ', ',
    'join.or': ' or ',
    'join.semicolon': '; ',
    'join.space': ' ',
    'list.more': '{list} and {k:int} more',
    # workbook cells
    'sheet.refused': 'refused',
    'sheet.not_analysed': 'not analysed',
    'sheet.lowest_note': ('In each row, the first count is the number of isolates at or below the lowest concentration '
                          'tested for that group (for example ≤{low}␣mg/L for {drug}). Above U (A) counts the readings '
                          'above the highest.'),
    'sheet.lowest_note.none': ('In each row, the first count is the number of isolates at or below the lowest '
                               'concentration tested for that group. Above U (A) counts the readings above the highest.'),
    'sheet.yes': 'yes',
    'sheet.no': 'no',
}

#: The terms of section 4, in this order: [term, text]. "design effect" appears only with a design effect above 1.
TERMS = [
    ['U', ('The highest tested concentration: the top well of the panel for the drug, from the panel declaration (the '
           'plate layout). Panel-MIC never takes U from the readings: a drug can have no reading near the top of its '
           'panel.')],
    ['n', 'Isolates with a reading, each isolate counted once. Rows without a reading are not counted.'],
    ['A', 'Readings above U: growth in every well, recorded as >U (for example >32).'],
    ['M', ('Readings unclear at U, which may lie on either side of it: growth in the top well with a skipped well below '
           'it, trailing or hazy growth at U, readers or methods that disagree, or a result recorded as ≥U or as above '
           'a concentration lower than U. After a re-read or retest, replace the old reading in its row; do not add a '
           'row (the first row of an isolate is the one counted).')],
    ['missing readings', ('Rows with no reading: an empty cell, NA, NT, not tested and similar, and in a Sensititre '
                          'export also "=  -" and NOMIC. They are not counted in n. Where a group has such rows, the '
                          'report checks whether reading them could change a decision by counting them as readings '
                          'unclear at U, the least favourable case for both decisions.')],
    ['population', ('All isolates of this species from the source, region and period that the sample stands for (for '
                    'example all Salmonella from broiler flocks of the country in 2026), not only the isolates '
                    'tested.')],
    ['within the panel', ('The population percentile lies at or below U, so the panel can locate it: report the '
                          'sample value with its {level} interval, not U, the top of the panel (at the confidence '
                          'level in Settings).')],
    ['above the panel', ('The population percentile lies above U: report >U. A panel reaching higher gives a value '
                         'only if enough of the readings above U read at or below its top (at the confidence level in '
                         'Settings).')],
    ['unresolved: too few isolates', ('Too few isolates to place the percentile within the panel, whatever they read: '
                                      'even with no reading above U, the share of the population above U could still '
                                      'be more than {share} for {lead}. Within the panel needs at least {minimums} at '
                                      '{level} confidence{design}. Report not determined; more isolates, or a larger '
                                      'group such as several years together, can resolve it, a wider panel cannot.')],
    ['unresolved: readings above U', ('Too many readings above or unclear at U for within the panel, too few above U '
                                      'for above it. Report not determined. More isolates or a panel that reaches '
                                      'higher can resolve it; with unclear readings, re-read or retest those isolates '
                                      'first.')],
    ['sample value', ('The percentile of the isolates tested: for MIC90 the lowest concentration at or below which at '
                      'least 90% of the readings lie. It describes the isolates tested; it stands for the population '
                      'only when the percentile is within the panel.')],
    ['{level} interval', ('The concentrations at which the population percentile can lie, given the readings '
                          '(distribution-free, two-sided). It ends at or below U exactly when the decision is within '
                          'the panel, starts above U when it is above the panel, and crosses U when it is unresolved. '
                          'An open end means the readings set no limit on that side.')],
    ['check', ('The counts of the counting rule for this number of isolates, at the confidence level and design '
               'effect in Settings: the percentile is within the panel if A + M is at most the first count, and '
               'above the panel if A reaches the second. Table 2 of the article lists them for its confidence level '
               'and a design effect of 1; with a design effect above 1 they are the counts for clustered isolates.')],
    ['design effect', ('D greater than 1 for isolates clustered by farm, flock or region: n and A + M are divided by D '
                       'for within the panel, and n and A by 1 + 1.2 (D - 1) for above it, so clustering can only make '
                       'a decision unresolved. Numbers of isolates in a next step are isolates to test. The article '
                       'calls the design effect at which a decision would change the critical design effect; running '
                       'again with a larger D shows where that is.')],
    ['independence', ('The decisions assume independent isolates that represent the population described: one '
                      'isolate per animal, flock or batch, sampled as planned. Panel-MIC cannot check this and relies '
                      'on the declaration.')],
]

#: Terms shown only when the design effect is above 1.
TERMS_WITH_DESIGN_EFFECT = ['design effect']
#: Terms shown only when at least one group of the report has a line about its missing readings.
TERMS_WITH_MISSING = ['missing readings']

#: The legend of the figures: [glyph, text], in this order; 'pooled' only when a figure has readings given as a range.
FIGURE_KEY = [
    ['open', 'Isolates inhibited at this concentration; the lowest column holds the readings at or below it.'],
    ['u', 'U, the highest tested concentration: the top of the panel.'],
    ['boxes', 'Interval of each percentile: within the panel, above it, unresolved.'],
    ['dark', 'A: readings above U (growth in every well), on the >U column.'],
    ['hatch', 'M: unclear readings at U, which may lie on either side of U.'],
    ['pooled', 'Readings given only as a range: one dashed box over the concentrations they may lie at.'],
    ['sample', 'Sample value of the isolates tested (triangle, as in Fig 1 of reference [1]).'],
    ['arrow', 'The interval reaches the end of the panel, or has no limit on that side.'],
]

#: Geometry of the figures (integer CSS pixels), their text sizes, line widths and fills. The fill of a decision is the
#: Fig 2 fill of the article; text is always black.
FIGURE = {
    'S': 36, 'S2': 22, 'AVAIL': 458, 'LEFT': 60, 'TOP': 40, 'H': 88, 'GUTTER': 12, 'BAR_INSET': 7, 'PITCH': 22,
    'BOX_H': 10, 'ARROW': 8, 'TRI_W': 5, 'TRI_H': 8, 'STRIP_GAP': 26, 'EMPTY_BOTTOM': 24, 'LABEL_GAP': 6,
    'COUNT_ROW': 9, 'U_LABEL_Y': 13, 'U_LINE_TOP': 18, 'AXIS_LABEL_DY': 15, 'TICK': 4, 'TICK_LABEL_DX': 7,
    'MAX_STEPS': 5, 'POOLED_INSET': 2, 'POOLED_TEXT_MIN': 90, 'X02': 10, 'OV_H': 32, 'OV_BOX_Y': 4, 'OV_LINE_Y': 9,
    'OV_TICK': 4, 'OV_LABEL_Y': 30, 'OV_GUTTER': 12,
    'font': 'Arial, Helvetica, sans-serif', 'size': '10.5', 'size_small': '10', 'size_overview': '9.5',
    'fill': {'within': '#d2d8e3', 'above': '#e2e2e2', 'too_few': '#ffffff', 'above_u': '#ffffff',
             'unclear': '#ffffff'},
    'dark': '#404040',
}

#: Element templates of the figures. Attribute order is fixed here, so Python and the page write the same bytes.
SVG_TEMPLATES = {
    'open': ('<svg class="{cls}" width="{w:i}" height="{h:i}" viewBox="0 0 {w:i} {h:i}" role="img" '
             'aria-label="{label:html}" font-family="{font}" fill="#000">'),
    'close': '</svg>',
    'text': '<text x="{x:i}" y="{y:i}" font-size="{size}" text-anchor="{anchor}">{text:html}</text>',
    'rect': ('<rect x="{x:i}" y="{y:i}" width="{w:i}" height="{h:i}" fill="{fill}" stroke="#000" '
             'stroke-width="1"/>'),
    'rect.pooled': ('<rect x="{x:i}" y="{y:i}" width="{w:i}" height="{h:i}" fill="#fff" stroke="#000" '
                    'stroke-width="1" stroke-dasharray="3 2"/>'),
    'line': '<line x1="{x1:i}" y1="{y1:i}" x2="{x2:i}" y2="{y2:i}" stroke="#000" stroke-width="{sw}"/>',
    'line.u': ('<line x1="{x1:i}" y1="{y1:i}" x2="{x2:i}" y2="{y2:i}" stroke="#000" stroke-width="1.2" '
               'stroke-dasharray="4 3"/>'),
    'triangle': '<path d="M{x1:i} {y1:i}L{x2:i} {y2:i}L{x3:i} {y3:i}Z" fill="#000"/>',
    'hatch': ('<svg width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false"><defs>'
              '<pattern id="pm-hatch" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
              '<rect width="5" height="5" fill="#fff"/><line x1="0" y1="0" x2="0" y2="5" stroke="#000" '
              'stroke-width="1.4"/></pattern></defs></svg>'),
    'key.open': ('<svg width="22" height="16" viewBox="0 0 22 16" aria-hidden="true"><rect x="5" y="2" width="12" '
                 'height="13" fill="#fff" stroke="#000" stroke-width="1"/></svg>'),
    'key.u': ('<svg width="22" height="16" viewBox="0 0 22 16" aria-hidden="true"><line x1="11" y1="0" x2="11" y2="16" '
              'stroke="#000" stroke-width="1.2" stroke-dasharray="4 3"/></svg>'),
    'key.boxes': ('<svg width="58" height="16" viewBox="0 0 58 16" aria-hidden="true"><rect x="1" y="3" width="16" '
                  'height="10" fill="#d2d8e3" stroke="#000" stroke-width="1"/><rect x="21" y="3" width="16" '
                  'height="10" fill="#e2e2e2" stroke="#000" stroke-width="1"/><rect x="41" y="3" width="16" '
                  'height="10" fill="#fff" stroke="#000" stroke-width="1"/></svg>'),
    'key.dark': ('<svg width="22" height="16" viewBox="0 0 22 16" aria-hidden="true"><rect x="5" y="2" width="12" '
                 'height="13" fill="#404040" stroke="#000" stroke-width="1"/></svg>'),
    'key.hatch': ('<svg width="22" height="16" viewBox="0 0 22 16" aria-hidden="true"><rect x="5" y="2" width="12" '
                  'height="13" fill="url(#pm-hatch)" stroke="#000" stroke-width="1"/></svg>'),
    'key.pooled': ('<svg width="22" height="16" viewBox="0 0 22 16" aria-hidden="true"><rect x="2" y="2" width="18" '
                   'height="13" fill="#fff" stroke="#000" stroke-width="1" stroke-dasharray="3 2"/></svg>'),
    'key.sample': ('<svg width="22" height="16" viewBox="0 0 22 16" aria-hidden="true"><rect x="2" y="2" width="18" '
                   'height="7" fill="#fff" stroke="#000" stroke-width="1"/><path d="M6 15L16 15L11 9Z" '
                   'fill="#000"/></svg>'),
    'key.arrow': ('<svg width="22" height="16" viewBox="0 0 22 16" aria-hidden="true"><rect x="2" y="3" width="10" '
                  'height="10" fill="#fff" stroke="#000" stroke-width="1"/><path d="M12 3L20 8L12 13Z" '
                  'fill="#000"/></svg>'),
}

# ---------------------------------------------------------------- output files

#: The CSS of the report, used by the --report file and by the calculator page. On a screen narrower than the report
#: (190 mm with its margins) each table scrolls sideways in its own box, so the page itself never does. The rules
#: under @media print set the A4 layout: page 1 holds the header, the summary, the MIC90 table, the overview and the
#: work list (set in two columns); in each group the heading, the group sentences and "What not to conclude" stand
#: beside the figure and the percentile table follows at full width, so a page breaks only between a group's figure
#: and its table or between table rows; each term of section 4 runs into its text. Every item of a group's grid is
#: aligned at the start of its grid area: Chrome does not lengthen a stretched grid item when a row or block that may
#: not be split moves to the next page, so the content after a group (the next group, or section 3) was printed over
#: the last lines of its table.
CSS = """.pm-report{font-family:Arial,"Liberation Sans",Helvetica,sans-serif;color:#000;background:#fff;font-size:9pt;line-height:1.35;max-width:178mm;margin:0 auto;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.pm-report *{color:#000;box-sizing:border-box}
.pm-report h1{font-size:18pt;line-height:1.15;margin:0;font-weight:bold}
.pm-report h2{font-size:12.5pt;line-height:1.2;margin:5mm 0 1.8mm;padding:0 0 1.2mm;border:0;border-bottom:0.8pt solid #000;break-after:avoid}
.pm-report h3{font-size:10pt;line-height:1.25;margin:3.2mm 0 1mm;padding:0;border:0;break-after:avoid}
.pm-report h4{font-size:9.5pt;line-height:1.25;margin:2.4mm 0 0.8mm;padding:0;border:0;break-after:avoid}
.pm-report p{margin:1mm 0}
.pm-report i{font-style:italic}
.pm-titlerow{display:flex;justify-content:space-between;align-items:baseline;gap:6mm}
.pm-date{text-align:right;margin:0;font-size:9.5pt;line-height:1.35}
.pm-sub{font-size:10pt;margin:1.2mm 0 2.4mm}
table.pm-meta{border-collapse:collapse;margin:0 0 1mm;font-size:8.5pt}
table.pm-meta th{text-align:left;font-weight:bold;padding:0.25mm 5mm 0.25mm 0;vertical-align:top;white-space:nowrap}
table.pm-meta td{padding:0.25mm 0;vertical-align:top;overflow-wrap:anywhere}
.pm-sentence{font-size:10pt;margin:0 0 1mm}
table.pm-t{border-collapse:collapse;width:100%;font-size:8.5pt;margin:1.2mm 0 1mm}
table.pm-t th{text-align:left;vertical-align:bottom;font-weight:bold;border-top:1pt solid #000;border-bottom:0.6pt solid #000;padding:0.9mm 1.4mm;line-height:1.2}
table.pm-t td{vertical-align:top;padding:0.8mm 1.4mm;border-bottom:0.4pt solid #8c8c8c;line-height:1.28}
table.pm-t tbody tr:last-child td{border-bottom:1pt solid #000}
table.pm-t .num{text-align:right;white-space:nowrap}
table.pm-t th.numh{text-align:right;vertical-align:bottom}
table.pm-t td p{margin:0 0 0.6mm}
table.pm-t td p:last-child{margin-bottom:0}
.pm-report tr{break-inside:avoid}
.pm-val{font-weight:bold}
.pm-small{font-size:8.5pt}
table.pm-lead{table-layout:fixed}
col.pm-l-num{width:6mm}
col.pm-l-group{width:41mm}
col.pm-l-tested{width:19mm}
col.pm-l-n{width:10mm}
col.pm-l-a{width:9mm}
col.pm-l-m{width:9mm}
col.pm-l-value{width:28mm}
col.pm-l-interval{width:21mm}
table.pm-lead tbody{break-inside:avoid}
table.pm-lead tr.pm-has-next td{border-bottom:0}
table.pm-lead tr.pm-next td{padding-top:0;font-size:8pt}
table.pm-lead tbody tr:last-child td{border-bottom:0.4pt solid #8c8c8c}
table.pm-lead tbody:last-child tr:last-child td{border-bottom:1pt solid #000}
.pm-nw{white-space:nowrap}
.pm-sw{display:inline-block;width:5mm;height:2.2mm;border:0.6pt solid #000;vertical-align:0.2mm;margin-right:1.4mm}
.pm-sw-within{background:#d2d8e3}
.pm-sw-above{background:#e2e2e2}
.pm-sw-unresolved{background:#fff;border-width:0.9pt}
.pm-cap{font-size:8pt;line-height:1.3;margin:0.8mm 0 1.6mm}
table.pm-ov{border-collapse:collapse;width:100%;font-size:9pt;margin:1.5mm 0 1mm}
table.pm-ov th{text-align:left;vertical-align:bottom;font-weight:bold;border-top:1pt solid #000;border-bottom:0.6pt solid #000;padding:1.2mm 1.6mm}
table.pm-ov td{vertical-align:middle;padding:0.6mm 1.6mm;border-bottom:0.4pt solid #8c8c8c}
table.pm-ov tbody tr:last-child td{border-bottom:1pt solid #000}
table.pm-ov td.pm-strip{padding:0 1.6mm;line-height:0}
table.pm-ov svg{display:block}
.pm-work{margin:2mm 0;break-inside:avoid}
.pm-work ul{margin:0.6mm 0 1.6mm;padding-left:4.2mm}
.pm-work li{margin:0.4mm 0}
.pm-dont{border-left:1.5pt solid #000;padding:0.4mm 0 0.6mm 3.5mm;margin:2.4mm 0 1mm;break-inside:avoid}
.pm-dont p{margin:0 0 0.8mm;font-weight:bold}
.pm-dont ul{margin:0;padding-left:4.2mm}
.pm-dont li{margin:0.4mm 0}
.pm-key{display:grid;grid-template-columns:1fr;gap:0.6mm;font-size:8pt;line-height:1.28;margin:1.5mm 0 2mm}
.pm-key div{display:flex;align-items:center;gap:2.4mm}
.pm-key svg{flex:none}
.pm-group{border-top:0.8pt solid #000;padding-top:2mm;margin-top:3.5mm}
.pm-group h3{margin:0 0 1.4mm;font-size:11pt}
.pm-gtop{display:grid;grid-template-columns:auto 1fr;gap:2mm 5mm;align-items:start;break-inside:avoid;break-after:avoid}
.pm-gtop p{margin:0 0 1mm}
.pm-fig{display:block;max-width:100%;height:auto;margin:0}
.pm-figcap{font-size:8pt;line-height:1.3}
table.pm-pct{table-layout:fixed}
table.pm-pct tbody{break-inside:avoid}
table.pm-pct tr.pm-has-next td{border-bottom:0}
table.pm-pct tr.pm-next td{padding-top:0}
table.pm-pct tbody tr:last-child td{border-bottom:0.4pt solid #8c8c8c}
table.pm-pct tbody:last-child tr:last-child td{border-bottom:1pt solid #000}
table.pm-pct td:first-child{font-weight:bold}
col.pm-c-q{width:16mm}
col.pm-c-r{width:44mm}
col.pm-c-n{width:52mm}
.pm-full{border-left:1.2pt solid #000;padding-left:2mm;margin-top:1.4mm}
.pm-msg{margin:1mm 0 1mm 5mm}
dl.pm-terms{display:grid;grid-template-columns:38mm 1fr;gap:1mm 4mm;margin:1.6mm 0;font-size:8pt;line-height:1.3}
dl.pm-terms dt{font-weight:bold}
dl.pm-terms dd{margin:0}
.pm-paste{border:0.75pt solid #000;padding:2mm 3mm;margin:1.6mm 0;font-size:8.5pt}
.pm-paste p{margin:0.7mm 0}
.pm-paste .pm-label{font-weight:bold;margin-top:2mm}
.pm-paste .pm-label:first-child{margin-top:0}
.pm-rec p{margin:0.7mm 0}
.pm-hash{font-size:8.5pt;overflow-wrap:anywhere}
.pm-note{margin-top:5mm;padding-top:1.6mm;border-top:0.6pt solid #000}
@media screen and (max-width:190mm){table.pm-t,table.pm-ov{display:block;overflow-x:auto}}
@page{size:A4;margin:9mm 12mm 11mm;@bottom-left{content:"Panel-MIC report";font-family:Arial,"Liberation Sans",Helvetica,sans-serif;font-size:8pt;color:#000}@bottom-right{content:"Page " counter(page) " of " counter(pages);font-family:Arial,"Liberation Sans",Helvetica,sans-serif;font-size:8pt;color:#000}}
@media print{
.pm-report{max-width:none;font-size:8.5pt;line-height:1.25}
table.pm-t th.numh{white-space:nowrap}
.pm-report h1{font-size:15pt}
.pm-report h2{font-size:11pt;margin:2mm 0 0.8mm;padding:0 0 0.5mm}
.pm-report h3{font-size:9.5pt;margin:1.2mm 0 0.4mm}
.pm-report h4{font-size:8.5pt;margin:0.8mm 0 0.2mm}
.pm-report p{margin:0.5mm 0}
.pm-date{font-size:8.5pt}
.pm-sub{font-size:9pt;margin:0.5mm 0 1mm}
table.pm-meta{font-size:8pt}
table.pm-meta th,table.pm-meta td{padding-top:0.1mm;padding-bottom:0.1mm;line-height:1.12}
table.pm-meta tr:nth-child(-n+2) br{display:none}
.pm-hash{font-size:7.5pt}
table.pm-meta tr:nth-child(-n+2) .pm-hash{margin-left:3mm}
.pm-sentence{font-size:9pt}
.pm-small{font-size:7.5pt}
table.pm-t{font-size:8pt;margin:0.8mm 0 0.6mm}
table.pm-t th{padding:0.4mm 1.1mm;line-height:1.15}
table.pm-t td{padding:0.3mm 1.1mm;line-height:1.12}
table.pm-t td p{margin:0 0 0.4mm}
col.pm-l-group{width:40mm}
col.pm-l-tested{width:20mm}
col.pm-l-n{width:9mm}
col.pm-l-a{width:8mm}
col.pm-l-m{width:8mm}
col.pm-l-value{width:37mm}
col.pm-l-interval{width:21mm}
table.pm-lead tr.pm-next td{font-size:7.5pt}
.pm-cap{font-size:7.5pt;line-height:1.12;margin:0.4mm 0 0.8mm}
table.pm-ov{font-size:8pt;margin:0.8mm 0 0.6mm}
table.pm-ov th{padding:0.5mm 1.1mm}
table.pm-ov td{padding:0.2mm 1.1mm;line-height:1.15}
.pm-ovfig{zoom:.9}
.pm-work{margin:1mm 0;font-size:8pt;line-height:1.12;columns:2;column-gap:6mm}
.pm-work>h3{column-span:all}
.pm-work ul{margin:0.2mm 0 0.6mm}
.pm-work li{margin:0 0 0.2mm;break-inside:avoid}
.pm-report section>p:has(+.pm-key){break-after:avoid}
.pm-key{grid-template-columns:1fr 1fr;gap:0.2mm 4mm;font-size:7.5pt;line-height:1.15;margin:0.6mm 0 1mm;break-inside:avoid}
.pm-key svg{zoom:.75}
.pm-group{display:grid;grid-template-columns:1fr auto;grid-template-rows:auto auto 1fr auto;column-gap:5mm;margin-top:1.2mm;padding-top:0.8mm}
.pm-group>h3{grid-column:1;grid-row:1;font-size:9.5pt;margin:0 0 0.6mm}
.pm-group>p{grid-column:1/-1}
.pm-gtop{display:contents}
.pm-fig{zoom:.8;grid-column:2;grid-row:1/span 3;break-inside:avoid}
.pm-gtop>div{grid-column:1;grid-row:2}
.pm-gtop p{margin:0 0 0.6mm}
.pm-group>.pm-dont{grid-column:1;grid-row:3;align-self:start;margin:0.8mm 0 0}
.pm-group>table.pm-pct{grid-column:1/-1;grid-row:4}
.pm-group>*,.pm-gtop>*{align-self:start}
table.pm-pct{font-size:7.5pt}
table.pm-pct td{line-height:1.1;padding-top:0.35mm;padding-bottom:0.35mm}
col.pm-c-q{width:14mm}
col.pm-c-r{width:40mm}
col.pm-c-n{width:46mm}
.pm-full{margin-top:0.6mm}
.pm-dont li{margin:0.1mm 0}
.pm-msg{margin:0.4mm 0 0.4mm 4mm}
dl.pm-terms{display:block;font-size:7.5pt;line-height:1.12;margin:1mm 0}
dl.pm-terms dt{float:left;clear:left;margin-right:2mm}
dl.pm-terms dd{margin:0 0 0.2mm}
.pm-paste{font-size:7.5pt;padding:1mm 2mm;line-height:1.12;margin:1mm 0}
.pm-paste p{margin:0.15mm 0}
.pm-paste .pm-label{margin-top:0.8mm}
.pm-rec p{margin:0.3mm 0}
.pm-note{margin-top:1mm;padding-top:0.6mm}
}
"""
CSP = ("default-src 'none'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; form-action 'none'; "
       "base-uri 'none'")
#: The report file: DOCUMENT_HEAD filled with the title and the CSS, the fragment, DOCUMENT_TAIL.
DOCUMENT_HEAD = ('<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
                 '<meta http-equiv="Content-Security-Policy" content="' + CSP + '">\n'
                 '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
                 '<title>{title:html}</title>\n<style>\nbody{{margin:0;background:#fff}}\n'
                 '@media screen{{body{{padding:12mm 6mm}}}}\n{css}</style>\n</head>\n<body>\n')
DOCUMENT_TAIL = '</body>\n</html>\n'

#: The sheets of the results workbook, in order.
SHEET_NAMES = ['Report', 'Distributions', 'Results', 'Problems', 'About']
#: Headers of the workbook's sheets; '{by}' stands for the names of the grouping columns, in order, and '{tested}' for
#: one column per tested concentration of the run.
XLSX_COLUMNS = {
    'report': ['#', 'Species', 'Drug', 'Panel', '{by}', 'n', 'A', 'M', 'Tested (mg/L)', 'U (mg/L)', 'Percentile',
               'Value to report (mg/L)', '{level} interval (mg/L)', 'Decision', 'Next step',
               'Report as (wording of Table 4)', 'Next step (wording of Table 4)', 'Line for a report', 'Missing readings'],
    'report_widths': [5, 18, 12, 12, '{by}', 7, 7, 7, 22, 9, 11, 16, 16, 30, 60, 50, 80, 60, 60],
    'distributions': ['#', 'Species', 'Drug', 'Panel', '{by}', 'n', 'U (mg/L)', '{tested}', 'Above U (A)',
                      'Unclear at U (M)', 'Given only as a range'],
    'problems': ['#', 'Species', 'Drug', 'Panel', '{by}', 'Row', 'Column', 'Reading', 'What to do', 'Code'],
    'problems_widths': [5, 18, 12, 12, '{by}', 7, 16, 16, 90, 30],
    'about_rows': ['Report', 'Date', 'Readings file', 'SHA-256', 'Panel file', 'SHA-256', 'Confidence',
                   'Design effect', 'Percentiles', 'Independence', 'Groups', 'Refused', 'To reproduce'],
    'about_methods': 'Methods',
    'about_terms': 'Terms',
    'about_decisions': 'Decisions',
    'about_note': 'Note',
}

#: The example files of ``panel-mic examples FOLDER`` (package data under panel_mic/examples/), and the first command to
#: try, printed on standard error after copying.
EXAMPLE_FILES = ['README.md', 'lab/narms_batch_demo.csv', 'lab/narms_batch_demo_panels.json',
                 'lab/narms_batch_demo_panels.csv', 'lab/narms_excel_export.csv', 'lab/ambiguous_readings.csv',
                 'lab/ambiguous_panels.json', 'lab/ambiguous_panels.csv', 'lab/wide_readings.csv',
                 'json/table4_within_spain_2016_STR.json', 'json/table4_above_spain_2016_NAL.json',
                 'json/table4_readings_above_U_spain_2016_CIP.json', 'json/table4_too_few_narms_2007_CHL.json',
                 'json/table4_unclear_cryptic_ETH.json', 'json/certify_bdq.json', 'json/campylobacter_tet_narms.json']
#: The example of the page ("Try the example") and its panel declaration.
PAGE_EXAMPLE = {'readings': 'lab/narms_excel_export.csv', 'panels': 'lab/narms_batch_demo_panels.json'}

# ---------------------------------------------------------------- the command line

#: The text of panel-mic --help (fixed; at most 78 columns).
HELP = """usage: panel-mic analyse READINGS --panels PANELS [--independent-isolates]
                         [options]
       panel-mic analyse REQUEST.json [options]
       panel-mic template READINGS [--output PANELS]
       panel-mic certify REQUEST.json
       panel-mic examples FOLDER
       panel-mic selftest [--output FILE]

Decides whether MIC90, P95 and P99 lie within the dilution panel, above it, or
are unresolved, from the counts at the highest tested concentration U of each
panel, and says what would resolve an unresolved result.

commands:
  analyse, analyze      analyse a table of MIC readings, or the counts of a
                        JSON request
  template              write a panel table to fill in: one row per panel and
                        drug of the readings, the concentrations left empty
  certify               exact limits for one percentile of a JSON request
  examples FOLDER       copy the example files into FOLDER to try the commands
  selftest              compare this installation with reference values made
                        outside Panel-MIC and write a dated record

readings:
  READINGS              a table of MIC readings (.csv, .tsv, .txt or .xlsx):
                        one row per isolate and drug, or one column per drug
                        with --wide
  --panels FILE         the concentrations each panel tested for each drug, in
                        mg/L, from the plate layout: a table (.csv, .tsv,
                        .txt, .xlsx; see template) or a JSON file
  --panel-name NAME     all rows were tested on panel NAME (a table without a
                        panel column); also for template
  --column ROLE=NAME    the column of a role whose name is not recognised;
                        ROLE is species, drug, panel or mic
  --mic-column NAME     the column of readings (the same as --column mic=NAME)
  --ignore-column NAME  a column that takes no role; repeat for several
  --wide                one row per isolate and one column per drug
  --drug-column NAME    with --wide: a column of readings of one drug; repeat
                        for each drug
  --isolate-column NAME
                        the column that names each isolate (or animal, flock,
                        batch): only its first row in each group is counted
                        (--unit-column is the same option)
  --by NAME             split the groups further, for example by source or
                        year; repeat for several columns
  --sheet NAME          the sheet of an .xlsx file (default: the first sheet)

decision:
  --independent-isolates, --iid
                        declare that the isolates are independent and
                        represent the population (one per animal, flock or
                        batch); without it there is no decision. Panel-MIC
                        cannot check this
  --percentile P        MIC90, P95, P99, 90, 90% or 0.9; repeat for several
                        (default: MIC90, P95 and P99)
  --confidence C        two-sided confidence: 95 (default) or 90, also written
                        95%, 90%, 0.95 or 0.9
  --design-effect D     1 to 100 for isolates clustered by farm, flock or
                        region (default 1): n and A + M are divided by D for
                        within the panel, n and A by 1 + 1.2 (D - 1) for above

output (Panel-MIC never overwrites a file):
  --report FILE.html    a printable report (A4, one self-contained file)
  --open                open the report in the web browser when it is written
  --table FILE          the results, one row per group and percentile: .xlsx
                        (a workbook with a Report sheet), .csv, or .tsv (as in
                        version 3.0.0)
  --output FILE         write the text report (or the JSON) to FILE instead of
                        the screen; with template, the panel table (.csv, .tsv
                        or .xlsx). On Windows save text with --output
                        report.txt rather than with >
  --json                the results as JSON instead of the text report
  --text                the text report (default)
  --version             show the version of Panel-MIC
  -h, --help            show this help

examples:
  panel-mic examples try
      copies the example files into the folder try
  panel-mic template readings.csv --output panels.xlsx
      writes panels.xlsx with the panels and drugs of readings.csv; fill in
      the tested concentrations from the plate layout
  panel-mic analyse readings.csv --panels panels.xlsx --independent-isolates
      the report on the screen; add --independent-isolates only if the
      isolates are independent and representative
  panel-mic analyse readings.csv --panels panels.xlsx --report report.html
            --open --table results.xlsx
      also a printable report, opened in the browser, and an Excel workbook
  panel-mic analyse readings.csv --panels panels.xlsx --percentile MIC90
            --by year --output report.txt
      MIC90 only, each year separately, the report saved as report.txt
  panel-mic analyse table4_within_spain_2016_STR.json
      the counts of a JSON request (Table 4 of the article)

U, the highest tested concentration, comes only from --panels, never from the
readings. Guide: https://github.com/maciejkochanowski/panel-mic, docs/GUIDE.md
"""

#: The long options of version 3.0.0; an abbreviation of one of them is refused with ``argument.abbrev``.
OPTIONS_3_0_0 = ['--version', '--output', '--json', '--text', '--iid', '--percentile', '--design-effect', '--panels',
                 '--wide', '--drug-column', '--unit-column', '--by', '--sheet', '--table']

#: An example value of each option that needs one (for ``argument.value``).
OPTION_EXAMPLES = {'--output': '--output report.txt', '--percentile': '--percentile MIC90',
                   '--confidence': '--confidence 95', '--design-effect': '--design-effect 1.65',
                   '--panels': '--panels panels.xlsx', '--panel-name': '--panel-name CMV4AGNF',
                   '--column': '--column drug=Antibiotic', '--mic-column': '--mic-column "MIC (mg/L)"',
                   '--ignore-column': '--ignore-column Programme', '--drug-column': '--drug-column TET',
                   '--unit-column': '--unit-column isolate', '--isolate-column': '--isolate-column isolate',
                   '--by': '--by year', '--sheet': '--sheet Sheet1', '--table': '--table results.xlsx',
                   '--report': '--report report.html'}

#: Messages of the command line: one line on standard error after "Panel-MIC: ", exit status 2.
CLI_MESSAGES = {
    'prefix': 'Panel-MIC: {message}',
    'argument.abbrev': ('{token} is not an option. Abbreviations are not accepted; did you mean {candidates}? Write '
                        'the full option name.'),
    'argument.unknown': 'unknown option {option}. Run panel-mic --help for the options and examples.',
    'argument.extra': '{text} was not expected here. Run panel-mic --help for the options and examples.',
    'argument.missing': ('give the file to analyse, for example: panel-mic analyse readings.csv --panels panels.csv '
                         '--independent-isolates'),
    'argument.value': '{option} needs a value, for example {example}.',
    'argument.flag': '{option} takes no value.',
    'argument.command': ('{text} is not a command. Write analyse (or analyze), template, certify, examples or '
                         'selftest, for example: panel-mic analyse readings.csv --panels panels.csv'),
    'argument.other': '{option}: {message}',
    'percentile.format': ('--percentile "{text}" was not recognised. Write MIC90, P95 or P99, a percentage such as 90 '
                          'or 90%, or a fraction such as 0.9.'),
    'percentile.range': ('--percentile "{text}" is outside 0 to 100 percent. Write MIC90, P95 or P99, a percentage '
                         'such as 90 or 90%, or a fraction such as 0.9.'),
    'percentile.twice': '--percentile gives {name} twice. Give each percentile once.',
    'confidence': '--confidence "{text}" was not recognised. Write 95 or 90 (two-sided, in percent).',
    'design_effect.format': '--design-effect "{text}" is not a number. Give the design effect, 1 for independent isolates.',
    'json_text': 'give --json or --text, not both.',
    'output.exists': ('{option} {file} already exists, and Panel-MIC never overwrites a file. Choose a new name or '
                      'move the old file.'),
    'output.input': '{option} {file} is also an input file. Choose a new name for the output.',
    'output.same': '{option} and {other} both name {file}. Give each output its own name.',
    'output.folder': 'the folder of {option} {file} does not exist. Create it or choose another folder.',
    'output.write': 'cannot write {file} ({reason}); no output file was created.',
    'report.extension': '--report writes a web page; give the file the extension .html (not {extension}).',
    'table.extension': '{option} cannot write {extension} files. Use .xlsx for a workbook, .csv or .tsv for text.',
    'table.json': ('--table needs a table of readings as input; {file} is read as a JSON request. Use --report for a '
                   'printable report of a request.'),
    'open.report': '--open opens the report; add --report FILE.html.',
    'json.option': '{option} needs a table of readings as input; {file} is read as a JSON request.',
    'panels.missing': ('{file} is a table of readings, so --panels is needed: the file with the concentrations tested '
                       'on each panel. "panel-mic template {file} --output panels.xlsx" writes a table to fill in.'),
    'template.option': '{option} does not apply to template, which only lists the panels and drugs of the readings.',
    'template.input': 'template needs a table of readings (.csv, .tsv, .txt or .xlsx); {file} is not one.',
    'examples.option': '{option} does not apply to examples, which only copies the example files.',
    'examples.parent': 'the folder that would hold {folder} does not exist. Create it or choose another folder.',
    'examples.exists': '{file} already exists, and Panel-MIC never overwrites a file; nothing was copied.',
    'examples.not_folder': '{folder} is a file, not a folder. Choose a folder for the examples.',
    'selftest.input': 'selftest takes no file ({text}). Run panel-mic selftest, or panel-mic selftest --output FILE.',
    'selftest.option': ('{option} does not apply to selftest. Run panel-mic selftest, or panel-mic selftest --output '
                        'FILE.'),
    'selftest.exists': ('{file} already exists, and Panel-MIC never overwrites a file. Move the old record, or name '
                        'another file with --output FILE.'),
    'table.input': 'table input is for analyse; for certify give a JSON request.',
    'report.analyse': '--report is for analyse.',
    'request.conflict': '{file}: {message}',
    'date': ('the environment variable SOURCE_DATE_EPOCH is "{epoch}", not a date as seconds since 1970-01-01; '
             'correct it or remove it.'),
}

#: Lines on standard error after a run (never part of the report), in the order: files written, recap, hints.
STDERR = {
    'wrote': 'Panel-MIC: wrote {file}',
    'recap': 'Panel-MIC: {groups:int} {group_w} analysed, none refused. {lead}: {counts}.',
    'recap.request': 'Panel-MIC: {lead} {decision}.',
    'recap.counts': '{count:int} {words}',
    'recap.kind.within': 'within the panel',
    'recap.kind.above': 'above the panel',
    'recap.kind.too_few': 'unresolved (too few isolates)',
    'recap.kind.above_u': 'unresolved (readings above U)',
    'recap.kind.unclear': 'unresolved (unclear readings decide)',
    'recap.no_iid': ('Panel-MIC: {groups:int} {group_w}, no decisions: the isolates were not declared independent and '
                     'representative (add --independent-isolates if they are).'),
    'recap.refused': 'Panel-MIC: {refused:int} of {groups:int} {group_w} refused (exit status 2); see 3 PROBLEMS AND NOTES{where}.',
    'recap.where.one': ', row {row:int} of {file}',
    'recap.where.many': ', rows {rows} of {file}',
    'isolate': 'Panel-MIC: {text}',
    'hint': 'Panel-MIC: {hints}.',
    'hint.report': 'for a printable report add --report report.html',
    'hint.table': 'for Excel add --table results.xlsx',
    'brief': ('Panel-MIC: {groups:int} groups; the screen shows sections 1, 3 and 6. All groups are in the report: add '
              '--report report.html, or --output report.txt.'),
    'brief.written': 'Panel-MIC: {groups:int} groups; the screen shows sections 1, 3 and 6. All groups are in {file}.',
    'open.failed': 'Panel-MIC: the report could not be opened in a browser; open {file} yourself.',
    'template': ('Panel-MIC: {k:int} panel and drug {pair_w} from {file}, concentrations empty. Write them to a file '
                 'with --output panels.xlsx (or panels.csv), fill in the concentrations from the plate layout, then '
                 'run: {command}'),
    'template.wrote': ('Panel-MIC: wrote {output}: {k:int} panel and drug {pair_w} from {file}, concentrations empty. '
                       'Fill them in from the plate layout, then run: {command}'),
    'template.command': 'panel-mic analyse {file} --panels {panels} --independent-isolates',
    'examples.copied': 'Panel-MIC: copied {k:int} files into {folder}. Try: {command}',
    'examples.command': ('panel-mic analyse {folder}/lab/narms_batch_demo.csv --panels '
                         '{folder}/lab/narms_batch_demo_panels.csv --independent-isolates'),
    'selftest.running': 'Panel-MIC: self-test running; it takes about half a minute.',
}

# ---------------------------------------------------------------- the self-test (panel-mic selftest)

#: The reference files shipped in panel_mic/reference/, made outside Panel-MIC, and the name of the record file.
SELFTEST = {'thresholds': {'file': 'r_thresholds.csv',
                           'sha256': 'ec4f84df1eb8e4576338d9f831a053e2ab694092b6394546c86fe8735bd83656',
                           'script': 'cp_thresholds.R',
                           'script_sha256': 'c47d9bf5fe36d71a136a9b059036a7e3dcd183c2cd80f022b6ad8d0bcc8177e3',
                           'made_with': 'R version 4.2.3 (2023-03-15), base qbeta', 'nmax': 5000},
            'notation': {'file': 'reading_notation.csv',
                         'sha256': '460a3b51f50ea6f1983cdd6bcf4117255a7f7d6762f7cb125c4443b9d2e6e19a'},
            'record_name': 'panel-mic-selftest-{version}-{date}.txt', 'shown_differences': 20}

#: The lines of the self-test record.
SELFTEST_TEMPLATES = {
    'title': 'Panel-MIC self-test record',
    'date': 'Date: {date}',
    'version': 'Panel-MIC: version {version}',
    'python': 'Python: {python} ({implementation})',
    'system': 'Operating system: {system} {release} ({machine})',
    'installed.wheel': 'Installed files: compared with the installation record written by pip',
    'installed.editable': 'Installed files: listed, not compared (an editable installation has no installation record)',
    'result.pass': 'Result: PASS',
    'result.fail': 'Result: FAIL',
    'counts': ('Thresholds: {t_diff:int} of {t_values:int} differ. Reading notation: {n_diff:int} of {n_cases:int} '
               'differ. Installed files: {files_text}.'),
    'files.compared': '{f_diff:int} of {f_files:int} differ',
    'files.listed': '{f_files:int} listed, not compared',
    'sentence': "It supports your laboratory's own validation of the software; it is not a certification.",
    'thresholds.title': '1 Decision thresholds',
    'reference': 'Reference file: {file}, SHA-256 {sha}; {state}',
    'state.same': 'the file shipped with this version',
    'state.different': 'DIFFERENT from the file shipped with this version (SHA-256 {expected})',
    'state.missing': 'MISSING or unreadable',
    'made': 'Made outside Panel-MIC with {made_with} by the script {script} (SHA-256 {script_sha}).',
    'thresholds.compared': ('Compared: {rows:int} rows (n 1 to 5,000; MIC90, P95 and P99; two-sided 95% and 90%), '
                            '{values:int} thresholds, with the exact computation of this installation.'),
    'differences': 'Differences: {k:int}',
    'thresholds.diff': '{q}, two-sided {level}, n = {n:int}: the {which} is {mine:int} here and {ref:int} in the reference.',
    'which.within': 'largest A + M within the panel',
    'which.above': 'smallest A above the panel',
    'notation.title': '2 Reading notation',
    'notation.compared': ('Compared: {cases:int} written readings, each read as Panel-MIC reads a cell of a table or of a '
                          'Sensititre export.'),
    'notation.diff': 'Case {case:int} ({context}), "{text}": read here as {mine}; the reference says {ref}.',
    'files.title': '3 Installed files',
    'files.head': '{files:int} files under panel_mic, SHA-256 of each, by path; {files_state}',
    'files.state.compared': 'compared with the installation record: {k:int} differ',
    'files.state.listed': 'not compared',
    'files.line': '{sha}  {path}',
    'files.changed': '{path}: SHA-256 {got} here, {expected} in the installation record.',
    'files.missing': '{path}: missing.',
    'files.extra': '{path}: not in the installation record.',
    'more': 'and {k:int} more.',
    'context.table': 'table',
    'context.swin': 'Sensititre export',
}

#: How a written reading is read, in words (the self-test record and docs/READINGS.md). {op} is the sign of
#: READING_SIGNS; values in Python's 'g' format.
READING_OUTCOMES = {
    'reading': 'MIC {op}{value}␣mg/L',
    'reading.second': 'MIC {op}{value}/{second}␣mg/L',
    'missing': 'no reading (not counted in n)',
    'refused.text': 'not read: not a reading',
    'refused.ambiguous': 'not read: a thousands separator or a decimal mark, cannot be told apart',
    'refused.range': 'not read: outside 0.000001 to 1,000,000␣mg/L',
    'refused.date': 'not read: a date made by the spreadsheet program',
    'refused.second': 'not read: the second number is not above 0',
    'refused.lost_sign': 'not read: the ≤ or ≥ sign was lost when the file was saved',
    'refused.excel_error': 'not read: a spreadsheet formula error',
    'refused.interpretation': 'not read: an interpretation (S, I or R), not an MIC',
}
#: The sign of each operator in READING_OUTCOMES.
READING_SIGNS = {'=': '', '<=': '≤', '>': '>', '>=': '≥'}

# ---------------------------------------------------------------- the page

#: Strings of the calculator page (its own sections and controls; the report itself uses REPORT_TEMPLATES).
PAGE_TEMPLATES = {
    'page.lead': ('From the MIC readings of your isolates, find out whether MIC90, P95 and P99 can be reported as a '
                  'value, must be reported as above the panel (>U), or cannot be determined yet, and what would '
                  'settle them. Everything is computed in this page; nothing is sent or stored.'),
    'steps.1': '1 File',
    'steps.2': '2 Columns',
    'steps.3': '3 Concentrations',
    'steps.4': '4 Independence and settings',
    'steps.done': 'done',
    'steps.now': 'now',
    'steps.todo': 'to do',
    # the section From readings, step by step: headings, help lines, labels, column menus and table headings
    'readings.title': 'From readings',
    'readings.intro': ('From a table of MIC readings to a printable report. For every species, drug and panel the '
                       'report gives the value to report, the decision and the next step, in the words of the '
                       'Panel-MIC command line.'),
    'step1.title': 'Readings',
    'step1.drop': 'Drop a file of MIC readings here,',
    'step1.or': 'or',
    'step1.help': ('CSV, TSV, TXT or Excel (.xlsx). One row per isolate and drug, or one column per drug. Readings as '
                   'your laboratory system prints them: 0.5, ≤0.25, <=0.25, >16, ≥16, 0,25.'),
    'step1.paste': 'Paste the cells here, header row included (Ctrl+V).',
    'step1.sheet': 'Sheet',
    'button.open_file': 'Open a file',
    'button.paste': 'Paste from Excel',
    'button.example': 'Try the example',
    'step2.title': 'Columns',
    'step2.help': ('Panel-MIC has read each column as its menu says. Change a menu if a column is read wrongly; the '
                   'rest of the page follows.'),
    'step2.roles': ('Other roles in the menus: {isolate} (counts each isolate once), {by} (for example source or '
                    'year), {drugcol} (a table with one column per drug).'),
    'role.species': 'Species',
    'role.drug': 'Drug',
    'role.panel': 'Panel',
    'role.mic': 'MIC reading',
    'role.isolate': 'Isolate',
    'role.by': 'Split groups by',
    'role.drugcol': 'Readings of one drug',
    'role.unused': 'Not used',
    'role.menu': 'Role of the column {name}',
    'forms.title': 'How the readings were read',
    'forms.col.written': 'Written',
    'forms.col.read_as': 'Read as',
    'forms.col.readings': 'Readings',
    'groups.title': 'Groups found',
    'groups.col.group': 'Species, drug, panel',
    'groups.col.readings': 'Readings',
    'step3.title': 'Tested concentrations',
    'step3.help': ('Type the concentrations each panel tested for each drug, from the plate layout, lowest first, '
                   'separated by spaces or semicolons. The highest is U. Panel-MIC never takes them from the readings: '
                   'a drug can have no reading near the top of its panel.'),
    'concentrations.col.panel': 'Panel',
    'concentrations.col.drug': 'Drug',
    'concentrations.col.readings': 'Readings',
    'concentrations.col.tested': 'Tested concentrations, mg/L',
    'concentrations.col.u': 'U, mg/L',
    'concentrations.col.check': 'Check',
    'concentrations.input': 'Tested concentrations of {drug} on panel {panel}',
    'concentrations.input.nopanel': 'Tested concentrations of {drug}',
    'button.open_panels': 'Open a panel table',
    # the page puts first the button that saves the file named by REPORT_TEMPLATES['reproduce.typed'] (the workbook)
    'button.save_panels_xlsx': 'Save this table as an Excel workbook',
    'button.save_panels_csv': 'Save it as a CSV file',
    'step3.hint': ('Both files work on the command line with --panels; the line under "To reproduce" in the report '
                   'names the workbook.'),
    'step4.title': 'Independence and settings',
    'step4.help': ('One isolate per animal, flock or batch, sampled as planned. Panel-MIC cannot check this. Without '
                   'this declaration the report gives the counts and sample values, but no decision.'),
    'settings.confidence': 'Confidence, two-sided',
    'settings.level.95': '95% (default)',
    'settings.level.90': '90%',
    'settings.deff': 'Design effect, D',
    'settings.percentiles': 'Percentiles',
    'settings.deff.help': ('D is 1 for independent isolates; for isolates clustered by farm, flock or region the guide '
                           'explains how to estimate it.'),
    'report.title': 'Report',
    'report.note': ('The report is the same as the one the command line writes with --report for this table and these '
                    'concentrations.'),
    'status.read.file': ('Read {name}: {rows:int} rows of readings and {columns:int} columns. {separator}{decimal} '
                         'The column names are in row {header:int}; the readings are in rows {first:int} to '
                         '{last:int}. The file stays in this browser.'),
    'status.read.example': ('Read {name} (the example): {rows:int} rows of readings and {columns:int} columns. '
                            '{separator}{decimal} The column names are in row {header:int}; the readings are in rows '
                            '{first:int} to {last:int}. The file stays in this browser.'),
    'status.read.pasted': ('Read the pasted table: {rows:int} rows of readings and {columns:int} columns. '
                           '{separator}{decimal} The column names are in line {header:int}; the readings are in lines '
                           '{first:int} to {last:int}.'),
    'status.title_row.one': 'Row 1 is a title.',
    'status.title_row.many': 'Rows 1 to {last:int} are titles.',
    'status.title_line.one': 'Line 1 is a title.',
    'status.title_line.many': 'Lines 1 to {last:int} are titles.',
    'sep.semicolon': 'Semicolons separate the columns.',
    'sep.comma': 'Commas separate the columns.',
    'sep.tab': 'Tabs separate the columns (a block copied from Excel).',
    'sep.sheet': 'Sheet {sheet} of {sheets}.',
    'decimal.comma': ' Decimal commas are read as decimal points (0,25 is 0.25).',
    'decimal.none': '',
    'read.eq': '{v}␣mg/L',
    'read.le': 'at or below {v}␣mg/L',
    'read.gt': 'above {v}␣mg/L',
    'read.ge': 'at or above {v}␣mg/L',
    'read.second': '{v}␣mg/L, with {w} after the slash',
    'read.bad': 'cannot be read (row {rows})',
    'read.missing': 'no reading (not counted)',
    'read.all': 'All',
    'read.more': 'and {k:int} more forms',
    'groups.status': '{readings:int} readings in {g:int} {group_w}; all were read and none is empty.',
    'groups.status.unread': '{readings:int} readings in {g:int} {group_w}; none is empty.',
    'groups.status.isolate': 'The first row of each isolate is counted.',
    'groups.status.no_isolate': ('There is no isolate ID column, so each row counts as a separate isolate: if an isolate '
                                 'appears twice, set its ID column to Isolate.'),
    'groups.status.latest': 'The latest test of each isolate is counted.',
    'status.swin': 'Sensititre SWIN export, {layout} layout, {encoding}: {records:int} rows.',
    'panels.swin_compact': ('This Sensititre export does not name the plate. Type the panel name, as in the panel '
                            'declaration, under Panel for all rows.'),
    'groups.status.missing': '{readings:int} readings in {g:int} {group_w}; {k:int} {cell_w} without a reading (not counted).',
    'groups.status.bad': '{k:int} {reading_w} cannot be read: see the rows above.',
    'groups.nopanel': 'No panel column: the concentrations are declared per drug in step 3, or for all rows under Panel for all rows.',
    'preview.more': 'and {k:int} more rows, to row {last:int}',
    'check.ok': '{c:int} of {c:int} readings fit this panel: {a:int} above {u} (A), {m:int} unclear (M)',
    'check.example': 'Filled from the example’s panel table ({name}), not from the readings.',
    'panels.loaded': 'Filled from the panel table {name}, not from the readings.',
    'panels.waiting': '{what} has no tested concentrations yet, so it is listed as refused; type them in step 3.',
    'panel.all_rows': 'Panel for all rows',
    'report.waiting': 'The report appears here when a panel and drug has its tested concentrations.',
    'step4.label': ('The isolates represent the population I report on, and are independent or have their clustering '
                    'covered by the design effect below.'),
    'recipe': ('Not computed here: this section has counts only. In the {n:int} readings sorted from lowest to '
               'highest, the sample {q} is the {r_low} and its {level} interval runs from the {lo} to the {hi}. The '
               'section From readings computes it.'),
    'recipe.open_low': ('Not computed here: this section has counts only. In the {n:int} readings sorted from lowest to '
                        'highest, the sample {q} is the {r_low} and its {level} interval has no lower limit and ends '
                        'at the {hi}. The section From readings computes it.'),
    'recipe.unclear': ('Not computed here: this section has counts only, and the order of the unclear readings is not '
                       'known from counts. The section From readings computes it.'),
    'decision.line.within': 'the panel, which stops at {u}, contains it: report the sample {q} from the readings, not {u} or ≤{u}',
    'decision.line.above': 'above {u}, the top of the panel',
    'button.print': 'Print or save as PDF',
    'button.xlsx': 'Results as Excel workbook',
    'button.more': 'More',
    'button.html': 'Save the report (HTML)',
    'button.csv': 'Results as CSV (for software)',
    'button.copy_lead': 'Copy the MIC90 table',
    'button.copy_paste': 'Copy the text to paste',
    'button.copy_text': 'Copy the report as text',
    'button.save_pasted': 'Save the pasted table',
    'cell.one': 'cell',
    'cell.many': 'cells',
    'reading.one': 'reading',
    'reading.many': 'readings',
}

#: The keys of the report model: the published schema of build_report() and the page's reportModel().
MODEL_KEYS = {
    'model': ['version', 'date', 'date_text', 'kind', 'lead', 'level', 'iid', 'ps', 'groups', 'kmax', 'header', 'title',
              'summary', 'problems', 'notes', 'terms', 'paste', 'record', 'note'],
    'header': ['subtitle', 'rows'],
    'header.row': ['label', 'lines'],
    'summary': ['sentence', 'decisions', 'lead_rows', 'overview', 'work', 'dont'],
    'lead_row': ['number', 'name', 'name_html', 'tested', 'undeclared', 'n', 'A', 'M', 'kind', 'value', 'sample', 'interval',
                 'decision', 'next', 'value_text'],
    'overview_row': ['number', 'short', 'short_html', 'k', 'labels', 'strip', 'kind', 'decision', 'interval'],
    'work': ['title', 'groups', 'none'],
    'work.group': ['title', 'items'],
    'work.item': ['text', 'html'],
    'group': ['number', 'name', 'name_html', 'short', 'refused', 'grid', 'u', 'tested', 'n', 'counts', 'panel_line',
              'rows', 'refused_line', 'dist', 'figure_notes', 'strips', 'blocks', 'dont', 'short_html', 'missing_line'],
    'dist': ['labels', 'exact', 'A', 'M', 'm_low', 'pooled', 'covered'],
    'strip': ['q', 'kind', 'lo', 'hi', 'sample'],
    'block': ['qs', 'kind', 'quantiles', 'head', 'report', 'decision', 'decision_text', 'meaning', 'check',
              'projection', 'next', 'full'],
    'problems': ['none', 'count', 'groups'],
    'problems.group': ['title', 'title_html', 'messages', 'others', 'code'],
    'notes': ['none', 'groups', 'isolate'],
    'notes.isolate': ['text', 'html'],
    'notes.group': ['title', 'title_html', 'lines'],
    'paste': ['methods', 'refs', 'lines', 'none'],
    'paste.line': ['text', 'html'],
    'record': ['lines'],
}

# ---------------------------------------------------------------- filling templates

_PLACEHOLDER = re.compile(r'\{\{|\}\}|\{([A-Za-z0-9_]+)(?::([a-z0-9]+))?\}')
_HTML = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}


def escape_html(text):
    """The text with & < > " ' written as HTML character references."""
    return re.sub(r'[&<>"\']', lambda m: _HTML[m.group(0)], str(text))


def format_g(x):
    """Python's 'g' format, as in the words of the rule."""
    return format(x, 'g')


def format_g4(x):
    """Python's '.4g' format (four significant digits)."""
    return format(x, '.4g')


def percent_one_decimal(x):
    """100 x with one decimal, half up, and a percent sign (JavaScript's toFixed(1) + '%' on the decimal value)."""
    from decimal import Decimal, ROUND_HALF_UP
    return str(Decimal(100 * x).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP)) + '%'


def plain_integer(x):
    """An integer as plain digits (no separators; a minus sign when negative), as in the coordinates of a figure."""
    if type(x) is not int:
        raise TypeError(f'{x!r} is not an integer')
    return str(x)


_FORMATTERS = {'int': lambda v: f'{v:,}', 'pct1': percent_one_decimal, 'g': format_g, 'g4': format_g4,
               'i': plain_integer, 'text': str, 'html': escape_html}


def fill(template, values):
    """The template with each {name} or {name:formatter} replaced by the value; {{ and }} are literal braces. A value
    that is missing or None is an error (KeyError, ValueError)."""
    def one(match):
        if match.group(1) is None:
            return match.group(0)[0]
        value = values[match.group(1)]
        if value is None:
            raise ValueError(f'no value for {match.group(1)} in {template!r}')
        return _FORMATTERS[match.group(2) or 'text'](value)
    return _PLACEHOLDER.sub(one, template)


#: Characters that XML 1.0 cannot hold (U+0000 to U+0008, U+000B, U+000C, U+000E to U+001F); every written report,
#: workbook cell and CSV gets U+FFFD instead.
_ILLEGAL = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f]')
REPLACEMENT = '\ufffd'


def sanitise(text):
    """The text with the characters XML cannot hold replaced by U+FFFD."""
    return _ILLEGAL.sub(REPLACEMENT, text)


#: Characters that a value on the command line may hold without quotes, in POSIX shells and in Windows.
SHELL_SAFE = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_./:=,+@-'
#: Characters that a POSIX shell still reads inside double quotes ($ and ` expand, ! recalls a command).
SHELL_SINGLE = '$`!'


def shell_quote(value):
    """A value as it is written on a command line, so that the program receives it unchanged: as it is when it is not
    empty and every character is in SHELL_SAFE; else in double quotes, with \\" for a double quote and a backslash
    that stands before a double quote or at the end doubled, which POSIX shells and the Windows rules for program
    arguments read alike; in single quotes (a single quote inside written '\\'') when it holds a character of
    SHELL_SINGLE or two backslashes in a row, which no double-quoted form keeps in both (this form is for POSIX shells
    and PowerShell). In the Windows command prompt a %NAME% inside a value is still replaced."""
    text = str(value)
    if text and all(char in SHELL_SAFE for char in text):
        return text
    if any(char in SHELL_SINGLE for char in text) or '\\\\' in text:
        return "'" + text.replace("'", "'\\''") + "'"
    out = []
    for i, char in enumerate(text):
        if char == '"':
            out.append('\\"')
        elif char == '\\' and (i + 1 == len(text) or text[i + 1] == '"'):
            out.append('\\\\')
        else:
            out.append(char)
    return '"' + ''.join(out) + '"'


def shell_option(option, value):
    """An option with its value on a command line: "--option value", or "--option=value" when the value starts with -
    (else the parser would take the value for an option)."""
    text = str(value)
    return option + ('=' if text.startswith('-') else ' ') + shell_quote(text)


def message(key, **values):
    """MESSAGES[key] filled with the values."""
    return fill(MESSAGES[key], values)


def token_key(text):
    """A cell as it is compared with MISSING_TOKENS, EXCEL_ERRORS and INTERPRETATION_TOKENS (TOKEN_RULE): stripped of
    white space, each run of white space inside it as one space, lower case (str.split splits on TRIM_CHARS)."""
    return ' '.join(text.split()).lower()


def reserved_columns():
    """The names a --by column may not use: the base names, the percentile labels and their suffixed columns."""
    labels = [label.lower() for label in QUANTILE_LABELS.values()]
    return {*RESERVED_BASE_COLUMNS, *labels, *[f'{label}_{suffix}' for label in labels for suffix in RESERVED_SUFFIXES]}


def _no_break(value):
    """The templates of this module with U+2423 replaced by the no-break space."""
    if isinstance(value, str):
        return value.replace('␣', NB)
    if isinstance(value, list):
        return [_no_break(v) for v in value]
    return {k: _no_break(v) for k, v in value.items()}


PROBLEM_MESSAGES = _no_break(PROBLEM_MESSAGES)
REPORT_TEMPLATES = _no_break(REPORT_TEMPLATES)
PAGE_TEMPLATES = _no_break(PAGE_TEMPLATES)
TERMS = _no_break(TERMS)
READING_OUTCOMES = _no_break(READING_OUTCOMES)


def as_json():
    """Every shared item, with the version, for embedding in the page and for comparison."""
    return {'version': VERSION, 'TRIM_CHARS': TRIM_CHARS, 'NB': NB, 'COLUMN_ALIASES': COLUMN_ALIASES,
            'MIC_ALIAS_NORMALISATION': MIC_ALIAS_NORMALISATION, 'MIC_HEADER_RULE': MIC_HEADER_RULE,
            'MIC_HEADER_CHARS': MIC_HEADER_CHARS, 'UNIT_TOKENS': UNIT_TOKENS, 'MIC_HEADERS': MIC_HEADERS,
            'HEADER_SEARCH_ROWS': HEADER_SEARCH_ROWS, 'READING_COLUMN_ROWS': READING_COLUMN_ROWS,
            'READING_COLUMN_SHARE': READING_COLUMN_SHARE, 'HINT_COLUMNS': HINT_COLUMNS, 'SEPARATORS': SEPARATORS,
            'MISSING_TOKENS': MISSING_TOKENS, 'PATTERNS': PATTERNS, 'PATTERN_FLAGS': PATTERN_FLAGS,
            'ISOLATE_HINT_RATIO': ISOLATE_HINT_RATIO, 'SHELL_SAFE': SHELL_SAFE, 'SHELL_SINGLE': SHELL_SINGLE,
            'ROMAN_WORDS': ROMAN_WORDS, 'OPERATORS': OPERATORS, 'UNITS': UNITS, 'UNIT_COLUMN_NAMES': UNIT_COLUMN_NAMES,
            'CONCENTRATION_LIMITS': CONCENTRATION_LIMITS, 'LOG2_TOLERANCE': LOG2_TOLERANCE,
            'PRINTED_ALIASES': PRINTED_ALIASES, 'NAME_KEY_RULE': NAME_KEY_RULE, 'ROLES': ROLES,
            'PANEL_TABLE_ALIASES': PANEL_TABLE_ALIASES, 'PANEL_TEMPLATE': PANEL_TEMPLATE,
            'PERCENTILE_NAMES': PERCENTILE_NAMES, 'QUANTILE_LABELS': QUANTILE_LABELS, 'NMAX': NMAX,
            'ABOVE_SLOPE': ABOVE_SLOPE, 'DEFAULT_PERCENTILES': DEFAULT_PERCENTILES,
            'PERCENTILE_NAME_OTHER': PERCENTILE_NAME_OTHER, 'LABEL_SEPARATOR': LABEL_SEPARATOR,
            'LEAD_PERCENTILE': LEAD_PERCENTILE, 'CONFIDENCE_LEVELS': CONFIDENCE_LEVELS,
            'RESERVED_COLUMNS': sorted(reserved_columns()), 'RESERVED_BASE_COLUMNS': RESERVED_BASE_COLUMNS,
            'RESERVED_SUFFIXES': RESERVED_SUFFIXES, 'RESULT_COLUMNS': RESULT_COLUMNS, 'MESSAGES': MESSAGES,
            'PROBLEM_MESSAGES': PROBLEM_MESSAGES, 'SHOWN_LENGTH': SHOWN_LENGTH, 'LISTED_ROWS': LISTED_ROWS,
            'SHOWN_PROBLEMS': SHOWN_PROBLEMS, 'SCOPE': SCOPE, 'NOTE': NOTE, 'MONTHS': MONTHS,
            'REPORT_TEMPLATES': REPORT_TEMPLATES, 'TERMS': TERMS, 'TERMS_WITH_DESIGN_EFFECT': TERMS_WITH_DESIGN_EFFECT,
            'TERMS_WITH_MISSING': TERMS_WITH_MISSING, 'TOKEN_RULE': TOKEN_RULE, 'EXCEL_ERRORS': EXCEL_ERRORS,
            'INTERPRETATION_TOKENS': INTERPRETATION_TOKENS, 'SWIN': SWIN, 'SWIN_LABELS': SWIN_LABELS, 'CP1250': CP1250,
            'SELFTEST': SELFTEST, 'SELFTEST_TEMPLATES': SELFTEST_TEMPLATES, 'READING_OUTCOMES': READING_OUTCOMES,
            'READING_SIGNS': READING_SIGNS,
            'FIGURE_KEY': FIGURE_KEY, 'FIGURE': FIGURE,
            'SVG_TEMPLATES': SVG_TEMPLATES, 'CSS': CSS, 'CSP': CSP, 'DOCUMENT_HEAD': DOCUMENT_HEAD,
            'DOCUMENT_TAIL': DOCUMENT_TAIL, 'SHEET_NAMES': SHEET_NAMES, 'XLSX_COLUMNS': XLSX_COLUMNS,
            'EXAMPLE_FILES': EXAMPLE_FILES, 'PAGE_EXAMPLE': PAGE_EXAMPLE, 'HELP': HELP, 'OPTIONS_3_0_0': OPTIONS_3_0_0,
            'OPTION_EXAMPLES': OPTION_EXAMPLES, 'CLI_MESSAGES': CLI_MESSAGES, 'STDERR': STDERR,
            'PAGE_TEMPLATES': PAGE_TEMPLATES, 'MODEL_KEYS': MODEL_KEYS}


def serialise():
    """The serialisation used for embedding and comparing."""
    return json.dumps(as_json(), sort_keys=True, ensure_ascii=False, separators=(',', ':'))
