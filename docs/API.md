# API (3.1.1)

`from panel_mic import Reference, report, certify, n_zero`. These functions and the commands built on them are the core of the package; everything of version 3.0.0 works as before, and 3.1.0 only adds keys, keyword arguments and modules.

## The rule

- `Reference(thresholds, counts, iid=False, label='', unit='mg/L', metadata=None)`: the tested concentrations in increasing order and one more exact count than concentrations (the first count is at or below the lowest concentration, the last above the highest). `Reference.from_intervals(rows, ...)` takes readings as intervals: `lower`, `upper` (`None` is unbounded) and `count`, with `lower_closed` for a reading that may equal its lower end (`>=`), or `point` and `count`. `metadata.original_n` must equal n.
- `report(ref, p, alpha=0.025, grid=None, design_effect=1)`: the decision at the highest tested concentration U of the panel (`grid`, required for interval input), with `report_as` and `next_step` worded as in Table 4 of the article and on the calculator page, the sample value (`sample`) and the distribution-free interval X(L) to X(H) (`interval_lower`, `interval_upper`; `None` is an open end). Without `iid=True` only the counts and the sample value are given. `p = 0.9` is the 90th percentile of the population, not a confidence level; `alpha` is the error in each tail (two-sided 95% by default). `design_effect` D (1 to 100) corrects the decision for clustered isolates (docs/METHOD.md): n and A + M are divided by D for within the panel, and n and A by 1 + 1.2 (D − 1) for above the panel; D = 1 is the exact rule. The output then gives `effective_n` (n / D), `q_bounds` with the lower limit at n/(1 + 1.2 (D − 1)) and the upper limit at n/D, no `p_above` or `p_inside`, and the interval found from the thresholds at each concentration of the panel. `panel_mic.report` is also the module of the report functions below; calling it as a function is this `report`.
- `certify(ref, t, p, alpha=0.025)`: the counting rule at a concentration t. `decision` is `within the panel` (the percentile is at or below t), `above the panel` or `unresolved`, and `unresolved_type` is `too few isolates` or `readings above U`; `verdict` gives the same as a code (`INSIDE`, `ABOVE`, `UNDECIDED`, `IID_NOT_DECLARED`). `A` counts readings definitely above t, `M` unclear readings and `possible` their sum. `q_bounds` are the exact lower limit computed from A and upper limit computed from A + M for the proportion above t.
- `n_zero(p, alpha=0.025)`: the fewest isolates for which any count can place the percentile at or below a tested concentration (36 for MIC90, 72 for P95, 368 for P99).

`p_above` (P(X ≥ A) for X ~ Binomial(n, 1 − p)) and `p_inside` (P(X ≤ A + M)) are computed exactly from integer sums and given as the nearest double; in 3.0.0 they came from SciPy, which differs in the last digits and gave 0.0 or a wrong value far in the tail. The decisions never used them. The sample rank ⌈np⌉ and the interval ends are computed exactly as well, the ends from the exact decision thresholds.

## New keys of a result (3.1.0)

Every key of 3.0.0 keeps its value, except the words of `next_step` that 3.1.1 corrects: for a result above the panel, and at an unchanged share near the search limit of 5,000 isolates (CHANGELOG.md). `report()` adds `advice` when independence is declared (otherwise `None`): the numbers behind the phrases of `report_as` and `next_step`, for presentation.

| Key of `advice` | Meaning |
|---|---|
| `n_min` | the fewest isolates at which any group can be within the panel (`None` if none up to `limit`) |
| `limit` | the largest number of isolates searched: 5,000, or 2n for larger groups |
| `within_max` | the largest A + M that is still within the panel at this n (-1 if none) |
| `above_min` | the smallest A that is above the panel at this n (`None` if more than n) |
| `need`, `extra` | too few isolates: isolates needed in all, and still to test |
| `reread` | unclear readings decide: how many of the M unclear readings may read above U with the percentile still within the panel |
| `wider` | readings above U: how many of the readings above or unclear at U must read at or below the top of a wider panel |
| `share`, `share_below_limit`, `share_within`, `share_above` | readings above U: the share (A + M)/n of readings above or unclear at U, whether it is below the limit 1 − p, and the numbers of isolates at that share that would place the percentile within or above the panel |
| `projection` | too few isolates with readings above U: `{share, above}`, the fewest isolates from which an unchanged share A/n would show the percentile above the panel; else `None` |

Numbers that do not apply to the result are `None`.

## Laboratory tables

`panel_mic.lab_table.analyse_table(path, panels, *, wide=False, unit_column=None, drug_columns=None, group_by=None, sheet=None, iid=False, ps=(0.9, 0.95, 0.99), alpha=0.025, design_effect=1, mic_column=None, columns=None, ignore_columns=None, panel_name=None, details=None)` is the reader behind `panel-mic analyse`. `panels` is the declaration as a dict, `{panel: {drug: [concentrations]}}`, as a JSON panel file or `panel_mic.panel_table.read_panel_table(path, sheet=None)` gives it. The keywords new in 3.1.0:

