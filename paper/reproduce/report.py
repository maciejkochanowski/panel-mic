"""The report of a run: report.json (all data, stable keys) and report.md (the same, to read).

A verdict is one of "identical", "agrees within tolerance", "differs" or "not rerun (reason)". An item that was
not rerun is never counted as agreeing, and the report says for every item whether it was recomputed in this
run, recomputed from stored upstream files, checked on stored results only, or not rerun.

Standard library only.
"""
import datetime
import math
import os
from pathlib import Path

from . import __version__, compare, env, fetch, manifest, steps
from .compare import DIFFERS, IDENTICAL, WITHIN

SCHEMA = 1
ZIP_HASH_FILE = 'S2_File.zip.sha256'      # optional, next to reproduce.py: SHA-256 of the S2_File.zip this tree was packed into

SOURCE_ORDER = ['Table S1', 'Table S2', 'Table S3', 'Table S4', 'Table S5', 'Table S6', 'Table S7', 'S1 File', 'Fig 1', 'Fig 2', 'Fig 3', 'Fig 4',
                'Fig 5', 'S1 Fig', steps.S_S5, steps.S_RESULTS] + ['README step %d' % i for i in range(1, 7)] + [steps.S_CHECKS,
                                                                                                    steps.S_CLUSTER]

STORED_ONLY_NOTES = {
    'work/hp/out/cluster_selftest_ref.csv': 'reference of the preflight self-test, written by a pilot run of the '
                                            'clustered-sampling study; an input of this run',
}


class Scrubber:
    """Replace the folders of this computer by neutral names in text that is stored with the report.

    Where the path separator is a backslash (Windows), a folder is also found when it is written with forward
    slashes or with doubled backslashes (as inside JSON text), and the rest of such a path is left as written."""

    def __init__(self, pairs, sep=os.sep):
        seen = {}
        for path, token in pairs:
            text = str(path)
            if len(text) > 1 and text not in seen:
                seen[text] = token
        self.pairs = sorted(seen.items(), key=lambda kv: -len(kv[0]))
        self.sep = sep

    def __call__(self, text):
        for path, token in self.pairs:
            text = text.replace(path, token)
            if self.sep != '/':
                text = text.replace(path.replace(self.sep, self.sep * 2), token)
                text = text.replace(path.replace(self.sep, '/'), token)
        return text


def duration(seconds):
    if seconds is None:
        return ''
    if seconds < 60:
        return f'{seconds:.1f} s'
    m, s = divmod(int(round(seconds)), 60)
    if m < 60:
        return f'{m} min {s:02d} s'
    h, m = divmod(m, 60)
    return f'{h} h {m:02d} min'


def _rel(x):
    if x is None:
        return ''
    if x == 0:
        return '0'
    if x == math.inf:
        return 'not finite'
    return f'{x:.3g}'


# ---------------------------------------------------------------- data
def statement(rec):
    """One sentence saying what this run did for a step."""
    if rec['status'] == 'not rerun':
        return f'Not rerun: {rec["reason"]}.'
    if rec['status'] == 'failed':
        return f'The step failed ({rec["reason"]}); nothing was compared.'
    ev = rec['evidence']
    if ev == steps.FROM_RAW:
        if rec.get('reads_no_file'):
            return 'Computed in this run; the script reads no data file.'
        return 'Recomputed in this run from the raw inputs.'
    if ev == steps.FROM_STORED:
        if rec['stored_inputs']:
            return ('Recomputed in this run; these inputs were taken as stored, not recomputed: '
                    + ', '.join(rec['stored_inputs']) + '.')
        return 'Recomputed in this run from stored outputs of the clustered-sampling study.'
    if ev == steps.ON_STORED:
        return 'Not recomputed: the check was run on stored results.'
    return ''


def _item_state(it):
    if it.get('not_rerun'):
        return 'not rerun'
    if it.get('failed'):
        return 'failed'
    return it['verdict']


def _verdict_text(states, reasons):
    """Verdict of a group of items: the least favourable verdict, and how many items were not rerun or failed."""
    verdicts = [s for s in states if s in (IDENTICAL, WITHIN, DIFFERS)]
    parts = []
    if verdicts:
        parts.append(compare.worst(verdicts))
    n_not = states.count('not rerun')
    n_failed = states.count('failed')
    if n_failed:
        parts.append(f'{n_failed} of {len(states)} failed' if verdicts or n_not else 'step failed')
    if n_not:
        reason = '; '.join(sorted(set(reasons)))
        parts.append((f'{n_not} of {len(states)} ' if verdicts or n_failed else '') + f'not rerun ({reason})')
    return '; '.join(parts)


