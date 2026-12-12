# Panel-MIC

[![reproduce](https://github.com/maciejkochanowski/panel-mic/actions/workflows/reproduce.yml/badge.svg)](https://github.com/maciejkochanowski/panel-mic/actions/workflows/reproduce.yml)

**Can MIC90, P95 and P99 be placed within the dilution panel?** Panel-MIC answers from three counts at the highest tested concentration U of a broth microdilution panel: the isolates tested (n), the readings definitely above U (A) and the unclear readings (M). For each percentile it says whether the population percentile lies within the panel, above it, or cannot be placed and why, what to report, and whether more isolates, a wider panel or re-reading would help. It is the software of the article **Counts at the highest tested concentration show whether MIC90 lies within the dilution panel and whether more isolates or wider panels help** (Kochanowski M, Żmudzki J).

- **Calculator, no installation:** <https://maciejkochanowski.github.io/panel-mic/>. Open or paste a table of MIC readings (CSV, text or Excel), check the columns, type the tested concentrations of each panel, and get the full report, printable and as an Excel workbook. It also decides from the counts of one group or of many groups. It works offline: save `docs/index.html` and open it in any browser. Nothing you enter leaves your computer.
- **Python package and command line:** the same report, word for word, for tables of any size: as text, as a printable HTML file (`--report`) and as an Excel workbook or CSV file (`--table`).
- **User guide:** [docs/GUIDE.md](docs/GUIDE.md) takes you from the readings to the report, on the page and on the command line, and explains every part of the report, the figures, the problem messages and the design effect.

## Reproducing the article

The folder `paper/` is S2 File of the article "Counts at the highest tested concentration show whether MIC90 lies within the dilution panel and whether more isolates or wider panels help" (submitted to PLOS ONE): its code, derived inputs and stored outputs. One command reruns every analysis from the public raw data and compares each output with the stored one.

| What you can check | How | Time | Result |
|---|---|---|---|
| Every table, figure and number of the article, S1 to S4 Table and S1 File | `python3 reproduce.py` in `paper/`, or the Docker image of `paper/Dockerfile` | about 40 min; about 50 min in Docker | 44 outputs identical, 0 differing |
| The same, without installing anything | The report of the automated run (badge above) | | [after first run] |
| The clustered-sampling study (S4 Appendix) on its stored outputs | `--fetch-assets`, release `paper-v1.0.0` | [after first run] | [after first run] |
| The clustered-sampling study from zero | `--mode full-cluster` | about 29 core-hours | |
| The rules of the comparison | `python3 -m pytest tests` in `paper/` | under a minute | 176 tests passed |
| The calculator (S1 File) | https://maciejkochanowski.github.io/panel-mic/ | | |

`paper/README.md` describes every step, its inputs and outputs, and the tolerance of the comparison.

## Install

Python 3.11 to 3.13:

```sh
python -m pip install "panel-mic[excel] @ git+https://github.com/maciejkochanowski/panel-mic"
panel-mic --version
```

Or install a released wheel: `python -m pip install "panel_mic-3.1.0-py3-none-any.whl[excel]"`. The only required dependency is SciPy; `[excel]` adds openpyxl for `.xlsx` files. `python -m panel_mic` works in place of `panel-mic`.

## Quick start

Try it on the example files:

```sh
panel-mic examples try
panel-mic analyse try/lab/narms_excel_export.csv --panels try/lab/narms_batch_demo_panels.csv --independent-isolates --report report.html --open
```

For your own data you need two tables. The readings, one row per isolate and drug, as your laboratory system exports them. `narms_excel_export.csv` is such an export, saved on Windows: a title row, semicolons, decimal commas, the sign ≤, the header `MIC (mg/L)` and a column that is not needed. It is read as it is. Its first rows, and two rows further down:

```
Antimicrobial susceptibility export, 9 December 2026;;;;
Programme;Species;Antibiotic;Plate;MIC (mg/L)
NARMS;Salmonella;TET;CMV4AGNF;>32
NARMS;Salmonella;TET;CMV4AGNF;>32
NARMS;Salmonella;TET;CMV4AGNF;≤4
...
NARMS;Salmonella;CIP;CMV4AGNF;≤0,015
NARMS;Salmonella;CIP;CMV4AGNF;0,03
```

and the concentrations each panel tested for each drug, from the plate layout, in mg/L. `panel-mic template readings.csv --output panels.xlsx` writes this table with the panels and drugs of your readings; fill in the concentrations:

```
panel,drug,concentrations (mg/L)
CMV4AGNF,TET,4 8 16 32
CMV4AGNF,CIP,0.015 0.03 0.06 0.125 0.25 0.5 1 2
CMV4AGNF,AMP,1 2 4 8 16 32
```

Then run the analysis; `--isolate-column` names the isolate column of your table, here `isolate`, so that each isolate is counted once:

```sh
panel-mic analyse readings.csv --panels panels.xlsx --isolate-column isolate --independent-isolates --report report.html --table results.xlsx
```

`report.html` is the printable report; `results.xlsx` has the report, the distributions, the full results, the problems and the run on five sheets.

## What the report says

The first page of the report lists every group with the value to report:

```
MIC90 FOR THE REPORT
  1  C. jejuni, streptomycin, Spain 2016 (n = 161, A = 6, M = 0; tested 0.25
     to 16 mg/L)
     2 mg/L (95% interval 1 to 2 mg/L)     within the panel
```

| Decision | Meaning | What to report |
|---|---|---|
| within the panel | the population percentile lies at or below U | the sample value with its 95% interval |
| above the panel | the population percentile lies above U | >U |
| unresolved: too few isolates | n is below 36 (MIC90), 72 (P95) or 368 (P99); no panel can help | not determined; the sample value describes only the isolates tested |
| unresolved: readings above U | n is large enough, but too many readings are above or unclear at U | not determined; more isolates, a wider panel or re-reading may help |

A work list says what would resolve each unresolved result, each group has a figure of its MIC distribution with the interval of each percentile, refused groups and problem rows are listed with the row, the column and what to do, and the report ends with a methods sentence and one line per result to paste into your own report. The five requests `examples/json/table4_*.json` are the five worked examples of Table 4 of the article, one for each outcome: `panel-mic analyse examples/json/table4_within_spain_2016_STR.json`.

## Counting rules for tables

- A reading is counted at U as **above** (`>16` on a panel ending at 16 mg/L), **unclear** (`>=16`, or `>8`: it may lie on either side of U) or **at or below U** (any reading up to 16, including `<=0.25`). A numeric reading means the tested interval up to that concentration.
- U comes from the panel declaration, never from the readings. Every reading must be one of the tested concentrations of its panel and drug.
- **Empty and missing readings** (empty, `NA`, `ND`, `NT`, `-`) are not readings: they are left out of n and listed in the report, with how many of them would have to read above U (or at or below U) to change a decision.
- `--isolate-column isolate` counts each isolate once per group: the first row is kept, chosen before its reading is looked at, and later rows are listed as set aside. Count isolates from the same animal, flock or batch once. If your export has a row for a retest, either replace the old reading in its row or choose the isolate column (`--isolate-column`, or Isolate on the page); otherwise the isolate is counted twice.
- `--independent-isolates` declares that the isolates of each group are independent and representative. Panel-MIC does not check this and gives no decision without it (only the counts and the sample value).
- `--design-effect D` is for isolates that still cluster by farm, flock or region. It corrects the decision: n and the counts are divided by D for within the panel and by 1 + 1.2 (D − 1) for above the panel (D from 1 to 100; exact rule at D = 1). The numbers of isolates in the next steps remain isolates to test. The calculator page has the same field.
- `--percentile MIC90` (or `P95`, `90`, `0.9`) chooses percentiles, `--confidence 90` uses 90% confidence, `--by source --by year` splits groups further, `--wide` with one `--drug-column` per drug reads tables with a column per drug, and `--column`, `--mic-column`, `--ignore-column` and `--panel-name` deal with unusual column names and tables without a panel column.
- Problems are refused with a named reason and a message that says what to do; the other groups stay in the output. Existing files are never overwritten. Each group and percentile is tested separately, without correction for multiple testing.

## One percentile at one concentration

`panel-mic certify request.json` decides whether a percentile lies at or below a given tested concentration, from a JSON request (`examples/json/certify_bdq.json`). The same rule is available in Python:

```python
from panel_mic import Reference, report, certify
r = Reference([0.25, 0.5, 1, 2, 4, 8, 16], [3, 16, 118, 16, 2, 0, 0, 6], iid=True)
print(report(r, 0.9)['report_as'])      # 2 mg/L (95% interval 1 to 2 mg/L)
print(certify(r, 16, 0.99)['decision'])  # above the panel
```

JSON requests, the Python API and the report functions are described in [docs/API.md](docs/API.md).

## Method and verification

The rule uses exact two-sided 95% (Clopper-Pearson) limits for the share of the population above U, with unclear readings counted against whichever conclusion is tested; it is equivalent to asking where the distribution-free interval for the population percentile lies. [docs/METHOD.md](docs/METHOD.md) gives the rule, the minimum numbers of isolates, the interval and the assumptions. The tests compare the rule with a separate Clopper-Pearson implementation for every n from 1 to 1,000, check the calculator's stored thresholds against the package, check that the interval and the decision agree, check the design-effect decisions against the corrected formula (n/D for within the panel, n/(1 + 1.2 (D − 1)) for above it), compare the exact tail probabilities with integer sums, and check that the page and the command line give the same report, byte for byte, on the examples and on generated tables. Run them with `python -m pytest` after installing `.[dev,excel]`.

The decisions hold for independent, representative isolates and correct readings. MIC percentiles do not establish ECOFFs, susceptibility categories or treatment choices. Research use only.

## The calculator page

`docs/index.html` is the calculator of the article (S1 File), version 3.1.0; since 3.1.0 it also reads tables of MIC readings. It is served by GitHub Pages from the `docs` folder. `tools/build_page.py` builds it: it computes the thresholds with Panel-MIC, checks each one against `certify` on both sides, for every n from 1 to 5,000, and embeds every word, rule and template the page shares with the package, so that the two cannot drift apart (`python tools/build_page.py docs/index.html`, a few minutes).

## Citation and licence

Cite the release you used and the article (see `CITATION.cff`). MIT licence (`LICENSE`); data notices in `NOTICE.md`; changes in `CHANGELOG.md`.