- `mic_column`: the column of the readings of a long table, when its name is not recognised;
- `columns`: `{role: column}` for any of the roles `species`, `drug`, `panel`, `mic`;
- `ignore_columns`: columns that take no role;
- `panel_name`: the panel of every row of a table without a panel column;
- `details`: a dict that receives what the reader found: the row of the column names, title rows, the separator or sheet, the number of rows, the column of each role and the columns not used.

The result is the dict of 3.0.0 (`schema_version` `panel_mic.table/v3`), with these keys added:

- `input.title_rows`: the number of rows above the column names (0 normally).
- `cells[].problems`: for a refused group, one record per row that caused the refusal, `{row, column, reading, code, message}`: the row number as the spreadsheet shows it, the column name, the reading as written, the code and the message that says what to do. A problem of the whole group has `row`, `column` and `reading` `None`. An analysed group has an empty list.
- `cells[].notes`: the rows set aside, `{kind, row, isolate, kept_row, kept_missing, reading}`, sorted by row. `kind` is `missing` (a row without a reading), `duplicate` (a later row of an isolate already counted; `kept_row` is the row counted) or `empty_first` (a later row with a reading, of an isolate whose first row, the one counted, has none). The counts `missing_readings` and `duplicates_removed` are unchanged.
- `cells[].results[].advice`, as above.
- `cells[].missing_worst_case`: None for a group without rows without a reading, or refused; else `{k, n, A, M, results, line}`: k the rows without a reading, (n, A, M) the counts with all k counted as unclear at U, the least favourable case, and `line` the line of the report. Each of `results` is `{quantile, p, decision, worst_case_decision, worst_case_unresolved_type, outcome, change}`, with `outcome` one of `stays_within`, `stays_above`, `could_change`, `unresolved`, `no_decision`. `change` is None unless the outcome is `could_change`; then it is `{direction, c, k, n, U, unit, share}`: the decision changes only if at least `c` of the `k` read `above` U (a result within the panel; unclear counts as above) or `at_or_below` U (a result above the panel; unclear counts as at or below), `n` is the number of isolates read, and `share` is `{numerator, denominator, text}`, the isolates read that read that way (A + M, or n - A) over n, with `text` as the report writes it (one decimal and %).

Delimited text is read with one rule for the separator (a tab if the row of column names holds one outside quotes, otherwise a semicolon, otherwise a comma), workbooks are read completely, and errors about the whole input raise `ValidationError` with a message that names the file and the row or column.

## The report and the tables

- `panel_mic.report.build_report(result, context)`: the model of a report, a JSON-serialisable dict (keys listed in `panel_mic.shared.MODEL_KEYS`), from the result of `analyse_table` or the list of results of a JSON request. `context` gives `version`, `date` (ISO), `readings` `{name, sha256, pasted}`, `panels` (the same, or `None`), `confidence` (alpha), `design_effect`, `iid`, `by_names`, `reader` (the `details` of `analyse_table`), `declared` (the `[panel, drug]` pairs of the declaration), `command` (the options for the line "To reproduce") and, for a JSON request, `request`.
- `render_text(model, brief=False)`: the text report, at most 78 columns (`brief` gives sections 1, 3 and 6 only). `render_html_fragment(model)` and `render_html_document(model)`: the report as HTML, the document being the self-contained file of `--report`. `figure_svg(group, kmax, level)` and `overview_svg(row, kmax, level)`: the figures as SVG. `reproduce_line(command)`: the line "To reproduce".
- `panel_mic.outputs.table_text(result, delimiter)`: the results table as text, `'\t'` for the TSV of 3.0.0 and `','` for CSV. `panel_mic.outputs.xlsx_bytes(result, model, context)`: the workbook (sheets Report, Distributions, Results, Problems, About), needs openpyxl.
- `panel_mic.panel_table`: `read_panel_table(path, sheet=None)` reads a panel table (CSV, TSV, TXT or a workbook); `template_rows(cells)` and `template_bytes(rows, kind)` write the template of `panel-mic template`.
- `panel_mic.shared`: every word, template, pattern and constant that the package shares with the calculator page; `shared.as_json()` is what `tools/build_page.py` embeds in the page.

## JSON requests

JSON `analyse` requests take `reference`, optional `grid` and `percentiles` at the root and `alpha` and `design_effect` in `parameters`; `certify` requests take `t`, `p` and optional `alpha` in `parameters`. The `reference` and `grid` of each analysed group of a table can be copied into a `certify` request. Panel-MIC never extrapolates a censored MIC and never declares independence by itself.

## Command-line options added in 3.1.0

`--independent-isolates` (the readable name of `--iid`), `--isolate-column` (of `--unit-column`), `--report FILE.html`, `--open`, `--table` with `.csv` and `.xlsx`, `--column ROLE=NAME`, `--mic-column`, `--ignore-column`, `--panel-name`, `--confidence`, percentile names in `--percentile` (`MIC90`, `P95`, `90`, `90%`), and the commands `template` and `examples`. Options must be written in full. docs/GUIDE.md describes each of them.