def build(run, undeclared, store_bytes, exit_status):
    """Collect everything the report says from a finished Runner."""
    m = run.manifest
    records = [run.records[s.id] for s in run.steps if s.id in run.records]
    for rec in records:
        rec['statement'] = statement(rec)
    items = [dict(it, evidence=rec['evidence'], step_name=rec['name']) for rec in records for it in rec['items']]

    totals = {IDENTICAL: 0, WITHIN: 0, DIFFERS: 0, 'not rerun': 0, 'failed': 0}
    for it in items:
        totals[_item_state(it)] += 1
    totals['items'] = len(items)
    totals['steps'] = len(records)
    totals['steps run'] = sum(r['status'] == 'ok' for r in records)
    totals['failed steps'] = sum(r['status'] == 'failed' for r in records)
    totals['steps not rerun'] = sum(r['status'] == 'not rerun' for r in records)
    totals['written, no stored reference'] = sum(len(r['extra']) for r in records)
    totals['saved, not compared'] = sum(len(r['saved']) for r in records)
    reasons = {}
    for r in records:
        if r['status'] == 'not rerun':
            reasons[r['reason']] = reasons.get(r['reason'], 0) + 1

    sources = []
    for name in SOURCE_ORDER:
        mine = [it for it in items if name in it.get('sources', ())]
        if not mine:
            continue
        states, rs, rel, files, evidence = [], [], 0.0, [], []
        for it in mine:
            part = it.get('by_source', {}).get(name)
            state = part['verdict'] if part and _item_state(it) in (IDENTICAL, WITHIN, DIFFERS) else _item_state(it)
            states.append(state)
            if it.get('not_rerun'):
                rs.append(it['not_rerun'])
            rel = max(rel, (part or it).get('max_relative_difference') or 0.0)
            label = it['file'] + (f' (part {part["part"]})' if part else '')
            if it.get('label'):
                label = f'{it["label"]} ({it["file"]})'
            if label not in files:
                files.append(label)
            ev = it.get('evidence') or steps.NOT_RERUN
            if ev not in evidence:
                evidence.append(ev)
        compared = any(st in (IDENTICAL, WITHIN, DIFFERS) for st in states)
        sources.append(dict(source=name, verdict=_verdict_text(states, rs), evidence=evidence, files=files,
                            items=len(mine), max_relative_difference=rel if compared else None))

    reported = {it['file'] for it in items} | {e['file'] for r in records for e in r['extra']}
    stored_only = []
    for rel_path in sorted(m['s2_tree']) if run.mode == 'standard' else ():
        if (rel_path.startswith(steps.OUT) or rel_path.startswith('data/')) and rel_path not in reported:
            inputs = {steps.NARMS_RAW, steps.REGISTRY, steps.SPAIN}
            if rel_path in inputs:
                continue
            stored_only.append(dict(file=rel_path, note=STORED_ONLY_NOTES.get(rel_path, 'no step of this run writes it')))

    zip_hash = None
    p = run.s2 / ZIP_HASH_FILE
    if p.is_file():
        zip_hash = p.read_text(encoding='utf-8').split()[0]
    lock = {}
    for name in ('requirements_analysis.txt', 'requirements_cluster.txt', 'requirements_page.txt',
                 'requirements_analysis.lock.txt', 'requirements_cluster.lock.txt', 'requirements_page.lock.txt'):
        f = run.s2 / name
        lock[name] = compare.sha256_file(f) if f.is_file() else None

    def packages(info, names):
        return {n: info.get('packages', {}).get(n) for n in names}

    main_names = ['numpy', 'scipy', 'pandas', 'pyarrow', 'statsmodels', 'matplotlib', 'scienceplots', 'openpyxl',
                  'pillow', 'mpmath', 'panel-mic', 'nodejs-wheel-binaries']
    # platform facts of the interpreter that runs the steps of this mode
    info = run.env_info if run.mode == 'standard' or 'error' in run.cluster_info else run.cluster_info
    libc_name, libc_version = env.c_library(info)
    facts = dict(c_library=libc_name, c_library_version=libc_version, python=info.get('python'),
                 python_compiler=info.get('compiler'), architecture=info.get('machine'),
                 processor_reports_fma=run.processor['fma'], processor_reports_avx2=run.processor['avx2'],
                 processor_flags_source=run.processor['source'],
                 expm1_check=dict(argument=env.EXPM1_ARGUMENT, found=info.get('expm1_check'),
                                  fma_variant=env.EXPM1_FMA, generic_variant=env.EXPM1_GENERIC))
    environment = dict(
        python=run.env_info.get('python'), implementation=run.env_info.get('implementation'),
        platform=run.env_info.get('platform'), system=run.env_info.get('system'), machine=run.env_info.get('machine'),
        cpu_count=os.cpu_count(), longdouble_mantissa_bits=run.env_info.get('longdouble_mantissa_bits'),
        packages=packages(run.env_info, main_names), pins=run.pins,
        node=dict(version=run.node['version'], source=run.node['source']) if run.node else None,
        pandoc=run.pandoc['version'] if run.pandoc else None,
        fonts=run.env_info.get('fonts'), requirement_files_sha256=lock,
        variables_set_for_the_steps=dict(MPLBACKEND='Agg', PYTHONHASHSEED='0', PYTHONDONTWRITEBYTECODE='1',
                                         PYTHONIOENCODING='utf-8', TMPDIR='<workdir>/tmp', PYTHONPATH='(removed)'))
    if run.cluster_reason:
        cluster_env = dict(error=run.cluster_reason)
    elif run.cluster_info is run.env_info:
        cluster_env = dict(same_interpreter=True, pins=run.cluster_pins)
    else:
        ci = run.cluster_info
        cluster_env = dict(python=ci.get('python'), platform=ci.get('platform'),
                           longdouble_mantissa_bits=ci.get('longdouble_mantissa_bits'),
                           packages=packages(ci, main_names), pins=run.cluster_pins)

    page_info = getattr(run, 'page_info', None) or {}
    if getattr(run, 'page_reason', None):
        page_env = dict(error=run.page_reason)
    elif not page_info:
        page_env = None
    elif page_info is run.env_info:
        page_env = dict(same_interpreter=True, pins=run.page_pins)
    else:
        page_env = dict(python=page_info.get('python'), packages=packages(page_info, ['numpy', 'scipy', 'panel-mic']),
                        pins=run.page_pins)

    finished = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    a = run.args
    return dict(
        schema=SCHEMA, title='Rerun of the analysis of the reproducibility package', driver_version=__version__,
        started_utc=run.started.isoformat(), finished_utc=finished.isoformat(),
        elapsed_seconds=round((finished - run.started).total_seconds(), 1),
        step_seconds=round(sum(r['seconds'] or 0 for r in records if not r.get('earlier_invocation')), 1),
        mode=run.mode, offline=bool(a.offline),
        options=dict(only=a.only, skip=a.skip, fail_fast=a.fail_fast, timeout_per_step=a.timeout_per_step,
                     reference_dir=bool(a.reference_dir), manuscript=bool(a.manuscript),
                     cryptic_dir=bool(a.cryptic_dir), cluster_python=bool(a.cluster_python),
                     page_python=bool(a.page_python),
                     cluster_assets=bool(a.cluster_assets), fetch_assets=bool(a.fetch_assets),
                     workers=a.workers if run.mode == 'full-cluster' else None,
                     cluster_scale=a.cluster_scale if run.mode == 'full-cluster' else None,
                     reuse_workdir=bool(a.reuse_workdir), compare_only=bool(a.compare_only)),
        s2_tree_sha256=m['s2_tree_sha256'], s2_zip_sha256=zip_hash,
        s2_wheel=dict(file=steps.WHEEL, panel_mic=env.PANEL_MIC,
                      sha256=(m['s2_tree'].get(steps.WHEEL) or {}).get('sha256')),
        manifest_sha256=compare.sha256_file(manifest.manifest_path(run.s2)),
        tolerance_relative=compare.TOL_REL,
        release_assets=dict(repository=fetch.RELEASE_REPOSITORY, tag=fetch.RELEASE_TAG),
        exit_status=exit_status, interrupted=run.interrupted,
        incomplete=bool(run.incomplete()), steps_not_rerun_download_failed=run.incomplete(),
        download_failures=run.download_failures, notes=list(run.notes), platform_facts=facts,
        totals=totals, not_rerun_reasons=reasons, sources=sources, steps=records, files=items,
        stored_files_not_written_in_this_run=stored_only,
        undeclared_files=undeclared, cluster_store_bytes=store_bytes,
        reference_tree=dict(files_checked=len(m['s2_tree']),
                            problems=[dict(file=k, problem=v) for k, v in sorted(run.tree_problems.items())],
                            line_ends_converted=list(run.line_ends)),
        inputs=run.inputs, environment=environment, cluster_environment=cluster_env, page_environment=page_env)


