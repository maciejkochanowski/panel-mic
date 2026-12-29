"""The ordered step table of the rerun.

Each step is one script of the reproducibility package, run from the folder paper/ exactly as the README writes it. The table records
what the script reads and writes (taken from the scripts themselves), which of its outputs have a stored
reference, and what the step needs beyond the files of the reproducibility package. The order follows the dependencies between the
scripts, which is the order of the README with prelim.py placed after extensions_pool.py.

Standard library only.
"""

OUT = 'work/hp/out/'
FIG = 'work/hp/fig/'
SUPP = 'work/hp/supp/'

PARQUET = 'data/narms_clean.parquet'
NARMS_RAW = 'data/narms_fda_long.csv.gz'
REGISTRY = 'data/narms_plate_registry.csv'
SPAIN = 'data/spain_histograms.csv'
AUDIT = 'data/narms_strata_audit.csv'
EXT_STRATA = 'data/narms_extension_strata.csv'
EXT_STRATA_PRE = 'data/narms_extension_strata_pre.csv'
BENCH = 'data/benchmark_by_n.csv'
EFSA = 'data/efsa_2018_occres_clean.csv'
EFSA_XLSX = ['data/efsa_2018/%s_2018.xlsx' % n for n in ('Salmonella', 'E.coli', 'Campylobacter')]
CRYPTIC_TABLE = 'data/cryptic/CRyPTIC_reuse_table_20240917.csv'
CRYPTIC_INDEX = 'data/cryptic/cryptic-index_20231027.json'
RAW_CRYPTIC = [CRYPTIC_TABLE, CRYPTIC_INDEX]
CRYPTIC_METHODS = 'data/cryptic/UKMYC_PHENOTYPES.csv.gz'     # third raw file: the reads of each reading method
WHEEL = 'panel_mic-3.1.3-py3-none-any.whl'
SDIST = 'panel_mic-3.1.3.tar.gz'
S1_FILE = SUPP + 'S1_File.html'
SPAIN_TEXTS = ['data/spain_pdf/efsa_es2016.txt', 'data/spain_pdf/efsa_es2018.txt', 'data/spain_pdf/efsa_es2020.txt',
               'data/spain_pdf/es2022.txt', 'data/spain_pdf/es2024.txt']

# The eight outputs of the clustered-sampling study that are not part of the reproducibility package (each larger than 1 MB).
EXCLUDED_CLUSTER = ['cluster_equal.csv', 'cluster_narms.csv.gz', 'cluster_pmfchecks.csv.gz',
                    'cluster_monotonicity.csv', 'cluster_remedy.csv.gz', 'cluster_offgrid.csv.gz',
                    'cluster_thresholds.csv.gz', 'cluster_remedy2.csv.gz']
EXCLUDED_PATHS = [OUT + n for n in EXCLUDED_CLUSTER]

# Evidence levels
FROM_RAW = 'recomputed from raw'
FROM_STORED = 'recomputed from stored upstream'
ON_STORED = 'checked on stored results'
NOT_RERUN = 'not rerun'

# Sources (rows of the per-source table of the report)
S_RESULTS = 'Numbers of the manuscript (results.json)'
S_CHECKS = 'Independent checks (README step 5)'
S_CLUSTER = 'Clustered-sampling study (docs/clustered_sampling_study.md)'
S_S5 = 'Fixed concentrations (docs/fixed_concentration.md)'


def _kind(path):
    for ext, kind in (('.csv.gz', 'csv.gz'), ('.csv', 'csv'), ('.json', 'json'), ('.md', 'md'), ('.html', 'html'),
                      ('.xlsx', 'xlsx'), ('.png', 'png'), ('.tif', 'tif'), ('.log', 'log'), ('.parquet', 'parquet')):
        if path.endswith(ext):
            return kind
    return 'text'


class Output:
    """A file a step writes that is compared with a stored reference."""

    def __init__(self, path, sources, pointers=None):
        self.path = path
        self.kind = _kind(path)
        self.sources = list(sources)
        self.pointers = pointers or {}       # source name -> JSON pointer, when a source is one part of the file


class Expect:
    """A printed line of a step that only prints: regular expression with groups, and the expected groups."""

    def __init__(self, label, regex, expected):
        self.label = label
        self.regex = regex
        self.expected = tuple(expected)


