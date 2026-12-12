#!/usr/bin/env python3
"""Rerun the analysis of S2 File with one command and compare every regenerated output with the stored one.

    python3 reproduce.py                 the full pipeline of the README, in a scratch copy
    python3 reproduce.py --list-steps    the steps with their inputs and outputs
    python3 reproduce.py --help          all options

The S2 folder is only read. The steps run in a scratch copy, and a report (report.md, report.json) says for every
table, figure and number source whether it was recomputed and whether it agrees with the stored result.
Exit status: 0 when no compared output differs and no step failed; 1 when an output differs or a step failed;
2 for a wrong call or an environment that cannot run the analysis; 3 when nothing differs and no step failed, and
a download that the run needed failed, so that some steps were not rerun (incomplete).

This driver uses the Python standard library only; the analysis scripts need the packages of
requirements_analysis.txt.

Author: Maciej Kochanowski. Licence: MIT (see LICENSE).
"""
import sys

if sys.version_info < (3, 10):
    sys.exit('reproduce.py needs Python 3.10 or newer (the analysis is pinned to Python 3.13)')

sys.dont_write_bytecode = True          # leave no __pycache__ in the S2 folder

from reproduce.run import main          # noqa: E402  (the package reproduce/ next to this file)

if __name__ == '__main__':
    sys.exit(main())