# ---------------------------------------------------------------- Markdown
def _table(header, rows):
    def cell(v):
        return str(v).replace('|', '\\|').replace('\n', ' ')
    out = ['| ' + ' | '.join(header) + ' |', '|' + '---|' * len(header)]
    out += ['| ' + ' | '.join(cell(v) for v in row) + ' |' for row in rows]
    return out


def _item_verdict(it):
    if it.get('not_rerun'):
        return f'not rerun ({it["not_rerun"]})'
    if it.get('failed'):
        return it['failed']
    return it['verdict']


def exit_text(d):
    """What the exit status of a run means."""
    code = d['exit_status']
    if code == 0:
        return 'no compared output differs and no step failed'
    if d.get('interrupted'):
        return 'the run was interrupted'
    if code == 3:
        return ('incomplete: a download that the run needed failed, and the steps that depend on it were not rerun; '
                'no compared output differs and no step failed')
    return 'at least one output differs or one step failed'


def _yes_no(value):
    return 'not determined' if value is None else ('yes' if value else 'no')


def _libc_text(facts):
    if facts['c_library']:
        return f'{facts["c_library"]} {facts["c_library_version"] or "(version not determined)"}'
    return f'not determined (Python built with {facts["python_compiler"]})'


def markdown(d):
    L = []
    w = L.append
    t = d['totals']
    w('# Rerun of the analysis of the reproducibility package')
    w('')
    w(f'Exit status: {d["exit_status"]} ({exit_text(d)}).')
    w('')
    w(f'- Mode: {d["mode"]}' + (', offline (no network used)' if d['offline'] else ''))
    w(f'- Started (UTC): {d["started_utc"]}; finished: {d["finished_utc"]}; elapsed {duration(d["elapsed_seconds"])}, '
      f'of which {duration(d["step_seconds"])} in the steps')
    w(f'- Driver: reproduce.py {d["driver_version"]}')
    w(f'- Analysis tree of the reproducibility package: {d["reference_tree"]["files_checked"]} files, SHA-256 of the list of their checksums {d["s2_tree_sha256"]}')
    if d['s2_zip_sha256']:
        w(f'- S2_File.zip: SHA-256 {d["s2_zip_sha256"]}')
    w(f'- Expected-outputs manifest: SHA-256 {d["manifest_sha256"]}')
    w(f'- Relative tolerance for floating-point values: {d["tolerance_relative"]:g}; text, integers and structure must be equal')
    f = d['platform_facts']
    w(f'- C library: {_libc_text(f)}; Python {f["python"]}; architecture {f["architecture"]}')
    w(f'- Processor reports FMA: {_yes_no(f["processor_reports_fma"])}; AVX2: {_yes_no(f["processor_reports_avx2"])}'
      + (f' (flags of {f["processor_flags_source"]})' if f['processor_flags_source'] else
         ' (read from /proc/cpuinfo on Linux only)'))
    opts = [k for k in ('only', 'skip') if d['options'].get(k)]
    if opts:
        w('- Selection: ' + ', '.join(f'--{k} {d["options"][k]}' for k in opts))
    if d['options'].get('cluster_scale') == 'pilot':
        w('- Trial of the machinery with `--cluster-scale pilot`: the study ran on its small pilot grid, so its outputs '
          'are not the stored ones and the verdicts of this run say nothing about the stored results')
    w('')
    for note in d['notes']:
        w('Note: ' + note)
        w('')

    w('## Environment')
    w('')
    e = d['environment']
    rows = [['Python', f'{e["python"]} ({e["implementation"]})'], ['Platform', e['platform']],
            ['C library', _libc_text(f)],
            ['Machine', f'{e["machine"]}, {e["cpu_count"]} logical CPUs'],
            ['Processor reports FMA', _yes_no(f['processor_reports_fma'])],
            ['Processor reports AVX2', _yes_no(f['processor_reports_avx2'])],
            [f'`math.expm1({f["expm1_check"]["argument"]})`', f['expm1_check']['found'] or 'not determined'],
            ['Long double mantissa bits', e['longdouble_mantissa_bits']]]
    rows += [[k, v if v else 'not installed'] for k, v in e['packages'].items()]
    rows.append(['Node.js', f'{e["node"]["version"]} ({e["node"]["source"]})' if e['node'] else 'not found'])
    if e['pandoc']:
        rows.append(['pandoc', e['pandoc']])
    if e['fonts'] is not None:
        rows.append(['Fonts', '; '.join(f'{k}: {v or "not installed"}' for k, v in e['fonts'].items())])
    for k, v in e['requirement_files_sha256'].items():
        rows.append([k, f'SHA-256 {v}' if v else 'not present'])
    L.extend(_table(['Item', 'Value'], rows))
    w('')

    def pins_text(p, label):
        if not p:
            return
        line = (f'{label}: {p["packages_at_pinned_version"]} of {p["packages_pinned"]} packages at the versions of '
                f'`{p["requirements"]}`; Python {p["python_found"]}, pinned {p["python_pinned"]}')
        line += ' (same).' if p['python_matches'] else ' (differs).'
        w(line)
        if p['packages_other_version']:
            w('Other versions: ' + ', '.join(p['packages_other_version']) + '.')
        if p['packages_missing']:
            w('Not installed: ' + ', '.join(p['packages_missing']) + '.')
        w('')
    pins_text(e['pins'], 'Analysis environment')
    c = d['cluster_environment']
    if c:
        if c.get('error'):
            w(f'Environment of the clustered-sampling study: not used, {c["error"]}.')
            w('')
        else:
            if not c.get('same_interpreter'):
                w(f'Environment of the clustered-sampling study (interpreter given with --cluster-python): Python {c["python"]}, '
                  + ', '.join(f'{k} {v}' for k, v in c['packages'].items() if v) + f'; {c["platform"]}; long double mantissa bits {c["longdouble_mantissa_bits"]}.')
                w('')
            pins_text(c.get('pins'), 'Environment of the clustered-sampling study')
    pg = d.get('page_environment')
    if pg:
        if pg.get('error'):
            w(f'Environment that builds S1 File: not used, {pg["error"]}.')
            w('')
        else:
            if not pg.get('same_interpreter'):
                w(f'Environment that builds S1 File (interpreter given with --page-python, used by build_page.py only): '
                  f'Python {pg["python"]}, ' + ', '.join(f'{k} {v}' for k, v in pg['packages'].items() if v) + '.')
                w('')
            pins_text(pg.get('pins'), 'Environment that builds S1 File')
    x = f['expm1_check']
    w('The C library selects variants of its mathematical functions when a program starts, from the features the '
      'processor reports, and the variants round a small share of their results differently. Some builds of glibc '
      'have a variant of `expm1` that uses the FMA instruction and others do not, so the build of the C library and '
      'the processor decide the result, not the version number of the library. The call in the table shows which '
      'variant this computer uses. In the tests behind this driver, on processors with FMA and AVX2, glibc 2.36, '
      f'2.39 and 2.41 and the AlmaLinux 9.9 build of glibc 2.34 (2.34-290.el9_9) returned {x["fma_variant"]}; with '
      'glibc 2.36, 2.39 and 2.41 the stored `data/narms_strata_audit.csv` was then rewritten byte for byte, as on '
      'the compute nodes of the cluster that wrote it (glibc 2.34, build not recorded). The glibc 2.35 of Ubuntu '
      f'22.04 and the builds 2.34-125.el9_5.8 and 2.28 (RHEL 8) returned {x["generic_variant"]}, as did every tested '
      'build with the FMA variants switched off; one to eight p-values of that file then differed from the stored '
      'ones in the last digits (relative difference at most 1.8e-15), which this report calls "agrees within '
      'tolerance". Other systems were not tested.')
    w('')
    w('Variables set for every step: ' + ', '.join(f'{k}={v}' for k, v in e['variables_set_for_the_steps'].items()) + '.')
    w('')
    w('## Inputs that are not part of the reproducibility package')
    w('')
    if d['inputs']:
        L.extend(_table(['File', 'State', 'Source', 'Bytes', 'SHA-256 required'],
                        [[i['file'], i['status'], i['source'], f'{i["bytes"]:,}', i['sha256']] for i in d['inputs']]))
    else:
        w('None were used in this mode.')
    w('')

    w('## Totals')
    w('')
    w('Each compared file and each printed check is one item.')
    w('')
    L.extend(_table(['Verdict', 'Items'],
                    [[IDENTICAL, t[IDENTICAL]], [WITHIN, t[WITHIN]], [DIFFERS, t[DIFFERS]],
                     ['not rerun', t['not rerun']], ['step failed, not compared', t['failed']]]))
    w('')
    w(f'Steps: {t["steps run"]} run, {t["failed steps"]} failed, {t["steps not rerun"]} not rerun, of {t["steps"]}. '
      f'An item that was not rerun is not counted as agreeing.')
    if d['steps_not_rerun_download_failed']:
        n = len(d['steps_not_rerun_download_failed'])
        w('')
        w(f'This run is incomplete: {n} step{"s" if n != 1 else ""} ({", ".join(d["steps_not_rerun_download_failed"])}) '
          'could not be rerun because a download failed (see "Inputs that are not part of the reproducibility package").')
    if d['not_rerun_reasons']:
        w('')
        w('Reasons for steps that were not rerun:')
        w('')
        for reason, n in sorted(d['not_rerun_reasons'].items()):
            w(f'- {reason}: {n} step{"s" if n != 1 else ""}')
    w('')

    if d['reference_tree']['problems']:
        w('## Stored files that do not match the manifest')
        w('')
        w('These files of the folder paper/ differ from the files as shipped. Any result that depends on them is affected.')
        w('')
        L.extend(_table(['File', 'Found'], [[p['file'], p['problem']] for p in d['reference_tree']['problems']]))
        w('')

    converted = d['reference_tree'].get('line_ends_converted') or []
    if converted:
        w('## Stored files with converted line ends')
        w('')
        w(f'{len(converted)} of the {d["reference_tree"]["files_checked"]} stored files of the folder paper/ have CRLF '
          'line ends where the recorded files have LF (see the note at the top). With LF put back, each has the '
          'recorded size and SHA-256, and these restored bytes were used in the scratch copy and as the stored '
          'references. The files are listed in `report.json` (`reference_tree`, `line_ends_converted`). An output '
          'is "identical" only when its bytes are the recorded ones.')
        w('')

    w('## Tables, figures and number sources')
    w('')
    L.extend(_table(['Source', 'Verdict', 'How obtained in this run', 'Files compared', 'Largest relative difference'],
                    [[s['source'], s['verdict'], '; '.join(s['evidence']), '; '.join(s['files']),
                      _rel(s['max_relative_difference'])] for s in d['sources']]))
    w('')
    w('Figures are compared through their facts files (plotted values, limits and texts); the redrawn images are '
      'saved in `figures/` and are not compared, because their pixels depend on the fonts of the computer.'
      + (' The workbooks S1 to S7 Table store the time of writing, so they are compared by content with the submitted '
         'workbooks; the regenerated workbooks and S1 File are saved in `tables/`.' if d['mode'] == 'standard' else
         ' This mode runs only steps of the clustered-sampling study; the other outputs of the reproducibility package are outside its scope.'))
    w('')

    w('## What this run did, step by step')
    w('')
    rows = []
    for r in d['steps']:
        verdicts = [_item_state(i) for i in r['items']]
        if r['status'] == 'ok':
            v = _verdict_text(verdicts, []) if verdicts else 'ran; nothing to compare'
        elif r['status'] == 'failed':
            v = f'failed ({r["reason"]})'
        else:
            v = f'not rerun ({r["reason"]})'
        rows.append([r['id'], r['name'], f'`{r["command"]}`', '' if r['returncode'] is None else r['returncode'],
                     (r['start'] or '')[11:19], duration(r['seconds']) + (' (earlier invocation)' if r.get('earlier_invocation') else ''),
                     len(r['items']), v, r['statement']])
    L.extend(_table(['Step', 'Name', 'Command', 'Exit', 'Start (UTC)', 'Time', 'Items', 'Verdict', 'What was done'], rows))
    w('')

    w('## Compared files and checks')
    w('')
    rows = []
    for it in d['files']:
        if it.get('not_rerun') or it.get('failed'):
            continue
        name = it['file'] if not it.get('label') else f'{it["label"]} ({it["file"]})'
        if it.get('reference'):
            name += f' against {it["reference"]}'
        rows.append([it['step'], name, it['verdict'], it['evidence'], it['compared_by'], f'{it["values_compared"]:,}',
                     it['values_differing_within_tolerance'], it['values_differing'], _rel(it['max_relative_difference'])])
    if rows:
        L.extend(_table(['Step', 'File or check', 'Verdict', 'How obtained', 'Compared by', 'Values compared',
                         'Within tolerance', 'Differing', 'Largest relative difference'], rows))
    else:
        w('Nothing was compared in this run.')
    w('')

    notable = [it for it in d['files'] if it.get('verdict') in (WITHIN, DIFFERS) or it.get('masked_fields') or it.get('notes')]
    if notable:
        w('## Details')
        w('')
        for it in notable:
            w(f'- `{it["file"]}` (step {it["step"]}): {it["verdict"]}.' +
              (f' First difference: {it["first_difference"]}.' if it.get('first_difference') else '') +
              (f' Not compared: {"; ".join(it["masked_fields"])}.' if it.get('masked_fields') else '') +
              (' ' + '. '.join(n[0].upper() + n[1:] for n in it['notes']) + '.' if it.get('notes') else '') +
              (f' Regenerated file kept as `{it["saved_as"]}`.' if it.get('saved_as') else ''))
        w('')

    failed = [r for r in d['steps'] if r['status'] == 'failed']
    if failed:
        w('## Failed steps')
        w('')
        for r in failed:
            w(f'- Step {r["id"]} {r["name"]}: {r["reason"]}. Last line of its output: `{r.get("last_line", "")}`. Log: `{r["log"]}`.')
        w('')

    w('## Not rerun')
    w('')
    skipped = [r for r in d['steps'] if r['status'] == 'not rerun']
    if skipped:
        rows = []
        for r in skipped:
            files = ', '.join(i['file'] if not i.get('label') else i['label'] for i in r['items']) or 'writes no compared file'
            rows.append([r['id'], r['name'], r['reason'], files])
        L.extend(_table(['Step', 'Name', 'Reason', 'Outputs not checked in this run'], rows))
    else:
        w('Every step of this mode was run.')
    w('')
    if d['stored_files_not_written_in_this_run']:
        w('Stored files of the reproducibility package that no step of this run writes (not compared):')
        w('')
        for s in d['stored_files_not_written_in_this_run']:
            w(f'- `{s["file"]}`: {s["note"]}')
        w('')

    extra = [(r, e) for r in d['steps'] for e in r['extra']]
    saved = [(r, e) for r in d['steps'] for e in r['saved']]
    if extra or saved or d['undeclared_files']:
        w('## Files written without a stored reference')
        w('')
        if extra:
            w('Written, no stored reference (the reproducibility package holds no copy to compare with):')
            w('')
            L.extend(_table(['Step', 'File', 'Bytes', 'SHA-256', 'Copy in the report folder'],
                            [[r['id'], e['file'], f'{e["bytes"]:,}', e['sha256'], e.get('saved_as', 'not copied (large)')]
                             for r, e in extra]))
            w('')
        if saved:
            w('Images and logs of the figure scripts, saved for inspection and not compared:')
            w('')
            L.extend(_table(['Step', 'File', 'Bytes', 'SHA-256', 'Copy in the report folder'],
                            [[r['id'], e['file'], f'{e["bytes"]:,}', e['sha256'], e['saved_as']] for r, e in saved]))
            w('')
        if d['undeclared_files']:
            w('Other files found in the scratch copy that the step table does not name:')
            w('')
            for u in d['undeclared_files']:
                w(f'- `{u["file"]}` ({u["bytes"]:,} bytes)')
            w('')
        if d['cluster_store_bytes']:
            w(f'Intermediate files of the clustered-sampling study in `cluster_store/`: {d["cluster_store_bytes"]:,} bytes (not kept).')
            w('')

    w('## Clustered-sampling study (S4 Appendix, S1 Fig)')
    w('')
    by = {r['name']: r for r in d['steps']}
    if d['mode'] == 'standard':
        pre = by.get('cluster_preflight')
        if pre and pre['status'] == 'ok':
            w('This run did the preflight of the study only: the NARMS cluster structure was rebuilt from the data '
              'and compared with the stored one (gate V0), and 20 scenarios were recomputed and compared with the '
              'stored self-test reference at the study\'s tolerance of 1e-10. The exact computation of the study '
              '(about 36 core-hours on the computer used for the paper) was not rerun; it runs with `--mode full-cluster`.')
        elif pre:
            w(f'The preflight of the study was not run: {pre.get("reason")}. The exact computation of the study was '
              'not rerun; it runs with `--mode full-cluster`.')
        gates = by.get('cluster_gates')
        if gates and gates['status'] == 'ok':
            w('')
            w('The checks of the stored outputs (README steps 3 to 6: the stored-threshold check, S1 Fig, gates G1 '
              'to G9 and the report) were run on the eight stored outputs that are not part of the reproducibility package. These are '
              'checks on stored results: the outputs themselves were not recomputed.')
        elif gates:
            w('')
            w(f'README steps 3 to 6 of the study (the stored-threshold check, S1 Fig, gates G1 to G9 and the report) '
              f'were not rerun: {gates.get("reason")}.')
    elif d['mode'] == 'cluster-stored':
        w('This run did README steps 3 to 6 of the study (the stored-threshold check, S1 Fig, gates G1 to G9 and the '
          'report) on the eight stored outputs that are not part of the reproducibility package. These are checks on stored results: '
          'the outputs themselves were not recomputed.')
    else:
        s2w = d.get('s2_wheel') or {}
        if s2w.get('sha256') == compare.STUDY_WHEEL_SHA256:
            w('This run did the whole study from zero (README steps 1 to 6). The stored outputs were computed with the '
              f'wheel of the reproducibility package, Panel-MIC {compare.STUDY_PANEL_MIC_VERSION} (SHA-256 {compare.STUDY_WHEEL_SHA256}), '
              'so of the fields that record the Panel-MIC version, the wheel and the computer only those of the '
              'computer can differ. Exactly these fields were not compared:')
        else:
            w('This run did the whole study from zero (README steps 1 to 6). The stored outputs were computed with an '
              f'earlier build of the Panel-MIC {compare.STUDY_PANEL_MIC_VERSION} wheel (SHA-256 '
              f'{compare.STUDY_WHEEL_SHA256}); the wheel of the reproducibility package is Panel-MIC {s2w.get("panel_mic", env.PANEL_MIC)} '
              f'(SHA-256 {s2w.get("sha256") or "not recorded"}), which gives the same thresholds, so only the fields '
              'that record the Panel-MIC version, the wheel and the computer cannot be equal. Exactly these fields '
              'were not compared:')
        w('')
        for path, mask in compare.CLUSTER_MASKS.items():
            what = ['value at ' + p + (' (the largest relative difference of the self-test depends on the computer '
                                       'and is checked against its tolerance instead)'
                                       if p == compare.SELFTEST_POINTER + '/' + compare.SELFTEST_RESIDUAL else '')
                    for p in mask.get('json', [])] + ['column ' + c for c in mask.get('csv_columns', [])] \
                + ['the provenance line (Panel-MIC version, wheel, package versions, platform)'
                   for _ in mask.get('line_regex', [])]
            w(f'- `{path}`: {"; ".join(what)}')
        w('- the eight outputs that are not part of the reproducibility package: columns ' + ' and '.join(compare.EXCLUDED_MASK_COLUMNS))
        w('- the pixels of the figure files')
        w('')
        w('Everything else in these files was compared, including the other provenance fields (Python and package versions).')
        pins = (d.get('cluster_environment') or {}).get('pins') or d['environment'].get('cluster_pins')
        if pins and (not pins['python_matches'] or pins['packages_other_version']):
            w('')
            w(f'This run used Python {pins["python_found"]}' + (' and ' + ', '.join(pins['packages_other_version'])
                                                              if pins['packages_other_version'] else '')
              + f'; the study used Python {pins["python_pinned"]} and the versions of `{pins["requirements"]}`. '
              'The stored `cluster_checks.json` and `cluster_summary.json` record the versions of the study in '
              '`provenance`, so these fields differ in this run and the two files are reported as differing for '
              'that reason, whatever the computed values.')
    w('')

    w(f'Exit status: {d["exit_status"]} ({exit_text(d)}).')
    return '\n'.join(L) + '\n'
