# Changes

## After 3.1.4 (repository only, no change to the package)

- `.github/workflows/paper-archive.yml` archives with the reproducibility package of the article the Docker image that its `Dockerfile` builds, ready to load (`panel-mic-paper_<version>_docker_linux-amd64.tar.gz`). The saved image is loaded again and a standard run of `reproduce.py` is made in it; nothing is archived if an output differs or a script fails.

## 3.1.4 (2026-12-23)

The decisions, the thresholds, the sample values, the intervals and the next steps are those of 3.1.3. The texts follow the present version of the article, and the calculator page has the two planning functions of the article.

### Changed

- The text to paste (report, page and workbook), the README, which PyPI shows as the description of the package, the guide and `docs/METHOD.md` name the article as "A rule for deciding whether the MIC90 of a bacterial population lies within the dilution panel". 3.1.3 gave an earlier title.
- The texts no longer refer to tables, figures and appendices of the article by number, which changed with the article. The lines of the report marked "Table 4 wording" are marked "Full wording", the two workbook columns "Report as (wording of Table 4)" and "Next step (wording of Table 4)" are "Report as (full wording)" and "Next step (full wording)", and the terms, the key of the figures and the help of the command line name the article without a number.
- The rule is called the top-well rule, as in the article (before: the counting rule).
- The example files `examples/json/table4_*.json` are `examples/json/outcome_*.json`, one for each outcome of the rule. Their contents are the same.

### New on the calculator page

- "Number of isolates for a new study": for an expected share of the population above U, the fewest isolates from which every larger number, up to 5,000, places the percentile on its side of U with a probability of at least 80%, 90% or 95%.
- Under an unresolved result of one group: the probability that two, three or five times as many isolates in total place the percentile within the panel or above it (beta-binomial distribution of the added readings above U, Jeffreys prior, independent isolates).
- The section Method describes both and gives the error of a second decision on the same group.

### Repository

- Two tests of the page wait for their condition as a function; as text, the content security policy of the page refused it whenever the condition was not met at the first look.
- `tools/zenodo_release.py` finds the latest version of the record from the concept DOI that `CITATION.cff` cites (the public address of the concept record leads to it) and no longer takes `--record`, the ID of one version: the job zenodo of the release of 3.1.3 failed because that ID named version 3.0.0, which was deleted from Zenodo, and Zenodo timed out on the latest version of a deleted version. A read or a deletion that Zenodo's gateway answers with HTTP 502, 503 or 504 is sent again, up to three times, as an upload already was; a deletion answered 404 after such an answer counts as done.
- `.github/workflows/zenodo-release.yml`, run by hand, archives a published release on Zenodo from the files attached to it, for a release whose job zenodo failed after the files went to the GitHub release and to PyPI.
- `.github/workflows/paper-archive.yml` takes the record from the DOI that `paper/CITATION.cff` cites (none: a new record) and no longer has the input `record`.

## 3.1.3 (2026-12-21)

The decisions, the thresholds, the sample values, the intervals and the words of the report are those of 3.1.2. The README, which PyPI shows as the description of the package, names the article by its title.

### Changed

- `README.md` names the article as "The top-well rule cuts errors in placing the MIC90 of a bacterial population from 6–48% of samples to under 1%"; the README of 3.1.2 still gave the earlier title.
- The README, the user guide and the package metadata name Python 3.14 among the supported versions; the tests have run on Python 3.14 since 3.1.2.
- `CITATION.cff` and the Zenodo metadata give the full address of the institute: Department of Bacteriology and Bacterial Animal Diseases, National Veterinary Research Institute, 57 Partyzantów Avenue, 24-100 Puławy, Poland.
- The tests of column names that Panel-MIC does not know use German column names, and the tests of Windows-1250 files use Czech letters, as sample text.

### Repository

- `tools/zenodo_release.py` sends an upload again, up to three times, when Zenodo's gateway answers it with HTTP 502, 503 or 504, and `publish` takes over an unpublished draft that an earlier run left: it finds the draft among the versions of the record and removes its files, after which Zenodo gives the same draft as the new version (before, Zenodo refused the new version with "Please remove all files first"). If Zenodo still refuses, the error says to discard the draft on Zenodo.
- The calculator page of 3.1.2 (`docs/index.html`) was built with Python 3.13.18; the page of 3.1.1 was built with Python 3.12. The page therefore holds the two messages that the JSON reader of Python 3.13 gives for a comma before the end of an array or of an object (`comma_array`: "Illegal trailing comma before end of array", `comma_object`: "Illegal trailing comma before end of object"), where the page of 3.1.1 held `null` for both. Nothing else in the page differs beyond the version and the title of the article.