class Step:
    def __init__(self, sid, name, script, args=(), reads=(), refs=(), writes=(), extra=(), saved=(), needs=(),
                 seconds=None, readme='', env='analysis', keep_outputs=False, expects=(), embedded=(),
                 evidence=None, note='', modes=('standard',)):
        self.id = sid
        self.name = name
        self.script = script
        self.args = list(args)
        self.reads = list(reads)             # input files (raw inputs and outputs of earlier steps)
        self.refs = list(refs)               # stored files the step checks its own result against
        self.writes = list(writes)           # Output objects: compared with a stored reference
        self.extra = list(extra)             # files written that have no stored reference
        self.saved = list(saved)             # images and logs saved in the report folder, not compared
        self.needs = list(needs)             # 'raw', 'methods', 'node', 'font', 'manuscript', 'spain', 'cluster_env', 'page_env', 'assets'
        self.seconds = seconds               # measured on a Linux computer with 20 logical CPUs (information only)
        self.readme = readme                 # where the README names the step
        self.env = env                       # 'analysis', 'cluster' (requirements_cluster.txt) or 'page' (requirements_page.txt)
        self.keep_outputs = keep_outputs     # the stored output stays in place while the step runs
        self.expects = list(expects)
        self.embedded = list(embedded)       # (file written, stored JSON file, pointer into it, pointer of a measured difference)
        self.evidence = evidence             # fixed evidence level, when it does not follow from the inputs
        self.note = note
        self.modes = tuple(modes)

    @property
    def label(self):
        return f'{self.id} {self.name}'

    def command(self):
        return ' '.join(['python3', self.script] + self.args)

    def outputs(self):
        return [o.path for o in self.writes]


def _o(name, sources, pointers=None):
    return Output(OUT + name, sources, pointers)


def _figure(stem, preview=True):
    return [FIG + stem + ext for ext in (('.png', '.tif', '_preview.png') if preview else ('.png', '.tif'))]


R1, R2, R3, R4, R5, R6 = ('README step %d' % i for i in range(1, 7))
RC = 'README, clustered-sampling study'

S5_APPLICATIONS = ['s5_results.json', 's5_narms_timeline.csv', 's5_narms_changes.csv', 's5_ecoff_groups.csv',
                   's5_efsa_groups.csv', 's5_planning.csv']
S5_BIOLOGY = ['s5_bio_results.json', 's5_bio_a_infantis.csv', 's5_bio_b_serovars.csv', 's5_bio_c_hosts.csv',
              's5_bio_d_species.csv', 's5_bio_scan_sources.csv']

