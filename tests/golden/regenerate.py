"""Write the golden reports of tests/test_golden.py: the text report (standard output) and the HTML report of each case
of CASES, produced by the command line from the repository root, with SOURCE_DATE_EPOCH for 9 December 2026.

The version, the date and the SHA-256 of each input file are replaced by placeholders (``placeholders``), so that the
goldens do not change with them. This script is the only way to change the goldens:

    python tests/golden/regenerate.py
"""
import contextlib
import hashlib
import io
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
EPOCH = '1796774400'   # 2026-12-09 00:00 UTC
NARMS = ['examples/lab/narms_batch_demo.csv', '--panels', 'examples/lab/narms_batch_demo_panels.json']
PROBLEM = ['--panels', 'examples/lab/narms_batch_demo_panels.json', '--independent-isolates']
SWIN = ['--panels', 'tests/data/swin/testplate1_panels.csv']
#: name -> (arguments of panel-mic, whether the HTML report is a golden too)
CASES = {
    'narms_all': (['analyse', *NARMS, '--independent-isolates'], True),
    'narms_noiid': (['analyse', *NARMS], True),
    'narms_p80': (['analyse', *NARMS, '--independent-isolates', '--percentile', 'P80', '--percentile', 'P99.9'], False),
    'ambiguous': (['analyse', 'examples/lab/ambiguous_readings.csv', '--panels', 'examples/lab/ambiguous_panels.json',
                   '--unit-column', 'isolate', '--by', 'source', '--independent-isolates'], True),
    'outcome_within': (['analyse', 'examples/json/outcome_within_spain_2016_STR.json'], True),
    'outcome_above': (['analyse', 'examples/json/outcome_above_spain_2016_NAL.json'], True),
    'outcome_readings_above_U': (['analyse', 'examples/json/outcome_readings_above_U_spain_2016_CIP.json'], True),
    'outcome_too_few': (['analyse', 'examples/json/outcome_too_few_narms_2007_CHL.json'], True),
    'outcome_unclear': (['analyse', 'examples/json/outcome_unclear_cryptic_ETH.json'], True),
    'offpanel': (['analyse', 'tests/golden/inputs/offpanel.csv', *PROBLEM], False),
    'unknownpanel': (['analyse', 'tests/golden/inputs/unknownpanel.csv', *PROBLEM], False),
    'othernames': (['analyse', 'tests/golden/inputs/othernames.csv', *PROBLEM], False),
    'str_d165': (['analyse', 'examples/json/outcome_within_spain_2016_STR.json', '--design-effect', '1.65'], True),
    'excel_export': (['analyse', 'src/panel_mic/examples/lab/narms_excel_export.csv', *PROBLEM], False),
    # rows without a reading (tokens nan, not tested, n.t.; the operator =>) and Sensititre SWIN exports
    'missing': (['analyse', 'tests/golden/inputs/missing.csv', *PROBLEM], True),
    'swin_extended': (['analyse', 'tests/data/swin/swin_extended_comma_utf8.csv', *SWIN, '--independent-isolates'],
                      True),
    'swin_compact': (['analyse', 'tests/data/swin/SWINExportFile_compact_utf16le_nobom.txt', *SWIN, '--panel-name',
                      'TESTPLATE1', '--independent-isolates'], False),
}


def placeholders(text, argv):
    """The output with the version, the date and the SHA-256 of the input files as placeholders."""
    from panel_mic import __version__
    for arg in argv:
        path = ROOT / arg
        if path.is_file():
            text = text.replace(hashlib.sha256(path.read_bytes()).hexdigest(), '{SHA-256 of ' + path.name + '}')
    return text.replace(f'Panel-MIC {__version__}', 'Panel-MIC {VERSION}').replace(
        f'Version {__version__}.', 'Version {VERSION}.')


def produce(name):
    """The text report and the HTML report (None when it is not a golden) of a case, with placeholders."""
    from panel_mic.cli import main
    argv, with_html = CASES[name]
    old_epoch, old_cwd = os.environ.get('SOURCE_DATE_EPOCH'), Path.cwd()
    os.environ['SOURCE_DATE_EPOCH'] = EPOCH
    os.chdir(ROOT)
    try:
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / 'report.html'
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    main(argv + ['--report', str(report)])
                except SystemExit:
                    pass
            html = report.read_text(encoding='utf-8') if with_html else None
    finally:
        os.chdir(old_cwd)
        if old_epoch is None:
            os.environ.pop('SOURCE_DATE_EPOCH')
        else:
            os.environ['SOURCE_DATE_EPOCH'] = old_epoch
    return placeholders(out.getvalue(), argv), None if html is None else placeholders(html, argv)


def main():
    sys.path.insert(0, str(ROOT / 'src'))
    for name in CASES:
        text, html = produce(name)
        (HERE / f'{name}.txt').write_text(text, encoding='utf-8', newline='\n')
        if html is not None:
            (HERE / f'{name}.html').write_text(html, encoding='utf-8', newline='\n')
        print('wrote', name)


if __name__ == '__main__':
    main()