## 3.1.2 (2026-12-21)

The decisions, the thresholds, the sample values, the intervals and the words of the report are those of 3.1.1. The reference to the article in the text to paste carries the article's title.

### Changed

- The text to paste (report, page and workbook) names the article as "The top-well rule cuts errors in placing the MIC90 of a bacterial population from 6–48% of samples to under 1%". 3.1.1 gave the earlier title, "Counts at the highest tested concentration show whether MIC90 lies within the dilution panel and whether more isolates or wider panels help".

### Repository

- `.github/workflows/paper-archive.yml`, run by hand, archives the reproducibility package of the article (the folder `paper/` of the branch `paper` at one commit) on Zenodo, as a new record or as the next version of it; `tools/zenodo_release.py create` makes the first version of a new record.
- `SOURCE_MANIFEST.json` leaves out the reproducibility package (`paper/` and `.github/workflows/reproduce.yml`), so the branch `paper`, which holds the package source and the folder `paper/`, passes the same tests as `main`.
- `README.md` says where the reproducibility package of the article is: the folder `paper/` of the branch `paper`, archived on Zenodo (doi:10.5281/zenodo.25421184). `docs/METHOD.md` names it where it named the article's S2 File, which it replaced.
- The tests also run on Python 3.14, and the test workflow has read access to the repository only.

## 3.1.1 (2026-12-18)

The decisions, the thresholds, the sample values and the intervals are those of 3.1.0. Two next steps and the reading and writing of workbooks with lxml installed are corrected.

### Corrected

- The next step of a result above the panel said "only concentrations well above U would locate it". The counts show that the population percentile lies above U, not how far above. A panel reaching higher places it within the panel exactly when at least A + M - w of the A + M readings above or unclear at U read at or below its highest concentration, w being the largest count that is within the panel for n isolates, and the next step now says so, for example "a panel reaching higher places MIC90 within it if at least 111 of the 119 readings above 64 mg/L read at or below its highest concentration" (nalidixic acid, Table 4). At the threshold of the decision fewer than half of the readings above U may be enough: 25 of 53 for MIC90 with 400 isolates. When no count is within the panel for n isolates (w = -1), the next step says that no panel can place the percentile within it with fewer than the fewest isolates that allow it, for example 36 for MIC90. In the package and on the page.
- The lines of the report and the two workbook columns that give the words of Table 4 of the article were marked "Version 3.0.0 wording" and "(wording of version 3.0.0)"; they are now marked "Table 4 wording" and "(wording of Table 4)". For results that are not above the panel these words are those of 3.0.0, apart from the next correction. The explanation of "above the panel" in the report's terms no longer says "well above".
- The next step at an unchanged share (unresolved because of readings above U, and the projection for a group with too few isolates) says that N isolates or more would place the percentile within the panel or show that it lies above. 3.1.0 checked this only up to its search limit (5,000 isolates, or 2n for larger groups). The count at an unchanged share is rounded, so near the threshold the decision can hold at one number of isolates and fail at the next, and where it held at the limit itself, 3.1.0 named the start of that last stretch although larger groups failed again. For 13 readings above U in 142 isolates (MIC90), 3.1.0 said 4,997 isolates or more; at that share groups of 5,001 isolates and others up to 5,080 are unresolved, and the decision holds for every group only from 5,081 isolates on, so the next step now says that more than 5,000 isolates would be needed. Numbers of isolates above the limit are now checked, at the end of each run of equal rounded counts where the decision can fail, until a Chernoff bound on the tail probability behind the threshold shows that no larger group can fail (`wording._isolates_at_share` and `isolatesAtShare` on the page). For every number of isolates up to 5,000 and every count of these two branches (MIC90, P95 and P99; 95% and 90% confidence; no design effect), the number now equals the fewest isolates from which every group gives the decision, found by checking every group up to 20,000 isolates; it changed for 2,370, 584 and 2,872 of 281,590, 205,946 and 96,439 such cases at 95% confidence and for 1,589, 1,206 and 1,836 of 237,063, 173,645 and 81,805 at 90%. With design effects of 1.2, 1.65, 3, 7.169, 20 and 100 (every 11th number of isolates, 95% confidence) it agreed in every case as well. Numbers that held for every larger group do not change, such as 1,255 isolates for ciprofloxacin in Table 4. The page keeps its thresholds up to 15,000 isolates for this check; no case of these checks needed thresholds beyond 10,628 isolates.
- Workbooks are read and written with the same XML parser whether or not lxml is installed. openpyxl uses lxml when it is installed (as in Anaconda) and the standard library otherwise, and the two differ: with lxml the command line refused a workbook whose XML uses an undeclared namespace prefix, which the page reads, and wrote a CR inside a cell as &#13;, which readers keep, where the page writes a line end. Panel-MIC now sets OPENPYXL_LXML to False unless it is already set, which takes effect where openpyxl is imported after panel_mic, as on the command line, and writes every CR LF or lone CR inside a cell as LF, in the report workbook and in the panel template. With lxml installed, four tests that the page and the command line read and write workbooks alike failed and pass now. In the package.