MAIN = [
    Step('01', 'narms_prep', 'work/narms_prep.py', reads=[NARMS_RAW, REGISTRY], extra=[PARQUET],
         seconds=6, readme=R1,
         note='Builds data/narms_clean.parquet, which has no stored copy; it is checked through every later NARMS output.'),
    Step('02', 'narms_audit', 'work/narms_audit.py', reads=[PARQUET],
         writes=[Output(AUDIT, [R1])], extra=['data/narms_combo_audit.csv', 'data/narms_benchmark.csv'],
         seconds=59, readme=R1),
    Step('03', 'narms_transitions', 'work/narms_transitions.py', reads=[PARQUET, REGISTRY],
         writes=[Output(EXT_STRATA, [R1])], seconds=2, readme=R1),
    Step('03a', 'narms_extension_pre', 'work/narms_extension_pre.py', reads=[EXT_STRATA, PARQUET],
         writes=[Output(EXT_STRATA_PRE, [R1])], seconds=2, readme=R1),
    Step('04', 'bench_n', 'work/bench_n.py', reads=[PARQUET], writes=[Output(BENCH, [R1])], seconds=9, readme=R1),
    Step('05', 'cryptic_load', 'work/hp/cryptic_load.py', reads=RAW_CRYPTIC, needs=['raw'], seconds=1, readme=R2,
         note='Prints the structure of the CRyPTIC files; writes no file.'),
    Step('06', 'cryptic_gate', 'work/hp/cryptic_gate.py', reads=RAW_CRYPTIC, needs=['raw'], seconds=1, readme=R2,
         note='Prints the gate table; its numbers enter cryptic_results.json (step 09).'),
    Step('07', 'cryptic_analysis', 'work/hp/cryptic_analysis.py', reads=RAW_CRYPTIC,
         writes=[_o('cryptic_audit.csv', [R2]), _o('cryptic_info.csv', [R2]), _o('cryptic_prior.csv', [R2])],
         needs=['raw'], seconds=5, readme=R2),
    Step('08', 'cryptic_recount', 'work/hp/cryptic_recount.py', args=[OUT + 'recount.json'], reads=RAW_CRYPTIC,
         writes=[_o('recount.json', [R2, S_CHECKS])], needs=['raw'], seconds=1, readme=R2 + ' and 5',
         note='The README names this command in step 2 and again in step 5; it is run once.'),
    Step('09', 'cryptic_summary', 'work/hp/cryptic_summary.py',
         reads=RAW_CRYPTIC + [OUT + 'cryptic_audit.csv', OUT + 'cryptic_info.csv', OUT + 'cryptic_prior.csv',
                              OUT + 'recount.json'],
         writes=[_o('cryptic_results.json', [R2])], needs=['raw'], seconds=2, readme=R2, keep_outputs=True,
         note='The script stops unless its result equals an existing cryptic_results.json, so the stored file is '
              'left in place while it runs; the file it writes is then compared like any other.'),
    Step('10', 'virtual_extensions', 'work/hp/virtual_extensions.py', reads=[PARQUET, SPAIN] + RAW_CRYPTIC,
         writes=[_o('virtual_extensions.csv', [R2])], needs=['raw'], seconds=24, readme=R2),
    Step('11', 'design_effect', 'work/hp/design_effect.py', reads=[PARQUET, AUDIT],
         writes=[_o('design_effect_groups.csv', [R3]), _o('design_effect.json', [R3])], seconds=5, readme=R3),
    Step('12', 'extensions_pool', 'work/hp/extensions_pool.py', reads=[EXT_STRATA, SPAIN, OUT + 'cryptic_info.csv'],
         writes=[_o('extensions_pooled_mic90.csv', [R3])], seconds=1, readme=R3),
    Step('13', 'prelim', 'work/hp/prelim.py',
         reads=[AUDIT, SPAIN, OUT + 'cryptic_audit.csv', BENCH, OUT + 'extensions_pooled_mic90.csv'] + RAW_CRYPTIC,
         writes=[_o('prelim.json', [R2])], needs=['raw'], seconds=5, readme=R2,
         note='Listed in README step 2; it reads the output of extensions_pool.py (step 3), so it runs after it.'),
    Step('14', 'narms_contractions', 'work/hp/narms_contractions.py', reads=[PARQUET, REGISTRY],
         writes=[_o('narms_contractions.csv', [R3])], seconds=2, readme=R3),
    Step('15', 'worked_examples', 'work/hp/worked_examples.py', reads=[SPAIN, AUDIT, PARQUET, OUT + 'cryptic_audit.csv'],
         writes=[_o('worked_examples.json', [R3])], seconds=1, readme=R3),
    Step('16', 'robustness_bounds', 'work/hp/robustness_bounds.py',
         reads=[AUDIT, SPAIN, OUT + 'cryptic_audit.csv', OUT + 'design_effect.json'],
         writes=[_o('critical_deff_groups.csv', [R3]), _o('robustness_bounds.json', [R3])], seconds=24, readme=R3),
    Step('17', 'ceiling_check', 'work/hp/ceiling_check.py',
         reads=[OUT + 'cryptic_audit.csv', OUT + 'cryptic_info.csv', EXT_STRATA_PRE, PARQUET],
         writes=[_o('ceiling_check.json', [R3]), _o('ceiling_check_strata.csv', [R3])], seconds=1, readme=R3),
    Step('18', 'panel_mic_check', 'work/hp/panel_mic_check.py',
         reads=[AUDIT, SPAIN, OUT + 'cryptic_audit.csv', OUT + 'cryptic_info.csv', OUT + 'cryptic_prior.csv',
                OUT + 'virtual_extensions.csv'],
         writes=[_o('panel_mic_check.json', [R3])], seconds=1794, readme=R3,
         note='The longest step (about 30 minutes, one process).'),
    Step('19', 'build_page', 'work/hp/build_page.py', args=[S1_FILE], reads=[],
         writes=[Output(S1_FILE, ['S1 File'])], needs=['page_env'], seconds=65, readme=R3, env='page',
         note='S1 File is not stored in the reproducibility package; the page is compared with the SHA-256 of the submitted S1 File. '
              'It is built with Python 3.13.18 (requirements_page.txt, --page-python), as the page of the '
              'Panel-MIC 3.1.3 release was: the page holds the error messages of the json module of the Python '
              'that builds it, and those of Python 3.12 differ.'),
    Step('19a', 'planning', 'work/hp/planning.py', reads=[AUDIT, OUT + 'cryptic_audit.csv'],
         writes=[_o('planning_isolates.csv', [R3]), _o('planning_more_isolates.csv', [R3]), _o('planning.json', [R3])],
         seconds=30, readme=R3),
    Step('20', 'page_check', 'work/hp/page_check.py', reads=[AUDIT, SPAIN, OUT + 'cryptic_audit.csv', S1_FILE, OUT + 'planning_isolates.csv'],
         writes=[_o('page_check.json', [R3])], needs=['node'], seconds=66, readme=R3),
    Step('21', 'analyse_check', 'work/hp/analyse_check.py',
         reads=[PARQUET, REGISTRY, AUDIT, SPAIN, OUT + 'worked_examples.json', SDIST, OUT + 'cryptic_audit.csv',
                S1_FILE, OUT + 'design_effect_groups.csv'],
         writes=[_o('analyse_check.json', [R3])], needs=['node'], seconds=118, readme=R3),
    Step('21a', 'cryptic_sensitivity', 'work/hp/cryptic_sensitivity.py',
         reads=RAW_CRYPTIC + [CRYPTIC_METHODS, OUT + 'cryptic_audit.csv'],
         writes=[_o('cryptic_sensitivity.csv', [R3]), _o('cryptic_sensitivity.json', [R3])],
         needs=['raw', 'methods'], seconds=6, readme=R3,
         note='The 1,221 CRyPTIC isolates without a plate image and the effect of missing readings; needs the third '
              'raw CRyPTIC file, UKMYC_PHENOTYPES.csv.gz.'),
    Step('21b', 'second_reading', 'work/hp/second_reading.py',
         reads=RAW_CRYPTIC + [CRYPTIC_METHODS, OUT + 'cryptic_audit.csv'],
         writes=[_o('second_reading.csv', [R3]), _o('second_reading.json', [R3])],
         needs=['raw', 'methods'], seconds=3, readme=R3,
         note='Worker against software reading of the top wells of the CRyPTIC plates; needs the third raw CRyPTIC '
              'file, UKMYC_PHENOTYPES.csv.gz.'),
    Step('21c', 'side_of_u', 'work/hp/side_of_u.py', reads=[AUDIT, SPAIN, OUT + 'cryptic_audit.csv'],
         writes=[_o('side_of_u.csv', [R3]), _o('side_of_u.json', [R3])], seconds=9, readme=R3),
    Step('21d', 'decision_probabilities', 'work/hp/decision_probabilities.py', reads=[],
         writes=[_o('decision_probabilities.csv', [R3])], seconds=1, readme=R3),
    Step('21e', 'two_sd_rule', 'work/hp/two_sd_rule.py', reads=[AUDIT, SPAIN, OUT + 'cryptic_audit.csv'],
         writes=[_o('two_sd_rule.csv', [R3]), _o('two_sd_rule.json', [R3])], seconds=36, readme=R3),
    Step('21f', 'sample_mic90', 'work/hp/sample_mic90.py', reads=[PARQUET, BENCH, OUT + 'prelim.json'] + RAW_CRYPTIC,
         writes=[_o('sample_mic90.csv', [R3]), _o('sample_mic90.json', [R3])], needs=['raw'], seconds=22, readme=R3,
         note='Stops unless its rows for all populations equal benchmark_by_n.csv and the CRyPTIC benchmark of prelim.json.'),
    Step('21g', 'rule_checks', 'work/hp/rule_checks.py', reads=[],
         writes=[_o('rule_checks.json', [R3])], seconds=16, readme=R3),
    Step('22', 'results', 'work/hp/results.py',
         reads=[OUT + n for n in ('prelim.json', 'cryptic_results.json', 'extensions_pooled_mic90.csv',
                                  'narms_contractions.csv', 'cryptic_info.csv', 'cryptic_audit.csv',
                                  'design_effect.json', 'cryptic_prior.csv', 'worked_examples.json',
                                  'virtual_extensions.csv', 'robustness_bounds.json', 'ceiling_check.json',
                                  'panel_mic_check.json', 'page_check.json', 'cryptic_sensitivity.json',
                                  'second_reading.json', 'side_of_u.json', 'decision_probabilities.csv', 'sample_mic90.json',
                                  'two_sd_rule.json', 'planning.json')] + [AUDIT, SPAIN, EXT_STRATA, PARQUET],
         writes=[_o('results.json', [S_RESULTS, R3])], seconds=6, readme='README, Results file, and step 3'),
    Step('23', 'fig_design_groups', 'work/hp/fig_design_groups.py', reads=[SPAIN, NARMS_RAW, OUT + 'virtual_extensions.csv'],
         writes=[_o('fig_design_groups_facts.json', ['Fig 1', 'Fig 2'], pointers={'Fig 1': '/texts/Fig1', 'Fig 2': '/groups'})],
         saved=_figure('Fig1', preview=False) + _figure('Fig2', preview=False), needs=['font'], seconds=12, readme=R4),
    Step('24', 'figures_plos', 'work/hp/figures_plos.py',
         reads=[OUT + 'results.json', AUDIT, SPAIN, OUT + 'cryptic_audit.csv', OUT + 'virtual_extensions.csv'],
         writes=[_o('figures_plos_facts.json', ['Fig 3', 'Fig 4', 'Fig 5', 'Fig 6'],
                    pointers={'Fig 3': '/Fig3', 'Fig 4': '/Fig4', 'Fig 5': '/Fig5', 'Fig 6': '/Fig6'})],
         saved=_figure('Fig3') + _figure('Fig4') + _figure('Fig5') + _figure('Fig6'), seconds=38, readme=R4),
    Step('25', 'make_supp', 'work/hp/make_supp.py',
         reads=[OUT + n for n in ('results.json', 'cryptic_audit.csv', 'extensions_pooled_mic90.csv',
                                  'narms_contractions.csv', 'cryptic_info.csv', 'ceiling_check.json',
                                  'virtual_extensions.csv', 'ceiling_check_strata.csv', 'design_effect.json',
                                  'design_effect_groups.csv', 'robustness_bounds.json', 'critical_deff_groups.csv',
                                  'second_reading.csv')]
         + [AUDIT, SPAIN, EXT_STRATA],
         writes=[Output(SUPP + 'S1_Table.xlsx', ['Table S1']), Output(SUPP + 'S2_Table.xlsx', ['Table S2']),
                 Output(SUPP + 'S3_Table.xlsx', ['Table S3'])],
         seconds=8, readme=R4,
         note='The workbooks store the time of writing, so their bytes change with every run; their content is '
              'compared with the content of the submitted S1 to S3 Table.'),
    Step('25a', 's5_applications', 'work/hp/s5_applications.py', reads=[NARMS_RAW, REGISTRY, SPAIN, EFSA],
         writes=[_o(n, [S_S5, R4]) for n in S5_APPLICATIONS], readme=R4),
    Step('25b', 's5_biology', 'work/hp/s5_biology.py', reads=[NARMS_RAW, REGISTRY, SPAIN],
         writes=[_o(n, [S_S5, R4]) for n in S5_BIOLOGY], readme=R4),
    Step('25c', 's5_figures', 'work/hp/s5_figures.py',
         reads=[OUT + n for n in S5_APPLICATIONS[1:] + S5_BIOLOGY[1:5]],
         saved=[FIG + n + '.png' for n in ('S5_FigA_biology', 'S5_FigB_timelines', 'S5_FigC_practice')], readme=R4,
         note='Figures A to C of docs/fixed_concentration.md; the values they draw are the compared tables of steps 25a and 25b.'),
    Step('25d', 'fig_ecoff', 'work/hp/fig_ecoff.py', reads=[OUT + n for n in S5_BIOLOGY[1:5]],
         writes=[_o('fig_ecoff_facts.json', ['Fig 7'], pointers={'Fig 7': '/Fig7'})], saved=_figure('Fig7'), readme=R4),
    Step('26', 'narms_recount', 'work/hp/narms_recount.py', reads=[NARMS_RAW, REGISTRY, AUDIT], seconds=4, readme=R5,
         expects=[Expect('strata only in one of the two counts, strata with different n, A or M',
                         r'^strata only in one of the two: (\d+) \| strata with different n/A/M: (\d+)\s*$', ('0', '0'))]),
    Step('27', 'guarantees', 'work/hp/guarantees.py', reads=[], seconds=1, readme=R5,
         expects=[Expect('violations of the arithmetic guarantees', r'^violations (\d+)\s*$', ('0',))]),
    Step('28', 'equivalence', 'work/hp/equivalence.py', reads=[], seconds=86, readme=R5,
         expects=[Expect('mismatches with the order-statistic interval', r'^mismatches (\d+)\s*$', ('0',))]),
    Step('29', 'spain_check', 'work/hp/spain_check.py', reads=[SPAIN] + SPAIN_TEXTS, needs=['spain'], readme=R5,
         expects=[Expect('mismatches with the Spanish reports', r'^mismatches: (\d+)\s*$', ('0',))],
         note='Needs the text of the five Spanish reports in data/spain_pdf/, which is not part of the reproducibility package.'),
    Step('29a', 's5_check', 'work/hp/s5_check.py',
         reads=[OUT + n for n in S5_APPLICATIONS + S5_BIOLOGY[1:5]] + [EFSA, SPAIN, NARMS_RAW, REGISTRY], readme=R5,
         expects=[Expect('failed checks of the fixed-concentration analyses', r'^failed checks: (\d+)\s*$', ('0',))],
         note='Recomputes every decision and count of the fixed-concentration analyses with the separate implementation work/micstats.py.'),
    Step('29b', 'efsa_check', 'work/hp/efsa_check.py', reads=EFSA_XLSX + [EFSA], readme=R5,
         expects=[Expect('rows of the EFSA table that differ from the workbooks',
                         r'^rows that differ from the workbooks: (\d+)\s*$', ('0',))],
         note='Rebuilds data/efsa_2018_occres_clean.csv from the three EFSA and ECDC workbooks in data/efsa_2018/.'),
    Step('31', 'cryptic_analysis3', 'work/hp/cryptic_analysis3.py',
         reads=RAW_CRYPTIC + [OUT + 'cryptic_prior.csv', OUT + 'recount.json', OUT + 'results.json',
                              'work/hp/ANALYSIS_PLAN_CRyPTIC.md'],
         writes=[_o('cryptic_analysis3.csv', [R6]), _o('cryptic_analysis3.json', [R6])], needs=['raw'], seconds=3,
         readme=R6),
    Step('31a', 'cryptic_unclear_definitions', 'work/hp/cryptic_unclear_definitions.py',
         reads=RAW_CRYPTIC + [CRYPTIC_METHODS, OUT + 'cryptic_audit.csv'],
         writes=[_o('cryptic_unclear_definitions.json', [R6]),
                 _o('cryptic_unclear_definitions.csv', [R6])],
         needs=['raw', 'methods'], seconds=5, readme=R6,
         note='Definitions of unclear readings compared for S2 Appendix; needs the third raw CRyPTIC file, '
              'UKMYC_PHENOTYPES.csv.gz.'),
    Step('31b', 'cryptic_one_per_patient', 'work/hp/cryptic_one_per_patient.py',
         reads=RAW_CRYPTIC + [OUT + 'cryptic_audit.csv'],
         writes=[_o('cryptic_one_per_patient.json', [R6]), _o('cryptic_one_per_patient.csv', [R6])],
         needs=['raw'], seconds=4, readme=R6,
         note='One isolate per patient in every CRyPTIC group, and whether the choice of the isolate can change a '
              'decision (S2 Appendix).'),
]

