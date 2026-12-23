"""Run the steps in a scratch copy of the reproducibility package and compare every regenerated output with its stored reference.

The folder paper/ itself is only read. The steps run in a copy; every output a step is going to write is deleted
from the copy before the first step starts, so a stored file can never stand in for a result that was not
computed. Outputs of steps that are not run stay in the copy and are labelled as stored upstream files.

Standard library only.
"""
import argparse
import datetime
import gzip
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import __version__, compare, env, fetch, manifest, report, steps
from .compare import DIFFERS, IDENTICAL, WITHIN

STATE = 'run_state.json'
RUN_DIR = 'S2_File'
REPORT_PARTS = ['report.md', 'report.json', 'step_logs', 'figures', 'tables', 'outputs']
SAVE_LIMIT = 5 * 1024 * 1024          # files without a stored reference larger than this are listed, not copied
REFERENCE_DIR = 'work/hp/reference'   # the submitted S1 to S3 Table and S1 File
# Reason given to every step that was not rerun because a file the run needed could not be downloaded. Such a
# run is incomplete: it ends with exit status 3 unless an output differs or a step failed (exit status 1).
DOWNLOAD_FAILED = 'download failed'
EXIT_INCOMPLETE = 3
# The two outputs of the clustered-sampling study that record the Python version of the run (/provenance/python).
PYTHON_RECORDED_IN = [steps.OUT + 'cluster_checks.json', steps.OUT + 'cluster_summary.json']


def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        prog='python3 reproduce.py',
        description='Rerun the analysis of the reproducibility package in a scratch copy and compare every regenerated output with the '
                    'stored one. Writes report.md and report.json.',
        epilog='Exit status: 0 no compared output differs and no step failed; 1 an output differs or a step failed; '
               '2 wrong call or environment; 3 incomplete: nothing differs and no step failed, and a download that '
               'the run needed failed (without --offline), so that the steps that depend on it were not rerun; '
               '130 interrupted.')
    ap.add_argument('--mode', choices=['standard', 'cluster-stored', 'full-cluster'], default='standard',
                    help='standard: the full pipeline of the README and the preflight of the clustered-sampling '
                         'study (default). cluster-stored: steps 3 to 6 of the clustered-sampling study on its '
                         'eight stored outputs that are not part of the reproducibility package. full-cluster: the clustered-sampling '
                         'study from zero (about 29 core-hours).')
    ap.add_argument('--offline', action='store_true', help='use no network; steps that need an absent file are not rerun')
    ap.add_argument('--cryptic-dir', metavar='DIR',
                    help='folder that holds the raw CRyPTIC files, or receives them when they are downloaded '
                         '(default: data/cryptic/ of the folder paper/; downloads go to the scratch copy)')
    ap.add_argument('--reference-dir', metavar='DIR',
                    help='folder with the submitted S1_Table.xlsx to S3_Table.xlsx and S1_File.html, for the '
                         'cell-by-cell comparison of the workbooks (default: work/hp/reference/ of the folder paper/)')
    ap.add_argument('--manuscript', metavar='PATH', help='Manuscript.tex or .docx; enables check_numbers.py (needs pandoc)')
    ap.add_argument('--cluster-python', metavar='PATH',
                    help='interpreter of the environment of requirements_cluster.txt, for the steps of the '
                         'clustered-sampling study (default: this interpreter, if it has mpmath)')
    ap.add_argument('--page-python', metavar='PATH',
                    help='interpreter of the environment of requirements_page.txt (Python 3.13.18), for '
                         'build_page.py, which writes S1 File (default: this interpreter)')
    ap.add_argument('--cluster-assets', metavar='DIR',
                    help='folder that holds the eight outputs of the clustered-sampling study that are not part of '
                         'the reproducibility package, or receives them with --fetch-assets')
    ap.add_argument('--fetch-assets', action='store_true',
                    help=f'download the eight outputs from the release assets of {fetch.RELEASE_REPOSITORY} (release '
                         f'{fetch.RELEASE_TAG}) and verify size and SHA-256 (151,452,100 bytes in total)')
    ap.add_argument('--workers', type=int, default=os.cpu_count() or 1,
                    help='processes for the clustered-sampling study (default: all CPUs); the results do not depend on it')
    ap.add_argument('--cluster-scale', choices=['full', 'pilot'], default='full',
                    help='with --mode full-cluster: the scale given to cluster_exact.py. pilot is a short trial of '
                         'the machinery on a small grid; its outputs are not the stored ones and are reported as differing')
    ap.add_argument('--workdir', metavar='DIR', help='scratch folder (default: a new temporary folder)')
    ap.add_argument('--keep-workdir', action='store_true', help='do not delete the scratch folder at the end')
    ap.add_argument('--reuse-workdir', action='store_true',
                    help='continue in the scratch folder of an interrupted run: finished steps are not run again, '
                         'their outputs are compared again')
    ap.add_argument('--compare-only', action='store_true',
                    help='with --workdir of an earlier run: run nothing, compare what the finished steps wrote')
    ap.add_argument('--out', metavar='DIR', default='reproduce_report', help='report folder (default: reproduce_report)')
    ap.add_argument('--only', metavar='STEPS', help='run only these steps (numbers or names, comma separated)')
    ap.add_argument('--skip', metavar='STEPS', help='do not run these steps')
    ap.add_argument('--fail-fast', action='store_true', help='stop at the first failed step')
    ap.add_argument('--timeout-per-step', metavar='SEC', type=float, default=0, help='stop a step after SEC seconds (default: no limit)')
    ap.add_argument('--list-steps', action='store_true', help='print the step table with inputs and outputs, run nothing')
    ap.add_argument('--version', action='version', version=__version__)
    a = ap.parse_args(argv)
    if a.compare_only:
        a.reuse_workdir = True
    if a.reuse_workdir and not a.workdir:
        ap.error('--reuse-workdir and --compare-only need --workdir')
    if a.workers < 1:
        ap.error('--workers must be at least 1')
    return a


def list_steps(out=None):
    out = out or sys.stdout
    def show(title, table):
        print(title, file=out)
        for s in table:
            t = f'about {s.seconds} s' if s.seconds else 'time not measured'
            print(f'\n{s.id}  {s.name}   ({s.readme}; {t}; {s.env} environment)', file=out)
            print(f'    command: {s.command()}', file=out)
            for label, items in (('reads', s.reads), ('checks against', s.refs), ('writes, compared', s.outputs()),
                                 ('writes, no stored reference', s.extra), ('writes, saved only', s.saved),
                                 ('needs', s.needs)):
                if items:
                    print(f'    {label}: {", ".join(items)}', file=out)
            for e in s.expects:
                print(f'    printed check: {e.label} (expected {", ".join(e.expected)})', file=out)
            if s.note:
                print(f'    note: {s.note}', file=out)
        print(file=out)
    show('Standard mode (python3 reproduce.py)', steps.table('standard'))
    show('Checks on the stored outputs of the clustered-sampling study (--mode cluster-stored, or standard mode '
         'with --cluster-assets or --fetch-assets)', steps.table('cluster-stored'))
    show('Clustered-sampling study from zero (--mode full-cluster)', steps.table('full-cluster'))


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)


