# Panel-MIC

**Can MIC90, P95 and P99 be placed within the dilution panel?** Panel-MIC answers from three counts at the highest tested concentration U of a broth microdilution panel: the isolates tested (n), the readings definitely above U (A) and the unclear readings (M). For each percentile it says whether the population percentile lies within the panel, above it, or cannot be placed and why, how to report it, and whether more isolates, a wider panel or re-reading would help. It is the software of the article **Counts at the highest tested concentration show whether MIC90 lies within the dilution panel and whether more isolates or wider panels help** (Kochanowski M).

- **Calculator, no installation:** <https://maciejkochanowski.github.io/panel-mic/>. One web page for counts of one group or a pasted table of many groups. It also works offline: save `docs/index.html` and open it in any browser. Nothing you enter leaves your computer.
- **Python package and command line:** for tables of raw MIC readings (CSV or Excel). Panel-MIC counts A and M itself, gives the decision, the report and the next step in the words of the calculator, and adds the sample value with its 95% interval.
- **User guide:** [docs/GUIDE.md](docs/GUIDE.md) takes you step by step from the readings to the report, on the page and on the command line, with the output columns, the reasons for refused groups and the design effect.

## Install

Python 3.11 to 3.13:

```sh
python -m pip install "panel-mic[excel] @ git+https://github.com/maciejkochanowski/panel-mic"
panel-mic --version
```

Or install a released wheel: `python -m pip install "panel_mic-3.0.0-py3-none-any.whl[excel]"`. The only required dependency is SciPy; `[excel]` adds openpyxl for `.xlsx` files. `python -m panel_mic` works in place of `panel-mic`.

## Quick start: a laboratory table

A table with one row per isolate and drug (CSV or Excel):

```
species,drug,panel,isolate,mic
C. jejuni,CIP,EU,i001,0.25
C. jejuni,CIP,EU,i002,>16
C. jejuni,CIP,EU,i003,8
```

and the concentrations each panel tests (mg/L), declared once:

```json
{"EU": {"CIP": [0.12, 0.25, 0.5, 1, 2, 4, 8, 16]}}
```

```sh
panel-mic analyse isolates.csv --panels panels.json --unit-column isolate --iid --table results.tsv
```

The text output lists each group, and `results.tsv` (opens in Excel) gives one row per group and percentile with n, A, M, the decision, the report, the next step, the sample value and its interval. `examples/lab/` has complete tables to try.

## What the output means

```
C. jejuni, streptomycin, Spain 2016
MIC90 within the panel at 16 mg/L (n = 161, A = 6, M = 0)
  Report as: 2 mg/L (95% interval 1 to 2 mg/L)
  Next step: none
```

| Decision | Meaning | Report as |
|---|---|---|
| within the panel | the population percentile lies at or below U | the sample value with its 95% interval |
| above the panel | the population percentile lies above U | >U |
| unresolved: too few isolates | n is below 36 (MIC90), 72 (P95) or 368 (P99); no panel can help | the sample value for the n isolates, with the number of isolates needed |
| unresolved: readings above U | n is large enough, but too many readings are above or unclear at U | not determined; more isolates, a wider panel or re-reading may help |

The five requests `examples/json/table4_*.json` reproduce the five worked examples of Table 4 of the article, one for each outcome: `panel-mic analyse examples/json/table4_within_spain_2016_STR.json`.

## Counting rules for tables

- A reading is counted at U as **above** (`>16` on a panel ending at 16 mg/L), **unclear** (`>=16`, or `>8`: it may lie on either side of U) or **at or below U** (any reading up to 16, including `<=0.25`). A numeric reading means the tested interval up to that concentration.
- **Empty and missing readings** (empty, `NA`, `ND`, `NT`, `-`) are not readings: they are left out of n and reported as `missing_readings`.
- `--unit-column isolate` counts each isolate once per group: the first row is kept, chosen before its reading is examined, and later rows are reported as removed duplicates. Count isolates from the same animal, flock or batch once.
- `--iid` declares that the isolates of each group are independent and representative. Panel-MIC does not check this and gives no decision without it (only the counts and the sample value).
- `--design-effect D` is for isolates that still cluster by farm, flock or region. It corrects the decision: n and the counts are divided by D for within the panel and by 1 + 1.2 (D − 1) for above the panel (D from 1 to 100; exact rule at D = 1), and the output gives the effective n (n/D). The numbers of isolates in the next steps remain isolates to test. The calculator page has the same field.
- `--by source --by year` splits groups further. Wide tables need `--wide` and one `--drug-column` per drug; `--sheet` chooses an Excel sheet. Readings may carry mg/L or µg/mL, and decimal commas are accepted in semicolon-separated files.
- Readings that cannot be parsed, readings off the declared panel, undeclared panels and inconsistent combination components are refused with a named reason; the other groups stay in the output. Declare the physical panel; do not infer it from the highest reading.
- `--json` gives the full result, `--output` writes it to a new file; existing files are never overwritten. Each group and percentile is tested separately, without correction for multiple testing.

## One percentile at one concentration

`panel-mic certify request.json` decides whether a percentile lies at or below a given tested concentration, from a JSON request (`examples/json/certify_bdq.json`). The same rule is available in Python:

```python
from panel_mic import Reference, report, certify
r = Reference([0.25, 0.5, 1, 2, 4, 8, 16], [3, 16, 118, 16, 2, 0, 0, 6], iid=True)
print(report(r, 0.9)['report_as'])      # 2 mg/L (95% interval 1 to 2 mg/L)
print(certify(r, 16, 0.99)['decision'])  # above the panel
```

JSON requests and the Python API are described in [docs/API.md](docs/API.md).

## Method and verification

The rule uses exact two-sided 95% (Clopper-Pearson) limits for the share of the population above U, with unclear readings counted against whichever conclusion is tested; it is equivalent to asking where the distribution-free interval for the population percentile lies. [docs/METHOD.md](docs/METHOD.md) gives the rule, the minimum numbers of isolates, the interval and the assumptions. The tests compare the rule with a separate Clopper-Pearson implementation for every n from 1 to 1,000, check the calculator's stored thresholds against the package, check that the interval and the decision agree, and check the design-effect decisions against the corrected formula (n/D for within the panel, n/(1 + 1.2 (D − 1)) for above it). Run them with `python -m pytest` after installing `.[dev,excel]`.

The decisions hold for independent, representative isolates and correct readings. MIC percentiles do not establish ECOFFs, susceptibility categories or treatment choices. Research use only.

## The calculator page

`docs/index.html` is the calculator of the article (S1 File), served by GitHub Pages from the `docs` folder. `tools/build_page.py` computes its thresholds with Panel-MIC and checks each one against `certify` on both sides, for every n from 1 to 5,000 (`python tools/build_page.py docs/index.html`, about ten minutes).

## Citation and licence

Cite the release you used and the article (see `CITATION.cff`). MIT licence (`LICENSE`); data notices in `NOTICE.md`; changes in `CHANGELOG.md`.