# check_numbers reads outputs of steps 31a and 31b, so it runs after them
CHECK_NUMBERS = Step('36a', 'check_numbers', 'work/hp/check_numbers.py',
         reads=[OUT + 'results.json', OUT + 'cryptic_unclear_definitions.json', OUT + 'cryptic_one_per_patient.json',
                OUT + 'cryptic_audit.csv', OUT + 'critical_deff_groups.csv', 'data/narms_strata_audit.csv'], needs=['manuscript'],
         seconds=1, readme=R5,
         expects=[Expect('numbers of the manuscript without a source', r'^numbers checked: \d+; not traced: (\d+)\s*$', ('0',))],
         note='Run only when the manuscript is given with --manuscript (needs pandoc).')

PREFLIGHT = Step(
    '32', 'cluster_preflight', 'work/hp/cluster_exact.py', args=['--stages', 'preflight', '--wheel', './' + WHEEL],
    reads=[PARQUET, OUT + 'design_effect_groups.csv', WHEEL], refs=[OUT + 'cluster_selftest_ref.csv'],
    writes=[_o('cluster_narms_structure.csv', [S_CLUSTER])],
    extra=['cluster_store/provenance.json', 'cluster_store/stages_done.txt'],
    embedded=[('cluster_store/check_V0.json', OUT + 'cluster_checks.json', '/V0', None),
              # max_rel_diff is the largest relative difference between the values recomputed on this computer and
              # cluster_selftest_ref.csv. It depends on the computer, like the platform string, so it is not
              # compared with the value stored for the original computer: an item whose only difference is this
              # field is identical. It is judged against its tolerance instead (compare.judge_selftest_residual:
              # the tolerance of this driver, which is stricter than the 1e-10 of the script), and a value above it
              # fails the run. passed, rows, thresholds_identical and tolerance are compared exactly.
              ('cluster_store/check_selftest.json', OUT + 'cluster_checks.json', '/selftest', '/max_rel_diff')],
    needs=['cluster_env'], env='cluster', seconds=20, readme=RC + ', step 2 (stage preflight only)',
    note='Preflight of the clustered-sampling study: the NARMS cluster structure is rebuilt and compared with '
         'design_effect_groups.csv (gate V0), and 20 scenarios are recomputed and compared with '
         'cluster_selftest_ref.csv at a tolerance of 1e-10. No other stage of the study runs here.')

