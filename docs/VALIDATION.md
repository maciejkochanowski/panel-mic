# Validation of Panel-MIC 3.1.2

This file is written by tools/make_validation.py from a run of `panel-mic selftest`; it is not edited by hand.

Date of this run: 2026-12-20
Python: 3.13.18 (CPython)
Operating system: Linux 6.18.44-fc-v3140 (x86_64)

## What the self-test checks

Decision thresholds. For every number of isolates n from 1 to 5,000, for MIC90, P95 and P99 and for two-sided 95% and 90% confidence (30,000 combinations), the reference file r_thresholds.csv gives the largest count A + M that places the percentile within the panel and the smallest count A that places it above the panel, 60,000 thresholds in all. They were computed outside Panel-MIC, with R version 4.2.3 (2023-03-15), base qbeta, by the script cp_thresholds.R (SHA-256 c47d9bf5fe36d71a136a9b059036a7e3dcd183c2cd80f022b6ad8d0bcc8177e3); the file has the SHA-256 ec4f84df1eb8e4576338d9f831a053e2ab694092b6394546c86fe8735bd83656. The self-test computes every threshold again with the exact computation of the installed Panel-MIC, with the functions of the counting rule and with those behind the words of the report, and checks each threshold on both sides. Thresholds that differ in this run: 0.

Reading notation. The reference file reading_notation.csv (SHA-256 460a3b51f50ea6f1983cdd6bcf4117255a7f7d6762f7cb125c4443b9d2e6e19a) lists 130 written readings, from "0.5" and "<=0.25" to "#N/A", "R" and the MIC fields of a Sensititre SWIN export, with how each one must be read. It is written by tools/make_notation_cases.py, which has its own implementation of the notation rules and imports nothing from Panel-MIC. The self-test reads every case with the installed reader, as a cell of a table or of a SWIN export, and compares the outcome field by field. Cases that differ in this run: 0. [How Panel-MIC reads your readings](READINGS.md) lists every case with the outcome of this run.

Installed files. After an installation from a wheel (pip install panel-mic), the self-test computes the SHA-256 of every file of the package and compares it with the installation record that pip wrote, so that a file changed, missing or added after the installation is found. An editable installation, such as the development copy this run used, has no installation record: its 40 files were listed with their SHA-256, not compared.

## Result

PASS

It supports your laboratory's own validation of the software; it is not a certification.

## Repeat it in your laboratory

Install Panel-MIC with pip, then run `panel-mic selftest`. It takes about half a minute, shows the head of the record, and writes the whole record to a file named panel-mic-selftest-VERSION-DATE.txt in the current folder, or to the file named with --output FILE; it never overwrites a file. Keep the record with the validation documents of your laboratory. The exit status is 0 when the self-test passes, 1 when it fails (the record is still written) and 2 when it cannot run.

## Recomputed in R on every change

Every change to the repository starts a job on GitHub Actions that installs the current release of R, recomputes the thresholds with src/panel_mic/reference/cp_thresholds.R for n from 1 to 5,000, checks the SHA-256 of the file shipped in the package and compares the two files byte for byte. The test job installs the package from its wheel and runs `panel-mic selftest` on Linux, Windows and macOS with Python 3.11, 3.12 and 3.13.