### Documentation

- README and the guide say that native Sensititre SWIN exports are read, how their fields are used, and that the compact layout needs `--panel-name`.
- README and the guide say that the error of a decision holds for a number of isolates fixed in advance, not for a group enlarged after an unresolved result.
- docs/METHOD.md gives the number of NARMS groups checked against the article as 5,731 (it said 5,347).

### Release

- One code gives every distributed form: publishing the GitHub release v<version> runs `.github/workflows/release.yml`, which makes the source distribution, the wheel, the source archive of the tag and the Docker image for linux/amd64 and linux/arm64 from that tag and checks all of them before anything is published: the tests run against the installed wheel, the tests of the release run inside each image, and the Table 4 examples give the same output in both images and with the wheel without Docker. Only then are the files attached to the GitHub release, the wheel and the source distribution uploaded to PyPI, and all the files with their SHA-256 archived as the next version of the Zenodo record (`tools/zenodo_release.py`, which uses the Zenodo deposit API and checks the MD5 and size of each uploaded file before publishing). The calculator page is `docs/index.html` of the same code, served by GitHub Pages. A check that fails stops the release with nothing published.
- `docker/Dockerfile` takes the version and the SHA-256 of the wheel and the source distribution as build arguments, from `SHA256SUMS.txt`, instead of naming 3.1.0 and its files. `docker.yml` builds the image from the files that `release.yml` has just made, or, run by hand, from the files of a published release.
- README and the guide install the package from PyPI (`pip install "panel-mic[excel]"`).

## After 3.1.0 (tests only, no change to the package)

- The tests run on Windows: `.gitattributes` keeps the bytes of `docs/` (the page) as stored, the messages that name a path are compared with the path as the system writes it, and the golden reports and the reports of the guide, which hold the line To reproduce as a POSIX system writes it, are compared on Linux and macOS only. The output of the page scripts is read as UTF-8, and `tests/data/` is kept as stored.
- On Windows, openpyxl writes a sheet through et_xmlfile, which opens its temporary file in text mode, so a line end inside a cell of the command line's workbook is stored as CR LF. A reading that holds a CR LF (a line end inside a quoted field, copied into the sheets Problems and Report as it was read) then shows one more line end than in the workbook of the page. The decisions and every other cell are the same; the test compares these cells on Windows with each run of line ends as one.
- A JSON panel file whose text ends just after a `\uXXXX` escape (`"\u0041`): Python 3.11, 3.12 and the earlier releases of 3.13 say that the escape is invalid, as the page does; later releases of 3.13 say that the string is unterminated. Both refuse the file. The test that the page reads JSON panel files as the command line does uses this file only where the two say the same.

## 3.1.0 (2026-12-10)

The decisions, the thresholds, the sample values, the intervals and the words of `report_as` and `next_step` are those of 3.0.0, apart from the corrections listed below. This was checked against the 3.0.0 wheel on 913 inputs: generated tables and workbooks, JSON requests, `certify` on 3,000 random counts, the examples, the five requests of Table 4 and the commands of the guide. What changed is how the results are presented, how the input is given and how problems are explained.

### New