_CLUSTER_STORED_READS = EXCLUDED_PATHS + [OUT + n for n in ('cluster_mc.csv', 'cluster_checks.json')]


def stored_steps(first_id=33, fresh=False):
    """Steps 3 to 6 of the clustered-sampling study (README): they read the eight outputs that are not part of
    the reproducibility package. fresh=False: on the stored files (checks on stored results). fresh=True: after a full rerun."""
    ids = [f'{first_id + i:02d}' for i in range(4)]
    ev_check = None if fresh else ON_STORED
    ev_made = None if fresh else FROM_STORED
    return [
        Step(ids[0], 'cluster_stored_check', 'work/hp/cluster_verify.py',
             args=['--stored-only', OUT + 'cluster_check_r4b.json'],
             reads=[OUT + 'cluster_thresholds.csv.gz', OUT + 'cluster_remedy2.csv.gz'],
             writes=[_o('cluster_check_r4b.json', [S_CLUSTER])], needs=['cluster_env', 'assets'], env='cluster',
             readme=RC + ', step 3', evidence=ev_check, modes=('cluster',)),
        Step(ids[1], 'cluster_figure', 'work/hp/cluster_figure.py',
             reads=[OUT + 'cluster_equal.csv', OUT + 'cluster_narms.csv.gz', OUT + 'cluster_remedy2.csv.gz'],
             writes=[_o('cluster_figure_facts.json', [S_CLUSTER])], saved=_figure('ClusterError'),
             needs=['cluster_env', 'assets'], env='cluster', readme=RC + ', step 4', evidence=ev_made,
             modes=('cluster',)),
        Step(ids[2], 'cluster_gates', 'work/hp/cluster_gates.py', args=['--workers', '8'],
             reads=_CLUSTER_STORED_READS, writes=[_o('cluster_gates.json', [S_CLUSTER])],
             needs=['cluster_env', 'assets'], env='cluster', readme=RC + ', step 5', evidence=ev_check,
             modes=('cluster',)),
        Step(ids[3], 'cluster_report', 'work/hp/cluster_report.py', args=['--compute', '{compute}'],
             reads=[OUT + n for n in ('cluster_checks.json', 'cluster_summary.json', 'cluster_remedy.json',
                                      'cluster_equal.csv', 'cluster_mc.csv', 'cluster_narms.csv.gz',
                                      'cluster_check_r4b.json', 'cluster_gates.json', 'cluster_remedy2.json')],
             writes=[_o('cluster_report.md', [S_CLUSTER])], needs=['cluster_env', 'assets'], env='cluster',
             readme=RC + ', step 6', evidence=ev_made, modes=('cluster',),
             note='The text given to --compute (computer, elapsed times and core-hours of the original run of the '
                  'study) is copied from the stored cluster_report.md; it describes the original run, not this run.'),
    ]


