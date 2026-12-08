# Panel-MIC user guide

Suppose you tested 161 *Campylobacter jejuni* isolates against streptomycin on a panel whose top well is 16 mg/L, and six of them grew in every well. Sorted, the readings put the MIC90 at 2 mg/L. Can you report that as the MIC90 of the population? And when the answer is no, would more isolates or a wider panel help? Panel-MIC answers both questions from three counts at the top of the panel.

You can use it in two ways. The calculator page needs only the counts and runs in any browser. The `panel-mic` command reads a table of raw MIC readings, does the counting for you and adds the sample MIC90 with its interval.

- [Counting n, A and M](#counting-n-a-and-m)
- [The calculator page](#the-calculator-page)
- [Many groups at once](#many-groups-at-once)
- [Raw readings on the command line](#raw-readings-on-the-command-line)
- [What to do with each result](#what-to-do-with-each-result)
- [Isolates that cluster by farm or region](#isolates-that-cluster-by-farm-or-region)
- [When a group is refused](#when-a-group-is-refused)
- [Reference](#reference)
- [Questions](#questions)

## Counting n, A and M

![Five isolates on a panel from 0.25 to 16 mg/L, with their readings and the counts each one enters](img/wells.png)

Everything is counted at U, the highest concentration the panel tested for the drug. In the figure U is 16 mg/L.

n is the number of isolates with a reading, so all five isolates in the figure count in n. A counts the readings definitely above U: isolate 3 grew in every well and reads `>16`. M counts the readings that could lie on either side of U. Isolate 4 grew up to 8 mg/L, but its 16 mg/L well cannot be read, so its MIC is 16 or higher (`>=16`). Isolate 5 was tested on an older panel that stopped at 8 mg/L, and `>8` says nothing about 16. A skipped or trailing top well also goes into M. Every other reading, including `<=0.25` and a reading of exactly 16, counts only in n.

> [!WARNING]
> Take U from the plate layout or the panel declaration, never from the highest MIC in your data. The decision is about U, and a group whose readings all stop below the top of the panel still has the panel's U.

Count each isolate once. Isolates from the same animal, flock or batch are one isolate for this purpose, and isolates without a reading are left out of n. If the group was tested on panels with different top concentrations, split it by panel.

The decision assumes independent isolates that represent the population you describe. When isolates still cluster by farm, flock or region, use a [design effect](#isolates-that-cluster-by-farm-or-region).

## The calculator page

Open the calculator at <https://maciejkochanowski.github.io/panel-mic/>. To work offline, save `docs/index.html` and open the file in any browser. Nothing you type leaves your computer.

Type the counts under **One group**: n, A, M and U. U and the group name are optional, but with U the results name the concentration. The results appear as you type. Leave **Confidence** at 95% unless your protocol uses 90%, and leave **Design effect** at 1 for independent isolates.

![The calculator with the streptomycin group: 161 isolates, 6 of them above 16 mg/L](img/page_one_group.png)

Each row is one percentile. For streptomycin, MIC90 lies within the panel. The page does not see the readings, so instead of a value it asks you to report the sample MIC90 with its 95% interval (the note below shows how to get them). P95 is unresolved because 6 readings above 16 mg/L are too many for 161 isolates. Its next step names both ways out: a panel reaching higher would settle it if at least 4 of the 6 read at or below its top, and so would 1,265 isolates at the same share. P99 lies above the panel, and you report it as >16 mg/L.

The last two columns are the thresholds for this n. With 161 isolates, MIC90 stays within the panel while A + M is 8 or less, and it is above the panel once A reaches 25. "none" means that no count gives that decision at this n.

> [!NOTE]
> To get the sample MIC90 yourself, sort the n readings from lowest to highest and take the one at rank ⌈0.9n⌉, here the 145th of 161. The 95% interval runs from the reading at rank L to the one at rank H, which for n = 161 are the 137th and the 153rd ([METHOD.md](METHOD.md) gives the formula). For streptomycin this gives 2 mg/L (95% interval 1 to 2 mg/L). The command line does all of this for you.

Below the table, the decision map puts the group on the map of Fig 2 of the article:

![Decision maps for MIC90, P95 and P99 of the streptomycin group](img/page_map.png)

The horizontal axis is the number of isolates on a log scale, and the vertical axis is the readings above U or unclear per 100 isolates. Blue means within the panel, grey above it and white unresolved; the black dot is your group. The dotted line marks the fewest isolates that can ever place the percentile within the panel: 36 for MIC90, 72 for P95 and 368 for P99. In the P95 map the dashed line runs to where the same share of readings would end up with more isolates, at 1,265. If a group has unclear readings, a line runs down from the dot to an open circle at the share definitely above U. The percentile is then within the panel only if the dot is in the blue zone, and above it only if the circle is in the grey zone. The **y-axis** menu zooms in to 0 to 15%.

**Copy link to this result** gives you an address that reopens the page with the same numbers, which is handy for a lab notebook or an email to a colleague. **Print** prints the page.

## Many groups at once

A monitoring report has dozens of groups. Paste them under **Many groups**, one per line, with the columns group, n, A, M and, if you have it, U in mg/L. The quickest way is to copy the block from a spreadsheet together with its header row:

```
group,n,A,M,U
STR Spain 2016,161,6,0,16
CIP Spain 2016,161,19,0,16
CHL pork 2007,33,0,0,32
```

Commas, semicolons and tabs all work as separators. With a header, the columns can come in any order; without one, they must come in the order above. Press **Decide**. To try it first, **Load the five groups of Table 4** fills in the worked examples of the article.

![Five groups pasted and decided](img/page_many_groups.png)

The summary at the top counts the groups with each outcome for each percentile. The table below it shows every group's decisions and the next step for MIC90. A line the page cannot read is listed with its line number and the reason, and the other lines are still decided.

**Copy table for Excel** and **Download CSV** give everything for all three percentiles, including the reporting phrases and next steps for P95 and P99. Further down the page, **Download thresholds (CSV)** gives the thresholds for every n from 1 to 5,000 at both confidence levels; Table 2 of the article lists selected rows.

The page takes up to 5,000 isolates per group and one design effect per batch. Use the command line for larger groups, and run groups with different design effects as separate batches.

## Raw readings on the command line

If you have the individual MIC readings, `panel-mic` counts A and M for you, works out the sample percentile and its interval, and writes the results to a table that opens in Excel.

### Install

You need Python 3.11, 3.12 or 3.13. On Linux or macOS:

```
python3 -m pip install "panel-mic[excel] @ git+https://github.com/maciejkochanowski/panel-mic"
panel-mic --version
```

On Windows, install Python from <https://www.python.org/downloads/> and tick **Add python.exe to PATH** in the installer. Then, in PowerShell:

```powershell
py -m pip install "panel-mic[excel] @ git+https://github.com/maciejkochanowski/panel-mic"
py -m panel_mic --version
```

Installing from GitHub needs Git. Without it, download `panel_mic-3.0.0-py3-none-any.whl` from the release page and run `py -m pip install "panel_mic-3.0.0-py3-none-any.whl[excel]"`. The `[excel]` part adds support for `.xlsx` files. If the shell cannot find `panel-mic`, type `python -m panel_mic` instead (`py -m panel_mic` on Windows).

The examples below use the files in `examples/` and are run from the repository folder.

### Prepare the table

The simplest layout has one row per isolate and drug, saved as CSV or `.xlsx`:

```
species,drug,panel,isolate,mic
C. jejuni,CIP,EU,i001,0.25
C. jejuni,CIP,EU,i002,>16
C. jejuni,CIP,EU,i003,8
```

species, drug and mic are required. Add a panel column, because the panel file below is looked up by it, and an isolate identifier, so that each isolate is counted once. Each combination of species, drug and panel is one group, and `--by` splits groups further, for example by source or year. The [reference](#columns-of-your-table) lists the other column names that are accepted.

If your laboratory system exports one row per isolate with a column for each drug, keep that layout and name the drug columns: `--wide --drug-column TET --drug-column CIP`. `examples/lab/wide_readings.csv` is a table of this kind.

Write the readings as the laboratory system prints them. `0.5`, `<=0.25`, `>16` and `>=16` are understood with or without a unit, and so are `≤`, `≥` and a decimal comma. Empty cells and `NA`, `ND`, `NT` or `-` mean no reading; those rows are left out of n and reported as missing. [How readings are read](#how-readings-are-read) has the full list.

> [!TIP]
> From Excel, save as `.xlsx` or as "CSV UTF-8"; old `.xls` files are not read. In a comma-separated file a decimal comma splits the cell, so quote such readings or use semicolons. A number such as `1,024` is refused because the comma could be a thousands separator or a decimal mark: write `1024`.

### Declare what each panel tested

U comes from a small JSON file that lists every concentration each panel tested for each drug, in mg/L, from lowest to highest:

```json
{"CMV4AGNF": {"TET": [4, 8, 16, 32],
              "CIP": [0.015, 0.03, 0.06, 0.125, 0.25, 0.5, 1, 2]}}
```

Names are matched without regard to case. Every reading must lie on its panel: `>32`, `32` and `<=4` need 32 and 4 in the list, otherwise the group is refused with `READING_NOT_ON_PANEL`. The printed forms of the twofold series below 0.25 mg/L count as the same concentration (0.12 and 0.125, 0.06 and 0.0625, 0.015 and 0.016). If your table has no panel column, declare the concentrations under the empty name `""`.

### Run it

```sh
panel-mic analyse examples/lab/narms_batch_demo.csv --panels examples/lab/narms_batch_demo_panels.json --iid --percentile 0.9 --table results.tsv
```

```text
Panel-MIC 3.0.0

Salmonella | TET | CMV4AGNF
ANALYSED; n = 30 readings; empty or missing readings not counted: 0; duplicates removed: 0
MIC90 above the panel at 32 mg/L (n = 30, A = 15, M = 0)
  Report as: >32 mg/L
  Next step: only concentrations well above 32 mg/L would locate it

Salmonella | CIP | CMV4AGNF
ANALYSED; n = 30 readings; empty or missing readings not counted: 0; duplicates removed: 0
MIC90 unresolved (too few isolates) at 2 mg/L (n = 30, A = 0, M = 0)
  Report as: 0.25 mg/L for the 30 isolates tested; population MIC90 not determined (36 isolates needed)
  Next step: test at least 6 more isolates (enough only if all of them read at or below U); a wider panel cannot help
...
```

Each group starts with its name (species, drug, panel and any `--by` values) and a status. ANALYSED means the group was decided. IID_NOT_DECLARED means you left out `--iid`: you get the counts and the sample value but no decision, because the decision rests on independent, representative isolates, which only you can vouch for. REFUSED means the group could not be read; the reason is on the next line, and [When a group is refused](#when-a-group-is-refused) says what to do. Then comes one block per percentile with the decision, the counts at U, the phrase for your report and the next step. Leave out `--percentile 0.9` to get P95 and P99 as well.

`--table results.tsv` writes the same results as a tab-separated file with one row per group and percentile, ready for Excel; the [reference](#columns-of-the-results-table) explains each column. Panel-MIC never overwrites a file, so give it a new name each time. The command ends with exit code 0 when every group was read and 2 otherwise, which a script can check.

The repository has two more example tables. `examples/lab/ambiguous_readings.csv` has unclear and missing readings and an isolate entered twice:

```sh
panel-mic analyse examples/lab/ambiguous_readings.csv --panels examples/lab/ambiguous_panels.json --unit-column isolate --by source --iid --percentile 0.9
```

```text
Panel-MIC 3.0.0

Synthetic example | TET | DEMO | source=demo
ANALYSED; n = 4 readings; empty or missing readings not counted: 1; duplicates removed: 1
MIC90 unresolved (too few isolates) at 4 mg/L (n = 4, A = 1, M = 1)
  Report as: >4 mg/L for the 4 isolates tested; population MIC90 not determined (70 isolates needed)
  Next step: test at least 66 more isolates (enough only if all of them read at or below U); a wider panel cannot help
...
```

Isolate i05 has two rows. With `--unit-column isolate` only its first row is used, and that row is empty, so i05 counts as a missing reading and its second row as a removed duplicate. Panel-MIC picks the first row before it looks at the reading, so the choice cannot favour one result over another. `>=4` on a panel ending at 4 is unclear, hence M = 1.

`examples/lab/wide_readings.csv` has one column per drug:

```sh
panel-mic analyse examples/lab/wide_readings.csv --panels examples/lab/narms_batch_demo_panels.json --wide --drug-column TET --drug-column CIP --unit-column isolate --iid --percentile 0.9
```

```text
Panel-MIC 3.0.0

Salmonella | TET | CMV4AGNF
ANALYSED; n = 10 readings; empty or missing readings not counted: 0; duplicates removed: 0
MIC90 unresolved (too few isolates) at 32 mg/L (n = 10, A = 2, M = 0)
  Report as: >32 mg/L for the 10 isolates tested; population MIC90 not determined (70 isolates needed)
  Next step: test at least 60 more isolates (enough only if all of them read at or below U); a wider panel cannot help

Salmonella | CIP | CMV4AGNF
ANALYSED; n = 9 readings; empty or missing readings not counted: 1; duplicates removed: 0
...
```

## What to do with each result

| Result | What to report | What to do next |
|---|---|---|
| within the panel | the sample value with its 95% interval | nothing |
| above the panel | >U | only a panel reaching well above U would give a value |
| unresolved: too few isolates | the sample value, marked as describing the isolates tested | test more isolates; a wider panel cannot help |
| unresolved: readings above U | not determined | a wider panel or more isolates, as the next step says |
| unresolved, and the unclear readings decide | not determined until they are resolved | re-read or retest the isolates with unclear readings |

The five worked examples of Table 4 of the article cover every outcome, and each is in `examples/json/`. Run one with, for example:

```sh
panel-mic analyse examples/json/table4_readings_above_U_spain_2016_CIP.json --percentile 0.9
```

```text
Panel-MIC 3.0.0
C. jejuni, ciprofloxacin, Spain 2016
MIC90 unresolved (readings above U) at 16 mg/L (n = 161, A = 19, M = 0)
  Report as: not determined: 19 of 161 readings above 16 mg/L
  Next step: more isolates or a wider panel. A panel reaching higher places MIC90 within it if at least 11 of the 19 readings above 16 mg/L read at or below its highest concentration. At an unchanged share of 11.8% (limit 10%), more isolates would not place it within the panel, and 1,255 isolates or more would show it lies above
...
```

### Within the panel

Streptomycin (`table4_within_spain_2016_STR.json`; n = 161, A = 6). The population MIC90 lies at or below U, and Panel-MIC gives `2 mg/L (95% interval 1 to 2 mg/L)`. In a report: MIC90 2 mg/L (95% interval 1 to 2 mg/L; n = 161). Keep the interval, because the decision rests on it: its upper end lies at or below U.

### Above the panel

Nalidixic acid (`table4_above_spain_2016_NAL.json`; n = 161, A = 119). The MIC90 lies above the highest concentration tested. Report `>64 mg/L` with n. Only a panel reaching well above 64 mg/L would locate it.

### Unresolved: too few isolates

Chloramphenicol in pork chops, NARMS 2007 (`table4_too_few_narms_2007_CHL.json`; n = 33, no reading above 32 mg/L). Below 36 isolates no count on any panel can place MIC90 within the panel (72 for P95 and 368 for P99), so a wider panel will not help. Panel-MIC reports `8 mg/L for the 33 isolates tested; population MIC90 not determined (36 isolates needed)` and asks for at least 3 more isolates. Those 3 are enough only if all of them read at or below U. If you give the sample value in a report, say that it describes the isolates tested and not the population.

### Unresolved: readings above U

Ciprofloxacin (`table4_readings_above_U_spain_2016_CIP.json`; n = 161, A = 19), the run shown above. Here 161 isolates are plenty, but too many grew at 16 mg/L. Report `not determined: 19 of 161 readings above 16 mg/L`. The next step compares the two remedies: a panel reaching higher places MIC90 within it if at least 11 of the 19 read at or below its new top, while more isolates at the same share (11.8%, above the 10% limit for MIC90) would not; 1,255 isolates or more would show that MIC90 lies above the panel.

### Unresolved because of unclear readings

Ethionamide, CRyPTIC laboratory 10 (`table4_unclear_cryptic_ETH.json`; n = 767, A = 48, M = 82). The 48 definite readings above 8 mg/L are few enough on their own; the 82 unclear ones decide. Panel-MIC labels the result unresolved (readings above U), because unclear readings count against a decision until they are resolved. Report `within only after the unclear readings are resolved`, then re-read or retest those 82 isolates: MIC90 is within the panel if at most 12 of them turn out above 8 mg/L.

Whatever the outcome, give n and U with the result, and state the confidence level and any design effect in your methods.

## Isolates that cluster by farm or region

Isolates from the same farm, flock or region tend to resemble each other, so 100 isolates from five farms carry less information than 100 isolates from a hundred farms. Treated as independent, they make a decision look more certain than it is. The design effect D corrects the decision for this: n and the counts are divided by D when deciding whether the percentile is within the panel, and n and the readings above U by 1 + 1.2 (D − 1) when deciding whether it is above. In every clustered scenario checked for the article, this kept the chance of a wrong decision within what the confidence level allows. Type D in **Design effect, D** on the page, or add `--design-effect D` on the command line:

```sh
panel-mic analyse examples/json/table4_within_spain_2016_STR.json --percentile 0.9 --design-effect 1.65
```

```text
Panel-MIC 3.0.0
C. jejuni, streptomycin, Spain 2016
MIC90 within the panel at 16 mg/L (n = 161, A = 6, M = 0; design effect 1.65, effective n = 97.58)
  Report as: 2 mg/L (95% interval 1 to 4 mg/L)
  Next step: none
...
```

At D = 1.65 the streptomycin MIC90 is still within the panel, but its interval widens to 1 to 4 mg/L; at D = 3.69 it becomes unresolved. At D = 1.65 the MIC90 of 161 isolates is within the panel when at most 6 readings are above or unclear at U, and above it when at least 28 are above U; at D = 3.69 the numbers are 1 and 35. The thresholds and the numbers of isolates in the next steps are still isolates to test, not effective isolates.

To estimate D, take the number of isolates nᵢ from each cluster i and the intra-cluster correlation ρ: D = 1 + (Σnᵢ²/n − 1)ρ. Twenty isolates from twenty farms give D = 1, and twenty from four farms, five from each, give D = 1 + 4ρ. In the NARMS retail-meat data of the article, clustering by state gave a median design effect of 1.65.

If you do not know ρ, raise D on the page until the decision changes. The largest D at which it still holds is the decision's margin against clustering. A larger D can only make a decision unresolved; it never moves a group between within the panel and above the panel. A decision that still holds at the largest D you find plausible will survive clustering of that size.

## When a group is refused

A refused group stays in the output with status REFUSED and a reason, and the other groups are still decided. A number after a colon counts the readings with that problem; for `INCONSISTENT_OR_MISSING_SECOND_COMPONENT` it is always 1.

| Reason | What it means | What to do |
|---|---|---|
| `UNPARSEABLE_READING` | a reading is not a number with an optional sign, unit or second component, or it is ambiguous, like `1,024` | correct the reading ([how readings are read](#how-readings-are-read)) |
| `READING_NOT_ON_PANEL` | a reading is not a concentration of the declared panel | check the reading, or the panel file of this group |
| `PANEL_NOT_DECLARED` | the panel file has no entry for this panel and drug | add it, with the names as in the table |
| `INVALID_DECLARED_PANEL` | the declared concentrations are not numbers, lie outside 10⁻⁶ to 10⁶ mg/L, or are less than 1.15-fold apart | declare the concentrations as tested |
| `concentrations must be nonempty, strictly increasing and distinct` | the declared list is empty, out of order or repeats a value | list the concentrations from lowest to highest, once each |
| `INCONSISTENT_OR_MISSING_SECOND_COMPONENT` | in a combination, some readings have a second component and some do not, or they are not in one ratio | write every reading of the group the same way |
| `INVALID_SECOND_COMPONENT` | the second component of a combination is not a positive finite number | correct the reading |
| `MISSING_SPECIES_OR_DRUG` | a row has no species or drug | fill it in or remove the row |
| `MISSING_STRATUM` | a row has an empty value in a `--by` column | fill it in or remove the row |
| `MISSING_UNIT` | with `--unit-column`, a row has no isolate identifier | fill it in |
| `NO_READINGS` | every row of the group is missing | nothing to decide |

Some problems stop the whole run with a message and exit code 2: a required column is missing, a column name appears twice, a row has more or fewer fields than the header, a `--by` or `--unit-column` column does not exist, `--wide` is given without `--drug-column`, a unit is not supported, the file is not UTF-8 or is an `.xls` file, or an output file already exists.

## Reference

### Command-line options

| Option | Use |
|---|---|
| `--panels FILE` | the panel file; required for a table |
| `--iid` | declares that the isolates are independent and representative; without it there is no decision. Panel-MIC does not check this. |
| `--unit-column isolate` | counts each isolate once per group; the first row is kept, chosen before its reading is looked at, and later rows are reported as removed duplicates |
| `--by source` | splits groups by a further column; repeat for several (`--by source --by year`) |
| `--percentile 0.9` | one percentile; repeat for several; by default 0.9, 0.95 and 0.99 |
| `--design-effect D` | corrects for clustered isolates, D from 1 to 100: n and the counts are divided by D for within the panel and by 1 + 1.2 (D − 1) for above the panel |
| `--wide`, `--drug-column TET` | a table with one column per drug; one `--drug-column` per drug |
| `--sheet NAME` | the Excel sheet to read; by default the first sheet |
| `--table FILE.tsv` | writes the results table |
| `--output FILE` | writes the text, or with `--json` the full result, to a file |
| `--json` | the full result as JSON, including the readings of each group in every panel interval |

### Columns of your table

| Column | Required | Accepted names (any case) | Content |
|---|---|---|---|
| species | yes | `species`, `organism` | the organism |
| drug | yes | `drug`, `antimicrobial`, `agent`, `antibiotic` | the drug, named as in the panel file |
| mic | yes | `mic` | the reading as printed |
| panel | recommended | `panel`, `plate` | the panel, named as in the panel file |
| isolate | recommended | any name, given with `--unit-column` | the isolate identifier |
| grouping columns | optional | any names, given with `--by` | for example source or year |
| unit | optional | `mic_unit`, `mic_units`, `concentration_unit`, `unit`, `units` | mg/L, µg/mL, ug/mL or mcg/mL in every row |

Other columns are ignored.

### How readings are read

| Reading | Means |
|---|---|
| `0.5`, `0,5`, `0.5 mg/L` | an MIC of 0.5 mg/L, that is, above the next lower concentration and at most 0.5 |
| `<=0.25`, `≤0.25`, `<0.25` | at or below 0.25 mg/L; `<` is read as `<=` |
| `>16` | above 16 mg/L, and so above U when U is 16 |
| `>=16`, `≥16` | 16 mg/L or higher, and so unclear when U is 16 |
| `>8` on a panel whose U is 16 | above 8 mg/L, possibly at or below 16: unclear |
| `4/2` | a combination; the first component is read, and the second must be the same, or in the same ratio, in every reading of the group |
| empty, `NA`, `N/A`, `ND`, `NT`, `-`, `--`, `.`, `null`, `none` | no reading: left out of n and reported as missing |

A unit after the reading may be mg/L, µg/mL, ug/mL or mcg/mL; µg/mL and mg/L are the same.

### Columns of the results table

| Column | Content |
|---|---|
| `species`, `drug`, `panel` | the group |
| `strata` | the `--by` columns and their values, for example `{"source": "demo"}` |
| `n` | readings counted |
| `n_input_rows` | rows of the group in the table |
| `missing_readings` | rows without a reading, not counted in n |
| `duplicates_removed` | later rows of an isolate already counted (with `--unit-column`) |
| `status` | ANALYSED, IID_NOT_DECLARED or REFUSED |
| `reason` | why the group was refused |
| `iid_declared` | whether `--iid` was given |
| `quantile`, `p` | MIC90 and 0.9, P95 and 0.95, P99 and 0.99 |
| `threshold`, `unit` | U and its unit |
| `A`, `M`, `possible` | readings above U, unclear at U, and their sum A + M |
| `design_effect` | D, 1 unless `--design-effect` was given (the text output also shows the effective n, n / D, used for within the panel) |
| `decision` | within the panel, above the panel or unresolved |
| `unresolved_type` | too few isolates or readings above U |
| `verdict` | the decision as a code: INSIDE, ABOVE or UNDECIDED |
| `report_as` | the phrase for the report |
| `next_step` | what would resolve the result, or none |
| `sample` | the sample percentile X(⌈np⌉), empty if an unclear reading could change it |
| `interval_lower`, `interval_upper` | the ends of its 95% interval as panel labels (`>32` beyond a panel ending at 32), empty when an end is open |
| `p_above` | P(X ≥ A) for X ~ Binomial(n, 1 − p); the percentile is above the panel when this is below α (0.025 at two-sided 95%); empty when D > 1 |
| `p_inside` | P(X ≤ A + M); the percentile is within the panel when this is at most α; empty when D > 1 |
| `software_version` | the Panel-MIC version |

## Questions

**Why not simply check whether the sample MIC90 is at or below U?** A sample MIC90 can lie within the panel while the population MIC90 cannot be placed there with confidence. With 33 isolates and none above U the sample MIC90 is a tested concentration, yet 36 isolates are the fewest that can place the population MIC90 within the panel.

**Can I decide many drugs and groups at once?** Yes. Each group and percentile is decided on its own, without correction for multiple testing, as in a surveillance report that gives one value per drug.

**Does the MIC90 tell me susceptibility, an ECOFF or a treatment?** No. It describes the MICs of the population sampled. ECOFFs, susceptibility categories and treatment choices need other methods.

**Can I use 90% instead of 95%?** Yes, if your protocol says so. Choose 90% on the page, or set `alpha` to 0.05 in a JSON request or in Python ([API.md](API.md)); the command line for tables uses 95%. The fewest isolates then fall to 29 for MIC90, 59 for P95 and 299 for P99.