- One report for the command line and the calculator page. A header with the files and their SHA-256, the tested concentrations, the settings, the independence declaration and a line to reproduce the run; a summary with the decisions, the MIC90 of each group with its range tested and an overview figure; a work list; one section per group with its MIC distribution as a figure, the intervals of the percentiles, the decision and its check in words, a short next step, the words of 3.0.0 in lines marked "Version 3.0.0 wording", and what not to conclude; problems and notes; terms; text to paste (a methods sentence, the references and one line per result); the record of the run. It is written as text of at most 78 columns, as one self-contained HTML file for A4 (`--report FILE.html`, `--open` to open it) and as a workbook.
- `--table` writes by the extension of the file: `.tsv` the table of 3.0.0, `.csv` comma-separated (UTF-8 without BOM), `.xlsx` a workbook with the sheets Report, Distributions, Results, Problems and About.
- The calculator page reads tables of MIC readings (section From readings: the file, the columns, the tested concentrations, independence and settings) and gives the report, the CSV and the workbook byte for byte as the command line does for the same table and panels. Everything stays in the browser, and a Content-Security-Policy blocks network requests. Every word, rule, pattern and template the page shares with the package is taken from `panel_mic.shared` when the page is built. The counts sections keep their decisions and thresholds and have clearer wording.
- Panels can be declared as a table (CSV, TSV, TXT or XLSX: panel, drug, tested concentrations in mg/L) as well as in JSON. `panel-mic template` writes this table from the readings, with the concentrations left empty to be filled in from the plate layout. `panel-mic examples FOLDER` copies the example files.
- Reading: title rows above the column names (searched in the first 20 rows); MIC column names with a unit, such as `MIC (mg/L)` or `MIC, µg/mL`, and `mic value`, `mic result`, `result`; `.txt` tables; `.xlsm` workbooks; a message that names the options to use, instead of a guess, when the readings seem to be one column per drug; a message for readings that lost their ≤ or ≥ sign and for readings turned into dates by a spreadsheet.
- Options: `--independent-isolates` (the readable name of `--iid`), `--isolate-column` (of `--unit-column`), `--column ROLE=NAME`, `--mic-column`, `--ignore-column`, `--panel-name`, `--confidence 90`, and percentile names in `--percentile` (`MIC90`, `P95`, `90`, `90%`). `--help` is a fixed text with examples.
- Each refused group lists the rows that caused the refusal (row number, column, reading as written, code and what to do) in the report, the workbook and the JSON (`problems`). Rows set aside, such as missing readings and repeated rows of an isolate, are listed as notes (`notes`). When no isolate column is chosen, the report's notes name a column that was not used but may hold isolate IDs, with the option that would count each isolate once. Every error about the whole input names the file, row, column or option and says what to do; inputs that both versions refuse now get these messages.
- Rows without a reading. Each group that has them gets a line in the report and a column in the workbook's Report sheet that says what reading them could do: the decision stays within or above the panel whatever they read, or it changes only if at least c of the k read above U (for a result within the panel) or at or below U (for a result above it), with the share of the isolates already read that did, for example "Missing readings: 4, not counted in n. The decision changes only if at least 1 of the 4 read above 32 mg/L; of the 100 isolates read, 4.0% did." An unclear reading at U counts against the decision. c is checked by recomputing the decision: it holds with c - 1 such readings and changes with c. The numbers are in the JSON as `missing_worst_case` of each group (`results[].change`: `direction`, `c`, `k`, `n`, `U`, `unit`, `share`).
- New keys, none removed or changed: `advice` in each result (the numbers behind the report and the next step), `problems` and `notes` in each group, `title_rows` in `input`.
- Examples: `examples/lab/narms_excel_export.csv` (the readings of `narms_batch_demo.csv` as a laboratory system exports them on Windows), and panel tables next to the JSON declarations (`narms_batch_demo_panels.csv`, `ambiguous_panels.csv`).
- The CRyPTIC example of Table 4 (`table4_unclear_cryptic_ETH.json`, ethionamide, UKMYC6, laboratory 10) follows the definition of the article's sensitivity analysis: low-quality readings at U or above U count as unclear (M = 50, before 82 with readings at U/2 included). The decision is unresolved, as before.
- The user guide, the README and docs/API.md describe 3.1.0, and `tools/guide_images.py` makes the new screenshots.

### Corrected behaviours of 3.0.0