FULL_PREP = Step('40', 'narms_prep', 'work/narms_prep.py', reads=[NARMS_RAW, REGISTRY], extra=[PARQUET],
                 env='cluster', needs=['cluster_env'], seconds=6, readme=RC + ', step 1', modes=('full-cluster',))

_FULL_INCLUDED = ['cluster_narms_structure.csv', 'cluster_mc.csv', 'cluster_mc_scenarios.csv', 'cluster_remedy.json',
                  'cluster_summary.csv', 'cluster_boundary.csv', 'cluster_checks.json', 'cluster_summary.json',
                  'cluster_remedy2.json']

FULL_EXACT = Step(
    '41', 'cluster_exact', 'work/hp/cluster_exact.py',
    args=['--scale', '{scale}', '--workers', '{workers}', '--stages', '{stages}', '--wheel', './' + WHEEL],
    reads=[PARQUET, OUT + 'design_effect_groups.csv', OUT + 'design_effect.json', OUT + 'critical_deff_groups.csv', WHEEL],
    refs=[OUT + 'cluster_selftest_ref.csv'],
    writes=[_o(n, [S_CLUSTER]) for n in _FULL_INCLUDED] + [_o(n, [S_CLUSTER]) for n in EXCLUDED_CLUSTER],
    needs=['cluster_env'], env='cluster', readme=RC + ', step 2', modes=('full-cluster',),
    note='The whole study from zero: stages preflight, equal, narms, verify, mc, remedy, offgrid, summary and '
         'remedy2. About 29 core-hours on the computer used for the paper. It reads design_effect_groups.csv, '
         'design_effect.json and critical_deff_groups.csv as stored in the reproducibility package.')