def interpreter_path(text):
    """Absolute path of an interpreter named on the command line. The steps run in another working directory, so
    a relative path would not be found there; a bare command name is looked up on PATH. Links are kept as they
    are, because the interpreter of a virtual environment is a link to its base interpreter."""
    found = shutil.which(text) if os.path.basename(text) == text else None
    return Path(os.path.abspath(found or text))


class Runner:
    def __init__(self, args):
        self.args = args
        self.s2 = manifest.s2_root()
        self.manifest = manifest.load(self.s2)
        self.mode = args.mode
        self.want_assets = bool(args.cluster_assets or args.fetch_assets)
        self.steps = steps.table(self.mode)
        known = {s.id for s in self.steps} | {s.name for s in self.steps}
        for option in ('only', 'skip'):
            given = {t.strip() for t in (getattr(args, option) or '').split(',') if t.strip()}
            if given - known:
                raise ValueError(f'--{option}: no such step in mode {self.mode}: ' + ', '.join(sorted(given - known))
                                 + ' (see --list-steps)')
        self.static_producers = steps.producers(steps.all_steps())
        self.out = Path(args.out).resolve()
        self.records = {}
        self.level = {}                    # file written in this run -> evidence level of the step that wrote it
        self.inputs = []                   # fetched or supplied files, for the report
        self.tree_problems = {}
        self.line_ends = []                # stored files with CRLF line ends and otherwise the recorded content
        self.notes = []                    # remarks printed before the first step and repeated in the report
        self.download_failures = []        # files the run tried to download and did not get
        self.interrupted = False
        self.started = utc_now()
        self.t0 = time.time()
        self.say(f'reproduce.py {__version__}, mode {self.mode}{", offline" if args.offline else ""}')

    def say(self, text=''):
        print(text, flush=True)

    # ------------------------------------------------------------ preparation
    def prepare_environment(self):
        a = self.args
        self.python = Path(sys.executable)
        cluster_only = self.mode != 'standard'
        self.say('examining the environment')
        self.env_info = env.probe(self.python, fonts=not cluster_only)
        if 'error' in self.env_info:
            raise EnvironmentError(f'the interpreter could not be examined: {self.env_info["error"]}')
        self.pins = None if cluster_only else env.against_pins(self.env_info, self.s2 / 'requirements_analysis.txt', 'analysis')
        if self.pins and self.pins['needed_missing']:
            raise EnvironmentError(
                'packages missing from this environment: ' + ', '.join(self.pins['needed_missing']) + '\n'
                'install the pinned versions first, for example:\n'
                '    python3 -m pip install -r requirements_analysis.txt ' + steps.WHEEL)
        # cluster environment
        self.processor = env.processor_features()
        self.cluster_python = interpreter_path(a.cluster_python) if a.cluster_python else self.python
        self.cluster_info = self.env_info if self.cluster_python == self.python else env.probe(self.cluster_python)
        self.cluster_reason = None
        self.cluster_pins = None
        if 'error' in self.cluster_info:
            self.cluster_reason = f'the interpreter given with --cluster-python could not be run ({self.cluster_info["error"]})'
        else:
            self.cluster_pins = env.against_pins(self.cluster_info, self.s2 / 'requirements_cluster.txt', 'cluster')
            lacking = [n for n in ('mpmath', 'panel-mic', 'numpy', 'scipy', 'pandas', 'pyarrow') if n not in self.cluster_info['packages']]
            if lacking:
                self.cluster_reason = ('the environment of requirements_cluster.txt is not available ('
                                       + ', '.join(lacking) + ' not installed; see --cluster-python)')
        if cluster_only and self.cluster_reason:
            raise EnvironmentError(self.cluster_reason)
        # environment that builds S1 File
        self.page_python = interpreter_path(a.page_python) if a.page_python else self.python
        self.page_reason = None
        self.page_pins = None
        if cluster_only:
            self.page_info = {}
        else:
            self.page_info = self.env_info if self.page_python == self.python else env.probe(self.page_python)
            if 'error' in self.page_info:
                self.page_reason = f'the interpreter given with --page-python could not be run ({self.page_info["error"]})'
            else:
                self.page_pins = env.against_pins(self.page_info, self.s2 / 'requirements_page.txt', 'page')
                lacking = [n for n in env.IMPORTANT['page'] if n not in self.page_info['packages']]
                if lacking:
                    self.page_reason = ('the environment of requirements_page.txt is not available ('
                                        + ', '.join(lacking) + ' not installed; see --page-python)')
        # Node.js, pandoc
        self.node = None if cluster_only else env.find_node(self.env_info, [self.python.parent])
        self.pandoc = env.find_pandoc() if a.manuscript else None
        if a.manuscript and not Path(a.manuscript).is_file():
            raise EnvironmentError(f'--manuscript: no such file: {a.manuscript}')
        if a.reference_dir and not Path(a.reference_dir).is_dir():
            raise EnvironmentError(f'--reference-dir: no such folder: {a.reference_dir}')
        if not a.reference_dir and (self.s2 / REFERENCE_DIR).is_dir():
            a.reference_dir = str(self.s2 / REFERENCE_DIR)      # the submitted files, stored in the package

    def prepare_folders(self):
        a = self.args
        self.out.mkdir(parents=True, exist_ok=True)
        for name in REPORT_PARTS:
            p = self.out / name
            if p.is_dir():
                shutil.rmtree(p)
            elif p.exists():
                p.unlink()
        (self.out / 'step_logs').mkdir()
        self.made_workdir = False
        if a.workdir:
            self.workdir = Path(a.workdir).resolve()
            if a.reuse_workdir:
                if not (self.workdir / STATE).is_file():
                    raise EnvironmentError(f'--reuse-workdir: {a.workdir} holds no earlier run ({STATE} not found)')
            elif self.workdir.exists() and any(self.workdir.iterdir()):
                raise EnvironmentError(f'--workdir: {a.workdir} is not empty (use --reuse-workdir to continue an earlier run)')
            self.workdir.mkdir(parents=True, exist_ok=True)
        else:
            self.workdir = Path(tempfile.mkdtemp(prefix='reproduce_')).resolve()
            self.made_workdir = True
        self.run = self.workdir / RUN_DIR
        self.tmp = self.workdir / 'tmp'
        self.tmp.mkdir(exist_ok=True)
        self.earlier = {}
        if a.reuse_workdir:
            state = json.loads((self.workdir / STATE).read_text(encoding='utf-8'))
            if state.get('mode') != self.mode:
                raise EnvironmentError(f'--reuse-workdir: the earlier run was in mode {state.get("mode")}, not {self.mode}')
            self.earlier = state.get('records', {})
            self.level = state.get('level', {})
        hide = [(self.run, '<workdir>/' + RUN_DIR), (self.workdir, '<workdir>'), (self.s2, '<S2>'), (self.out, '<report>')]
        try:
            hide.append((Path.home(), '<home>'))
        except (RuntimeError, KeyError):
            pass                               # no home folder is known for this user
        for python, token in ((self.python, '<python>'), (self.cluster_python, '<cluster-python>'),
                              (getattr(self, 'page_python', self.python), '<page-python>')):
            prefix = python.parent.parent
            if (prefix / 'pyvenv.cfg').is_file():
                hide.append((prefix, token))
                hide.append((python.resolve().parent.parent, token + '-base'))
        self.scrub = report.Scrubber(hide)

    def check_reference_tree(self):
        self.say('checking the stored files of the reproducibility package against the manifest')
        problems = manifest.verify_tree(self.s2, self.manifest)
        # A checkout that turned LF into CRLF (Git on Windows with core.autocrlf on) changes the bytes of every
        # stored text file and nothing else. Such a file is recognised only when, with LF put back, its size and
        # SHA-256 are the recorded ones; the run then works with these restored bytes, so every comparison is
        # still made against the recorded bytes. A file changed in any other way stays a problem.
        self.line_ends = manifest.line_ends_converted(self.s2, self.manifest,
                                                      [rel for rel, what in problems if what != 'missing'])
        self.tree_problems = {rel: what for rel, what in problems if rel not in self.line_ends}
        for rel, what in self.tree_problems.items():
            self.say(f'  STORED FILE DIFFERS FROM THE MANIFEST: {rel}: {what}')
        if self.line_ends:
            n = len(self.line_ends)
            self.say(f'  {n} stored file{"s have" if n != 1 else " has"} CRLF line ends and otherwise the recorded '
                     'content (see the note before the first step)')
            self.notes.append(
                f'{n} stored text file{"s" if n != 1 else ""} of the folder paper/ ha{"ve" if n != 1 else "s"} CRLF line '
                'ends where the recorded files have LF, so their bytes are not the recorded ones. This is what Git '
                'on Windows writes at checkout when `core.autocrlf` is on. With LF put back, each of these files has '
                'the recorded size and SHA-256; the run uses these restored bytes in its scratch copy and as the '
                'stored references, and leaves the folder paper/ as it is. No comparison is changed. To get the '
                'recorded bytes in the folder itself, check out again after `git config core.autocrlf false`, or '
                'unpack S2_File.zip.')

    def stored_bytes(self, rel):
        """Bytes of a stored file of the folder paper/, with LF put back where check_reference_tree found that only the
        line ends were converted (the result then has the recorded SHA-256)."""
        data = compare.read_bytes(self.s2 / rel)
        return manifest.with_lf(data) if rel in self.line_ends else data

    def prepare_inputs(self):
        a = self.args
        self.raw_reason = None
        self.methods_reason = None
        self.assets_reason = None
        self.asset_paths = {}
        self.raw_paths = {}
        if self.mode == 'standard':
            local = [Path(a.cryptic_dir) if a.cryptic_dir else None, self.s2 / 'data' / 'cryptic',
                     self.run / 'data' / 'cryptic' if a.reuse_workdir else None]
            target = None if a.offline else (Path(a.cryptic_dir) if a.cryptic_dir else self.run / 'data' / 'cryptic')
            self.say('raw CRyPTIC files')
            for name, exp in self.manifest['external'].items():
                got = fetch.obtain(name, exp, local, target, exp['url'], log=self.say)
                self.inputs.append(dict(file=exp['path'], status=got['status'], detail=got['detail'],
                                        source=self._source_text(got), sha256=exp['sha256'], bytes=exp['bytes']))
                self.say(f'  {name}: {got["status"]} ({self._source_text(got)})')
                if got['status'] == 'ok':
                    self.raw_paths[exp['path']] = got['path']
                elif exp['path'] == steps.CRYPTIC_METHODS:
                    # the third file is read by one step only (step 31a); without it the other steps still run
                    if got['status'] == 'wrong':
                        self.methods_reason = f'{name} is present with other content than recorded'
                    elif got['status'] == 'absent':
                        self.methods_reason = f'{name} absent, offline'
                    else:
                        self.methods_reason = DOWNLOAD_FAILED
                        self.download_failures.append(dict(file=exp['path'], detail=got['detail']))
                elif got['status'] == 'wrong':
                    self.raw_reason = self.raw_reason or 'a raw CRyPTIC file is present with other content than recorded'
                elif got['status'] == 'absent':
                    self.raw_reason = self.raw_reason or 'CRyPTIC raw files absent, offline'
                else:
                    self.raw_reason = self.raw_reason or DOWNLOAD_FAILED
                    self.download_failures.append(dict(file=exp['path'], detail=got['detail']))
        if self.mode == 'full-cluster':
            return
        if self.mode == 'cluster-stored' or self.want_assets:
            folder = Path(a.cluster_assets) if a.cluster_assets else self.workdir / 'cluster_assets'
            can_fetch = a.fetch_assets and not a.offline
            self.say('outputs of the clustered-sampling study that are not part of the reproducibility package')
            for name, exp in self.manifest['excluded_cluster'].items():
                got = fetch.obtain(name, exp, [folder], folder if can_fetch else None, fetch.release_url(name), log=self.say)
                self.inputs.append(dict(file=steps.OUT + name, status=got['status'], detail=got['detail'],
                                        source=self._source_text(got), sha256=exp['sha256'], bytes=exp['bytes']))
                self.say(f'  {name}: {got["status"]} ({self._source_text(got)})')
                if got['status'] == 'ok':
                    self.asset_paths[steps.OUT + name] = got['path']
                elif got['status'] == 'wrong':
                    self.assets_reason = self.assets_reason or 'a supplied output of the clustered-sampling study has other content than recorded'
                elif got['status'] == 'absent':
                    self.assets_reason = self.assets_reason or ('the eight outputs not included in the reproducibility package were not supplied '
                                                                '(--cluster-assets or --fetch-assets)')
                else:
                    self.assets_reason = self.assets_reason or DOWNLOAD_FAILED
                    self.download_failures.append(dict(file=steps.OUT + name, detail=got['detail']))
        else:
            self.assets_reason = 'inputs not in the reproducibility package (the eight outputs larger than 1 MB; --cluster-assets or --fetch-assets)'

    def _source_text(self, got):
        if got['status'] == 'ok' and got['source'] == 'found':
            return 'supplied file, size and SHA-256 verified'
        if got['status'] == 'ok':
            return f'downloaded from {got["source"]}, size and SHA-256 verified'
        return got['detail']

    def copy_tree(self):
        if self.args.reuse_workdir and self.run.is_dir():
            self.say('continuing in the scratch copy of an earlier run')
            return
        self.say('copying the reproducibility package to the scratch folder')
        for rel in self.manifest['s2_tree']:
            src = self.s2 / rel
            if src.is_file():
                dst = self.run / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                if rel in self.line_ends:
                    dst.write_bytes(self.stored_bytes(rel))
                else:
                    shutil.copyfile(src, dst)
        for rel, src in list(self.raw_paths.items()) + list(self.asset_paths.items()):
            dst = self.run / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if Path(src).resolve() != dst.resolve():
                shutil.copyfile(src, dst)
        spain = [self.s2 / p for p in steps.SPAIN_TEXTS]
        if all(p.is_file() for p in spain):
            for rel, src in zip(steps.SPAIN_TEXTS, spain):
                (self.run / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, self.run / rel)
        for d in ('data/cryptic', steps.SUPP, steps.FIG, steps.OUT):
            (self.run / d).mkdir(parents=True, exist_ok=True)
        if self.args.manuscript:
            (self.workdir / 'inputs').mkdir(exist_ok=True)
            shutil.copyfile(self.args.manuscript, self.workdir / 'inputs' / f'Manuscript{Path(self.args.manuscript).suffix}')

    def announce(self):
        """Remarks the reader needs before the first step starts."""
        p = self.pins
        if p and p['python_pinned'] and not p['python_matches']:
            self.notes.append(
                f'This run uses Python {p["python_found"]}; the environment of the paper is Python '
                f'{p["python_pinned"]} (`{p["requirements"]}`). The run continues and every output is compared as '
                'usual; the section "Environment" compares the package versions with the pinned ones.')
        p = self.cluster_pins
        if (self.mode != 'full-cluster' and p and p['python_pinned'] and not p['python_matches']
                and not self.cluster_reason):
            self.notes.append(
                f'The interpreter of the cluster environment is Python {p["python_found"]}; `{p["requirements"]}` '
                f'names Python {p["python_pinned"]}. The steps of the clustered-sampling study that this mode runs '
                'use it and are compared as usual.')
        if self.mode == 'full-cluster' and p and not p['python_matches']:
            self.notes.append(
                f'The interpreter of the cluster environment is Python {p["python_found"]}; the clustered-sampling '
                f'study is defined for Python {p["python_pinned"]} (`{p["requirements"]}`; Docker target `cluster`). '
                f'The stored `{PYTHON_RECORDED_IN[0]}` and `{PYTHON_RECORDED_IN[1]}` record the Python version of the '
                'study in `/provenance/python`, and that field is compared, so both files will be reported as '
                '"differs" in that field whatever the computed values. The run continues and no comparison is changed.')
        p = getattr(self, 'page_pins', None)
        if self.mode == 'standard' and p and p['python_pinned'] and not p['python_matches']:
            self.notes.append(
                f'build_page.py runs with Python {p["python_found"]}; S1 File is built with Python {p["python_pinned"]} '
                f'(`{p["requirements"]}`, --page-python), because the page holds the error messages of the json '
                'module of the Python that builds it. With another version S1 File may be reported as differing.')
        if self.download_failures:
            names = ', '.join(f'`{d["file"]}`' for d in self.download_failures)
            if self.incomplete():
                self.notes.append(
                    f'Download failed for {names}. The steps that need these files are not rerun, and the run is '
                    f'incomplete (exit status {EXIT_INCOMPLETE}, unless an output differs or a step fails, which '
                    'gives exit status 1).')
            else:
                self.notes.append(f'Download failed for {names}. No selected step needs these files.')
        for note in self.notes:
            self.say('NOTE: ' + note.replace('`', ''))

    # ------------------------------------------------------------ planning
    def selected(self, step):
        def names(text):
            return {t.strip() for t in text.split(',') if t.strip()}
        a = self.args
        if a.only and not ({step.id, step.name} & names(a.only)):
            return False
        if a.skip and ({step.id, step.name} & names(a.skip)):
            return False
        return True

    def unmet(self, step):
        """Reason why a step cannot run in this invocation, or None."""
        for need in step.needs:
            if need == 'raw' and self.raw_reason:
                return self.raw_reason
            if need == 'methods' and self.methods_reason:
                return self.methods_reason
            if need == 'node' and not self.node:
                return 'Node.js not available'
            if need == 'font':
                fonts = self.env_info.get('fonts')
                if fonts is not None and not any(fonts.values()):
                    return 'neither Arial nor Liberation Sans is installed'
            if need == 'manuscript':
                if not self.args.manuscript:
                    return 'manuscript not supplied'
                if not self.pandoc:
                    return 'pandoc not available'
            if need == 'spain' and not all((self.run / p).is_file() for p in steps.SPAIN_TEXTS):
                return 'data/spain_pdf not in the reproducibility package'
            if need == 'cluster_env' and self.cluster_reason:
                return self.cluster_reason
            if need == 'page_env' and getattr(self, 'page_reason', None):
                return self.page_reason
            if need == 'assets' and self.mode != 'full-cluster' and self.assets_reason:
                return self.assets_reason
            if need == 'full':
                return 'the clustered-sampling study itself is rerun only with --mode full-cluster (about 29 core-hours)'
        return None

    def plan(self):
        self.planned = {}
        for s in self.steps:
            old = self.earlier.get(s.id)
            if old and old.get('status') == 'ok':
                self.planned[s.id] = 'earlier'
            elif self.args.compare_only:
                self.records[s.id] = self.skip_record(s, 'not run in the earlier invocation (--compare-only)')
            elif not self.selected(s):
                self.records[s.id] = self.skip_record(s, 'not selected (--only or --skip)')
            else:
                reason = self.unmet(s) or self.input_absent(s)
                if reason:
                    self.records[s.id] = self.skip_record(s, reason)
                else:
                    self.planned[s.id] = 'run'
        # delete, before the first step, every output a planned step will write
        for s in self.steps:
            if self.planned.get(s.id) != 'run' or s.keep_outputs:
                continue
            if self.args.reuse_workdir and '{stages}' in s.args and (self.run / 'cluster_store' / 'stages_done.txt').is_file():
                continue                               # a study interrupted between stages continues from its own files
            for rel in s.outputs() + s.extra + s.saved + [e[0] for e in s.embedded]:
                p = self.run / rel
                if p.is_file():
                    p.unlink()

    def input_absent(self, step):
        """An input of the step is neither in the scratch copy nor written by an earlier step that will run."""
        made = steps.producers(self.steps)
        for rel in step.reads:
            producer = made.get(rel)
            if producer is not None and producer.id != step.id and self.planned.get(producer.id) in ('run', 'earlier'):
                continue
            if not (self.run / rel).is_file():
                by = f' (written by step {producer.label}, which is not run)' if producer is not None else ''
                return f'input not present: {rel}{by}'
        return None

    def skip_record(self, step, reason):
        items = []
        for o in step.writes:
            items.append(dict(file=o.path, step=step.id, kind=o.kind, sources=o.sources, verdict=None,
                              not_rerun=reason, stored_file_present=(self.run / o.path).is_file() if hasattr(self, 'run') else None))
        for e in step.expects:
            items.append(dict(file=f'printed by {step.script}', step=step.id, kind='printed line', label=e.label,
                              sources=[steps.S_CHECKS], verdict=None, not_rerun=reason))
        return dict(id=step.id, name=step.name, command=self.command_text(step), status='not rerun', reason=reason,
                    returncode=None, start=None, seconds=None, evidence=steps.NOT_RERUN, stored_inputs=[],
                    items=items, extra=[], saved=[], log=None, readme=step.readme, note=step.note,
                    environment=step.env)

    # ------------------------------------------------------------ running
    def command_text(self, step):
        return ' '.join(['python3', step.script] + self.fill(step, display=True))

    def fill(self, step, display=False):
        out = []
        for a in step.args:
            if a == '{workers}':
                a = str(self.args.workers)
            elif a == '{scale}':
                a = self.args.cluster_scale
            elif a == '{stages}':
                a = ','.join(self.remaining_stages())
            elif a == '{compute}':
                a = '"<Compute line of the stored cluster_report.md>"' if display else self.compute_text()
            out.append(a)
        if step.name == 'check_numbers':
            out.append('../inputs/Manuscript' + Path(self.args.manuscript or 'Manuscript.tex').suffix)
        return out

    def remaining_stages(self):
        done = self.run / 'cluster_store' / 'stages_done.txt' if hasattr(self, 'run') else None
        finished = set()
        if done is not None and done.is_file() and self.args.reuse_workdir:
            finished = {line.split()[0] for line in done.read_text(encoding='utf-8').splitlines() if line.strip()}
        return [s for s in steps.CLUSTER_STAGES if s not in finished] or steps.CLUSTER_STAGES[-1:]

    def compute_text(self):
        """The text the stored cluster_report.md gives after 'Compute: ' (the computer and times of the original run)."""
        text = (self.s2 / steps.OUT / 'cluster_report.md').read_text(encoding='utf-8')
        m = re.search(r'^Compute: (.*)\.$', text, re.M)
        if not m:
            raise RuntimeError('the stored cluster_report.md has no line that starts with "Compute: "')
        return m.group(1)

    def blocked_by(self, step):
        """An input of the step should have been written in this run by a step that did not finish."""
        made = steps.producers(self.steps)
        for rel in step.reads:
            producer = made.get(rel)
            if producer is None or producer.id == step.id or self.planned.get(producer.id) is None:
                continue
            rec = self.records.get(producer.id)
            if rec is None or rec['status'] != 'ok':
                return producer
        return None

    def evidence(self, step):
        if step.evidence:
            return step.evidence, []
        stored = []
        for rel in step.reads:
            if rel not in self.static_producers:
                continue                               # a raw input
            if self.level.get(rel) != steps.FROM_RAW:
                stored.append(rel)
        return (steps.FROM_STORED if stored else steps.FROM_RAW), stored

    def execute(self):
        n = len(self.steps)
        for i, s in enumerate(self.steps, start=1):
            if s.id in self.records:                  # decided at planning
                self.say(f'[{i:2d}/{n}] {s.label}: not rerun ({self.records[s.id]["reason"]})')
                continue
            if self.planned[s.id] == 'earlier':
                rec = dict(self.earlier[s.id])
                rec['earlier_invocation'] = True
                if rec.get('log') and (self.workdir / rec['log']).is_file():
                    shutil.copyfile(self.workdir / rec['log'], self.out / rec['log'])
                self.say(f'[{i:2d}/{n}] {s.label}: finished in an earlier invocation; comparing its outputs again')
            else:
                stop = self.blocked_by(s)
                absent = [rel for rel in s.reads if not (self.run / rel).is_file()]
                if stop is not None or absent or (self.args.fail_fast and self.any_failed()) or self.interrupted:
                    reason = ('the run was interrupted' if self.interrupted else
                              f'upstream step {"failed" if self.records[stop.id]["status"] == "failed" else "was not rerun"} ({stop.label})' if stop is not None else
                              f'input not present: {absent[0]}' if absent else
                              'stopped after the first failure (--fail-fast)')
                    self.records[s.id] = self.skip_record(s, reason)
                    self.say(f'[{i:2d}/{n}] {s.label}: not rerun ({reason})')
                    continue
                rec = self.run_step(i, n, s)
                self.records[s.id] = rec
                self.save_state()                  # a finished step is kept even if the run stops during the comparison
            if rec['status'] == 'ok':
                rec['evidence'], rec['stored_inputs'] = self.evidence(s)
                rec['items'] = self.compare_step(s)
                rec['extra'], rec['saved'] = self.collect(s)
                for rel in s.outputs() + s.extra:
                    self.level[rel] = rec['evidence']
                verdicts = [it['verdict'] for it in rec['items']]
                summary = compare.worst(verdicts) or 'no stored reference to compare'
                self.say(f'          {summary}' + (f' ({sum(v == IDENTICAL for v in verdicts)} of {len(verdicts)} identical)' if verdicts else ''))
                for it in rec['items']:
                    if it['verdict'] != IDENTICAL:
                        self.say(f'          {it["verdict"].upper()}: {it["file"]}: {it.get("first_difference") or ""}')
            self.records[s.id] = rec
            self.save_state()

    def any_failed(self):
        return any(r['status'] == 'failed' for r in self.records.values())

    def run_step(self, i, n, s):
        a = self.args
        python = self.cluster_python if s.env == 'cluster' else self.page_python if s.env == 'page' else self.python
        first = [python.parent] + ([self.node['folder']] if self.node else [])
        child_env = env.child_environment(self.tmp, first)
        if s.name == 'check_numbers' and self.pandoc:
            child_env['PANDOC'] = self.pandoc['path']
        cmd = [str(python), s.script] + self.fill(s)
        log_rel = f'step_logs/{s.id}_{s.name}.log'
        log_path = self.workdir / log_rel
        log_path.parent.mkdir(exist_ok=True)
        expect = f', about {report.duration(s.seconds)}' if s.seconds and s.seconds >= 60 else ''
        self.say(f'[{i:2d}/{n}] {s.label}: {self.command_text(s)}{expect}')
        start = utc_now()
        t0 = time.time()
        status, reason, code = 'ok', None, None
        raw_log = self.tmp / 'step.log'
        with open(raw_log, 'wb') as fh:
            kw = dict(start_new_session=True) if os.name == 'posix' else dict(creationflags=getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0))
            try:
                proc = subprocess.Popen(cmd, cwd=self.run, env=child_env, stdout=fh, stderr=subprocess.STDOUT,
                                        stdin=subprocess.DEVNULL, **kw)
            except OSError as err:
                proc = None
                status, reason = 'failed', f'the step could not be started ({err.strerror or err})'
                fh.write(self.scrub(f'{err}\n').encode('utf-8'))
            try:
                if proc is not None:
                    code = proc.wait(timeout=a.timeout_per_step or None)
            except subprocess.TimeoutExpired:
                self.kill(proc)
                status, reason = 'failed', f'stopped after the limit of {a.timeout_per_step:g} s (--timeout-per-step)'
            except KeyboardInterrupt:
                self.kill(proc)
                self.interrupted = True
                status, reason = 'failed', 'interrupted'
        seconds = time.time() - t0
        if status == 'ok' and code != 0:
            status, reason = 'failed', f'exit status {code}'
        text = raw_log.read_bytes().decode('utf-8', errors='replace').replace('\r\n', '\n')
        raw_log.unlink()
        head = (f'# step {s.label}\n# command: {self.command_text(s)}\n# working directory: the scratch copy of the reproducibility package\n'
                f'# start (UTC): {start.isoformat()}\n# seconds: {seconds:.2f}\n# exit status: {code}\n\n')
        log_path.write_text(head + self.scrub(text), encoding='utf-8', newline='\n')
        shutil.copyfile(log_path, self.out / log_rel)
        self.say(f'          {"finished" if status == "ok" else "FAILED (" + reason + ")"} in {report.duration(seconds)}')
        rec = dict(id=s.id, name=s.name, command=self.command_text(s), status=status, reason=reason, returncode=code,
                   start=start.isoformat(), seconds=round(seconds, 2), evidence=None, stored_inputs=[],
                   reads_no_file=not s.reads, items=[],
                   extra=[], saved=[], log=log_rel, readme=s.readme, note=s.note, environment=s.env)
        if status == 'failed':
            tail = [line for line in text.strip().splitlines() if line.strip()][-1:] or ['']
            rec['last_line'] = self.scrub(tail[0])[:300]
            for o in s.writes:
                rec['items'].append(dict(file=o.path, step=s.id, kind=o.kind, sources=o.sources, verdict=None,
                                         failed=f'step failed ({reason})'))
            for e in s.expects:
                rec['items'].append(dict(file=f'printed by {s.script}', step=s.id, kind='printed line', label=e.label,
                                         sources=[steps.S_CHECKS], verdict=None, failed=f'step failed ({reason})'))
        return rec

    @staticmethod
    def kill(proc):
        """Stop a step and the processes it started."""
        try:
            if os.name == 'posix':
                os.killpg(proc.pid, signal.SIGTERM)
            else:
                # Windows: terminate() would stop only the script and leave its worker processes running
                done = subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], capture_output=True,
                                      stdin=subprocess.DEVNULL)
                if done.returncode != 0:
                    proc.terminate()
            proc.wait(timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            proc.kill()
            proc.wait()

    def save_state(self):
        state = dict(mode=self.mode, records=self.records, level=self.level)
        (self.workdir / STATE).write_text(json.dumps(state, indent=1, default=str), encoding='utf-8')

    # ------------------------------------------------------------ comparison
    def compare_step(self, s):
        items = []
        masks_on = self.mode == 'full-cluster'
        for o in s.writes:
            items.append(self.compare_output(s, o, masks_on))
        log = self.workdir / 'step_logs' / f'{s.id}_{s.name}.log'
        text = log.read_text(encoding='utf-8') if log.is_file() else ''
        for e in s.expects:
            items.append(self.compare_printed(s, e, text))
        for written, stored, pointer, masked in s.embedded:
            items.append(self.compare_embedded(s, written, stored, pointer, masked))
        return items

    def item(self, s, o, res, sha=None):
        d = dict(file=o.path, step=s.id, kind=o.kind, sources=o.sources)
        d.update(res.as_dict())
        if sha:
            d['sha256'] = sha
        return d

    def compare_output(self, s, o, masks_on):
        new_path = self.run / o.path
        if not new_path.is_file():
            res = compare.Result('existence')
            res.structural('the step did not write this file')
            return self.item(s, o, res.close())
        if o.path in steps.EXCLUDED_PATHS:
            return self.compare_excluded(s, o, new_path)
        new = compare.read_bytes(new_path)
        sha = compare.sha256_bytes(new)
        rec = self.manifest['files'][o.path]
        if o.kind == 'xlsx':
            return self.compare_workbook(s, o, new, sha)
        if o.kind == 'html':
            res = compare.compare_sha256(new, rec['sha256'], rec['bytes'])
            res.notes.append('compared with the SHA-256 of the submitted S1 File')
            self.check_reference_copy(o, res, rec)
            return self.item(s, o, res, sha)
        ref_path = self.s2 / o.path
        if not ref_path.is_file():
            res = compare.Result('existence')
            res.structural('the stored reference is missing from the folder paper/')
            return self.item(s, o, res.close(), sha)
        ref = self.stored_bytes(o.path)
        mask = compare.CLUSTER_MASKS.get(o.path, {}) if masks_on else {}
        if o.kind == 'json':
            res = compare.compare_json_bytes(new, ref, mask.get('json', ()))
            if masks_on and o.path == compare.SELFTEST_FILE:
                self.judge_masked_selftest(res, new, ref)
        elif o.kind == 'csv':
            res = compare.compare_csv_bytes(new, ref, mask.get('csv_columns', ()))
        elif o.kind == 'csv.gz':
            res = compare.compare_csv_gz_bytes(new, ref, mask.get('csv_columns', ()))
        elif o.kind in ('md', 'text', 'log'):
            res = compare.compare_text_bytes(new, ref, mask.get('line_regex', ()))
        else:
            res = compare.compare_bytes(new, ref)
        if o.path in self.tree_problems:
            same = 'equals' if sha == rec['sha256'] else 'also differs from'
            res.failed = max(res.failed, 1)
            res.first = (f'the stored reference in the folder paper/ does not match the manifest ({self.tree_problems[o.path]}); '
                         f'the regenerated file {same} the manifest' + (f'; first difference: {res.first}' if res.first else ''))
            res.verdict = DIFFERS
        d = self.item(s, o, res, sha)
        if o.pointers and o.kind == 'json':
            d['by_source'] = self.by_pointer(o, new, ref)
        return d

    def judge_masked_selftest(self, res, new, ref):
        """--mode full-cluster: max_rel_diff of the self-test is masked in cluster_checks.json (compare.CLUSTER_MASKS)
        because it depends on the computer; it is judged here against its tolerance, and a value above it makes the
        file differ, so the run fails."""
        try:
            f, e = json.loads(new.decode('utf-8')), json.loads(ref.decode('utf-8'))
            record, stored = compare.json_at(f, compare.SELFTEST_POINTER), compare.json_at(e, compare.SELFTEST_POINTER)
        except (UnicodeDecodeError, ValueError, KeyError, IndexError, TypeError):
            res.structural(f'{compare.SELFTEST_POINTER}: no self-test record to judge {compare.SELFTEST_RESIDUAL}')
            res.verdict = DIFFERS
            return
        failed = res.failed
        note = compare.judge_selftest_residual(res, record, stored, steps.OUT + 'cluster_selftest_ref.csv')
        if note:
            res.notes.append(note)
        if res.failed > failed:
            res.verdict = DIFFERS

    def by_pointer(self, o, new, ref):
        out = {}
        try:
            f, e = json.loads(new.decode('utf-8')), json.loads(ref.decode('utf-8'))
        except (UnicodeDecodeError, ValueError):
            return out
        for source, pointer in o.pointers.items():
            try:
                res = compare.compare_json_values(compare.json_at(f, pointer), compare.json_at(e, pointer))
            except (KeyError, IndexError, ValueError):
                res = compare.Result('values')
                res.structural(f'{pointer}: not present')
            res.close(bytes_equal=(new == ref))
            out[source] = dict(verdict=res.verdict, part=pointer, max_relative_difference=res.max_rel,
                               values_compared=res.values, first_difference=res.first)
        return out

    def check_reference_copy(self, o, res, rec):
        """When --reference-dir is given, the supplied copy of a submitted file must be the recorded one."""
        if not self.args.reference_dir:
            return None
        p = Path(self.args.reference_dir) / Path(o.path).name
        if not p.is_file():
            res.notes.append(f'{p.name} not found in the folder given with --reference-dir')
            return None
        data = compare.read_bytes(p)
        if compare.sha256_bytes(data) != rec['sha256']:
            res.structural(f'{p.name} in the folder given with --reference-dir is not the submitted file '
                           f'(SHA-256 {compare.sha256_bytes(data)}, expected {rec["sha256"]})')
            res.verdict = DIFFERS
            return None
        return data

    def compare_workbook(self, s, o, new, sha):
        rec = self.manifest['files'][o.path]
        res = compare.compare_xlsx_members(new, self.manifest['workbooks'][o.path])
        res.notes.append(f'compared with the content of the submitted {Path(o.path).name} (SHA-256 {rec["sha256"]}); '
                         'the bytes of a workbook change with every run because it stores the time of writing')
        ref = self.check_reference_copy(o, res, rec)
        if ref is not None:
            cells = compare.compare_xlsx_cells(new, ref)
            res.notes.append(f'cell by cell against the submitted workbook: {cells.values:,} cells compared, '
                             f'{cells.differing} within tolerance, {cells.failed} differing')
            if res.verdict == DIFFERS and cells.verdict != DIFFERS:
                # members differ in their bytes, every cell agrees: the verdict of the cell comparison stands
                cells.notes = res.notes + [f'workbook members differ in bytes ({res.first})']
                cells.verdict = WITHIN
                res = cells
            elif cells.verdict == DIFFERS and res.verdict != DIFFERS:
                res.structural(cells.first)
                res.verdict = DIFFERS
        return self.item(s, o, res, sha)

    def compare_excluded(self, s, o, new_path):
        """One of the eight large outputs after a full rerun: its content with the wheel and version columns set back
        to the wheel and version of the study must have the recorded SHA-256 (of the decompressed content)."""
        name = Path(o.path).name
        exp = self.manifest['excluded_cluster'][name]
        res = compare.Result('SHA-256 of the decompressed content, columns '
                             + ' and '.join(compare.EXCLUDED_MASK_COLUMNS) + ' masked')
        res.values = 1
        opener = gzip.open if name.endswith('.gz') else open
        wheel = self.manifest['s2_tree'][steps.WHEEL]['sha256']
        back = {'wheel_sha256': (wheel, compare.STUDY_WHEEL_SHA256),
                'panel_mic_version': (env.PANEL_MIC, compare.STUDY_PANEL_MIC_VERSION)}
        with opener(new_path, 'rb') as fh:
            digest, size, rows, replaced, problems = compare.masked_csv_digest_columns(
                fh, [(c, *back[c]) for c in compare.EXCLUDED_MASK_COLUMNS])
        for c in compare.EXCLUDED_MASK_COLUMNS:
            res.masked.append(f'column {c} ({replaced[c]:,} of {rows:,} rows)')
        want = exp.get('sha256_uncompressed', exp['sha256'] if not name.endswith('.gz') else None)
        for p in problems:
            res.structural(p)
        if want is None:
            res.structural('the manifest holds no SHA-256 of the decompressed content of this file')
        elif digest != want:
            original = Path(self.args.cluster_assets) / name if self.args.cluster_assets else None
            if original is not None and fetch.check(original, exp['bytes'], exp['sha256']) == 'ok':
                with opener(new_path, 'rb') as f1, opener(original, 'rb') as f2:
                    res = compare.compare_csv_streams(f1, f2, compare.EXCLUDED_MASK_COLUMNS)
                res.notes.append('the masked SHA-256 differs from the recorded one; compared value by value with the original file')
            else:
                res.structural(f'masked SHA-256 {digest} ({size:,} bytes), expected {want}; supply the original files with '
                               '--cluster-assets for a value-by-value comparison')
        if res.verdict is None:
            res.close(by_design=True)
        return self.item(s, o, res, compare.sha256_file(new_path))

    def compare_printed(self, s, e, text):
        res = compare.Result('printed line')
        res.values = 1
        found = None
        for line in text.splitlines():
            m = re.match(e.regex, line)
            if m:
                found = (line.strip(), m.groups())
        if found is None:
            res.structural('the expected line was not printed')
        elif found[1] != e.expected:
            res.hard('printed line', found[0], 'the values ' + ', '.join(e.expected))
        d = dict(file=f'printed by {s.script}', step=s.id, kind='printed line', label=e.label, sources=[steps.S_CHECKS],
                 printed=found[0] if found else None)
        d.update(res.close(bytes_equal=True).as_dict())
        return d

    def compare_embedded(self, s, written, stored, pointer, measured):
        """A check file of the preflight against the part of a stored JSON file that records the same check.
        measured: pointer of a field that holds the largest relative difference the script found between its
        values and a stored reference (max_rel_diff of the self-test). That field depends on the computer, so it is
        not compared with the stored value; it is judged against its tolerance (compare.judge_selftest_residual),
        and a value above it makes the item differ. The other fields are compared as usual."""
        new_path, ref_path = self.run / written, self.s2 / stored
        if not new_path.is_file():
            res = compare.Result('existence')
            res.structural('the step did not write this file')
            res.close()
        else:
            f = json.loads(new_path.read_text(encoding='utf-8'))
            e = compare.json_at(json.loads(ref_path.read_text(encoding='utf-8')), pointer)
            res = compare.compare_json_values(f, e, [measured] if measured else ())
            res.basis = 'values'
            res.masked = []
            if measured:
                if measured.lstrip('/') != compare.SELFTEST_RESIDUAL:
                    raise ValueError(f'step {s.id}: only {compare.SELFTEST_RESIDUAL} can be judged against a tolerance')
                note = compare.judge_selftest_residual(res, f, e, s.refs[0])
                if note:
                    res.notes.append(note)
            res.close(bytes_equal=(res.failed == 0 and res.differing == 0))
        d = dict(file=written, step=s.id, kind='json', sources=[steps.S_CLUSTER], reference=f'{stored}, part {pointer}')
        d.update(res.as_dict())
        return d

    # ------------------------------------------------------------ files kept with the report
    def collect(self, s):
        extra, saved = [], []
        for rel in s.extra:
            p = self.run / rel
            if not p.is_file():
                continue
            size = p.stat().st_size
            entry = dict(file=rel, bytes=size, sha256=compare.sha256_file(p))
            if size <= SAVE_LIMIT:
                dst = self.out / 'outputs' / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                if rel.endswith('.json') or rel.endswith('.txt'):
                    dst.write_text(self.scrub(p.read_text(encoding='utf-8', errors='replace')), encoding='utf-8', newline='\n')
                else:
                    shutil.copyfile(p, dst)
                entry['saved_as'] = 'outputs/' + rel
            extra.append(entry)
        for rel in s.saved:
            p = self.run / rel
            if p.is_file():
                dst = self.out / 'figures' / Path(rel).name
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p, dst)
                saved.append(dict(file=rel, bytes=p.stat().st_size, sha256=compare.sha256_file(p), saved_as='figures/' + Path(rel).name))
        for o in s.writes:
            p = self.run / o.path
            if p.is_file() and o.kind in ('xlsx', 'html'):
                dst = self.out / 'tables' / Path(o.path).name
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p, dst)
        return extra, saved

    def save_differing(self):
        """Keep a copy of every regenerated file that is not identical to its reference."""
        for rec in self.records.values():
            for it in rec['items']:
                if it.get('verdict') in (WITHIN, DIFFERS) and it.get('kind') not in ('printed line', 'xlsx', 'html'):
                    p = self.run / it['file']
                    if p.is_file() and p.stat().st_size <= SAVE_LIMIT:
                        dst = self.out / 'outputs' / it['file']
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(p, dst)
                        it['saved_as'] = 'outputs/' + it['file']

    def undeclared(self):
        """Files in the scratch copy that no step of the table declares."""
        known = set(self.manifest['s2_tree']) | set(self.raw_paths) | set(self.asset_paths) | set(steps.SPAIN_TEXTS)
        for s in steps.all_steps():
            known |= set(s.outputs()) | set(s.extra) | set(s.saved) | {e[0] for e in s.embedded}
        found = []
        for p in sorted(self.run.rglob('*')):
            if not p.is_file():
                continue
            rel = p.relative_to(self.run).as_posix()
            if rel in known or rel.startswith('cluster_store/') or '__pycache__' in rel:
                continue
            found.append(dict(file=rel, bytes=p.stat().st_size))
        return found

    # ------------------------------------------------------------ end
    def incomplete(self):
        """Steps that were not rerun because a file the run needed could not be downloaded."""
        found = (self.records.get(s.id) for s in self.steps)
        return [s.id for s, rec in zip(self.steps, found)
                if rec and rec['status'] == 'not rerun' and rec.get('reason') == DOWNLOAD_FAILED]

    def exit_code(self):
        """130 interrupted; 1 an output differs, a step failed or a file has other content than recorded; 3 nothing
        of that, and a download that the run needed failed (incomplete); 0 otherwise."""
        if self.interrupted:
            return 130
        bad = bool(self.tree_problems) or any(i['status'] == 'wrong' for i in self.inputs)
        for rec in self.records.values():
            bad = bad or rec['status'] == 'failed' or any(it.get('verdict') == DIFFERS for it in rec['items'])
        if bad:
            return 1
        return EXIT_INCOMPLETE if self.incomplete() else 0

    def finish(self):
        self.save_differing()
        other = self.undeclared() if self.run.is_dir() else []
        store = self.run / 'cluster_store'
        store_bytes = sum(p.stat().st_size for p in store.rglob('*') if p.is_file()) if store.is_dir() else None
        code = self.exit_code()
        data = report.build(self, other, store_bytes, code)
        (self.out / 'report.json').write_text(json.dumps(data, indent=1, ensure_ascii=False) + '\n', encoding='utf-8', newline='\n')
        (self.out / 'report.md').write_text(report.markdown(data), encoding='utf-8', newline='\n')
        shutil.rmtree(self.tmp, ignore_errors=True)
        if self.made_workdir and not self.args.keep_workdir:
            shutil.rmtree(self.workdir, ignore_errors=True)
        elif not self.args.keep_workdir and not self.args.reuse_workdir and self.args.workdir:
            shutil.rmtree(self.workdir, ignore_errors=True)
        t = data['totals']
        self.say()
        self.say(f'identical: {t["identical"]}   agrees within tolerance: {t["agrees within tolerance"]}   '
                 f'differs: {t["differs"]}   not rerun: {t["not rerun"]}   failed steps: {t["failed steps"]}')
        self.say(f'report: {self.out / "report.md"}')
        if code == EXIT_INCOMPLETE:
            self.say('incomplete: a download that the run needed failed; the steps that depend on it were not rerun')
        self.say(f'exit status {code}')
        return code


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:                                           # a console that cannot show a character must not stop the run
            stream.reconfigure(errors='backslashreplace')
        except (AttributeError, ValueError):
            pass
    args = parse_args(argv)
    if args.list_steps:
        try:
            list_steps()
        except BrokenPipeError:
            sys.stderr.close()
        return 0
    try:
        r = Runner(args)
        r.prepare_environment()
        r.prepare_folders()
    except (EnvironmentError, ValueError, FileNotFoundError) as err:
        print(f'reproduce.py: {err}', file=sys.stderr)
        return 2
    try:
        r.check_reference_tree()
        r.prepare_inputs()
        r.copy_tree()
        r.plan()
        r.announce()
        r.execute()
    except KeyboardInterrupt:
        r.interrupted = True
    return r.finish()