- p-values. `p_above` and `p_inside` are now computed exactly (integer binomial sums, rounded to the nearest double), in Python and on the page. In 3.0.0 they came from SciPy. Of 19,720 values in the comparison, 2,684 differ from 3.0.0; the largest relative difference is 3.7e-13 where the exact value is at least 1e-250. Far in the tail SciPy was wrong: 5 values that 3.0.0 gave as 0.0 are between 2.05e-321 and 1.89e-263, and 2 values were off by 0.45% and 2.4% (all are `p_above` of `certify` on random counts). The decisions never used these values and do not change.
- The interval at n = 2, p = 0.9 and two-sided 98% confidence (alpha 0.01). 3.0.0 gave X(1) as the lower end, because SciPy's binomial quantile was moved one rank by floating-point rounding; 3.1.0 gives an open lower end, as the exact quantile does. The ends of the interval now come from the exact decision thresholds everywhere, and the sample rank ⌈np⌉ is computed exactly (it equals the rank of 3.0.0 for every n up to 1,000,000). For every n up to 5,000, at alpha 0.005, 0.01, 0.025 and 0.05 and p 0.5, 0.9, 0.95, 0.99 and 0.999, this is the only case that changes; at 95% and 90% confidence nothing changes.
- The separator of text files. One rule for the command line and the page: a tab if the row of column names holds a tab outside quotes, otherwise a semicolon if it holds one, otherwise a comma. It replaces Python's csv.Sniffer, which misread some laboratory files: a tab-separated table with decimal commas (`0,001`, `>0,06`) that 3.0.0 refused as "missing: species" is now read. 1,500 generated tables with commas, semicolons and tabs gave the same results in both versions. A row that does not fit the column names stops the run with a message that names the row.
- Excel sheets are read completely, whatever size the sheet declares. 3.0.0 read only the declared size and so refused workbooks whose stored size was the single cell A1 (10 of 40 test workbooks; they are now read completely). A damaged workbook, for example one with a part whose checksum is wrong or an encrypted part, is refused with a message instead of being read in part: of 114 damaged test files, 3.0.0 read 42, and 38 of these are now refused. Sound workbooks are read as before.
- Options must be written in full. 3.0.0 accepted shortened options, for example `--panel` for `--panels`; 3.1.0 stops with a message that names the full option, so that a new option can never change the meaning of an old command line. Every full option of 3.0.0 works as before, and the exit codes are unchanged.

## 3.0.0

First public release, the software of the article "Counts at the highest tested concentration show whether MIC90 lies within the dilution panel and whether more isolates or wider panels help".

- Two commands: `analyse` (MIC90, P95 and P99 of laboratory tables or JSON requests) and `certify` (one percentile at one tested concentration). Python API: `Reference`, `report`, `certify`, `n_zero`.
- `analyse` reports each percentile with the decision of the counting rule and its type, the reporting phrase and the next step worded as in Table 4 of the article and on the calculator page, and the sample value with its distribution-free 95% interval.
- Empty and missing readings in laboratory tables are left out of n and counted separately.
- The calculator page of the article (`docs/index.html`, served by GitHub Pages) and its builder (`tools/build_page.py`). The page accepts decimal commas and units in U and spaces as thousands separators in counts.
- A user guide, `docs/GUIDE.md`, from the readings to the report on the page and the command line, with the output columns and the reasons for refused groups; the tests check its commands, tables, images and links. `tools/guide_images.py` makes its figure and screenshots. A wide-format example table, `examples/lab/wide_readings.csv`. All command-line options have help texts.
- A design effect for clustered isolates (`--design-effect`, the `design_effect` parameter and a field on the calculator page): n and the counts are divided by D for "within the panel", and n and the readings above U by 1 + 1.2 (D − 1) for "above the panel"; D = 1 is the exact rule and the correction is continuous in D. The factor 1.2 is the smallest value on a 0.1 grid for which the exact error stays at or below the nominal level in the clustered scenarios evaluated (S4 Appendix of the article). The numbers of isolates in the next steps remain isolates to test.
- The next step for a group with too few isolates says that the fewest added isolates are enough only if all of them read at or below U.
- `docs/METHOD.md` states the rule, the minimum numbers of isolates, the interval and the assumptions. Tests compare the rule with a separate Clopper-Pearson implementation for every n from 1 to 1,000, the page's stored thresholds with the package, and the interval with the decision; a workflow runs them on Linux, Windows and macOS with Python 3.11 to 3.13.

Development versions 1.0.0 to 2.1.1 were not released. Their planning, panel-design, plot and grouped-input functions are not part of Panel-MIC. The decisions of the counting rule are those of 2.1.1.