CLUSTER_STAGES = ['preflight', 'equal', 'narms', 'verify', 'mc', 'remedy', 'offgrid', 'summary', 'remedy2']


# Shown in standard mode so that the report names every stored output of the study: the study itself is not
# rerun there, and its stored outputs are not compared.
STUDY_NOT_RERUN = Step(
    '37', 'cluster_study', 'work/hp/cluster_exact.py', args=['--scale', 'full', '--wheel', './' + WHEEL],
    reads=[PARQUET, OUT + 'design_effect_groups.csv', OUT + 'design_effect.json', OUT + 'critical_deff_groups.csv', WHEEL],
    writes=[_o(n, [S_CLUSTER]) for n in _FULL_INCLUDED if n != 'cluster_narms_structure.csv'],
    needs=['full'], env='cluster', readme=RC + ', step 2',
    note='The study itself (all stages). It is rerun only with --mode full-cluster.')


def table(mode):
    """Steps of a mode, in order."""
    if mode == 'standard':
        return MAIN + [PREFLIGHT] + stored_steps(33) + [CHECK_NUMBERS, STUDY_NOT_RERUN]
    if mode == 'cluster-stored':
        return stored_steps(33)
    if mode == 'full-cluster':
        return [FULL_PREP, FULL_EXACT] + stored_steps(42, fresh=True)
    raise ValueError(mode)


def all_steps():
    """Every step of every mode (used for the manifest and for --list-steps)."""
    return MAIN + [PREFLIGHT] + stored_steps(33) + [CHECK_NUMBERS, STUDY_NOT_RERUN, FULL_PREP, FULL_EXACT] + stored_steps(42, fresh=True)


def producers(steps):
    """Map from a file to the step of this list that writes it."""
    out = {}
    for s in steps:
        for path in s.outputs() + s.extra:
            out[path] = s
    return out
