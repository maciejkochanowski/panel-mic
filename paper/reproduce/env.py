"""The environment of a run: interpreter, C library, processor features, package versions against the pinned
ones, Node.js, pandoc, fonts.

Standard library only (packages of the environment are examined in a child process of its interpreter).
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

# One call of the C library whose last digit differs between the variants the library selects when a program
# starts. It is the call that decides the last digits of one p-value of data/narms_strata_audit.csv; the report
# prints what this computer returns, so a reader can see which of the two measured cases applies.
EXPM1_ARGUMENT = '-0x1.9b1c41faab489p-4'
EXPM1_FMA = '-0x1.8726ff57ab5dfp-4'        # glibc 2.36, 2.39, 2.41 on a processor with FMA and AVX2
EXPM1_GENERIC = '-0x1.8726ff57ab5e0p-4'    # glibc 2.28, 2.34, 2.35, and the newer versions without FMA

# Run by the interpreter of the environment that is described. Prints one JSON object.
PROBE = r'''
import json, platform, sys
import importlib.metadata as md
import importlib.util
out = dict(python=platform.python_version(), implementation=platform.python_implementation(),
           platform=platform.platform(), system=platform.system(), machine=platform.machine())
try:
    out["libc"] = list(platform.libc_ver())
except Exception:
    out["libc"] = ["", ""]
out["compiler"] = platform.python_compiler()
try:
    import math
    out["expm1_check"] = math.expm1(float.fromhex("EXPM1_ARGUMENT")).hex()
except Exception:
    out["expm1_check"] = None
out["packages"] = {d.metadata["Name"].lower().replace("_", "-").replace(".", "-"): d.version
                   for d in md.distributions() if d.metadata["Name"]}
try:
    import numpy
    out["longdouble_mantissa_bits"] = int(numpy.finfo(numpy.longdouble).nmant)
except Exception as err:
    out["longdouble_mantissa_bits"] = None
spec = importlib.util.find_spec("nodejs_wheel")
out["nodejs_wheel"] = list(spec.submodule_search_locations)[0] if spec and spec.submodule_search_locations else None
fonts = {}
if "--fonts" in sys.argv:
    try:
        from matplotlib import font_manager
        import os
        for family in ("Arial", "Liberation Sans"):
            try:
                path = font_manager.findfont(font_manager.FontProperties(family=family), fallback_to_default=False)
                fonts[family] = os.path.basename(path)
            except Exception:
                fonts[family] = None
    except Exception:
        fonts = None
out["fonts"] = fonts
print(json.dumps(out))
'''

PROBE = PROBE.replace('EXPM1_ARGUMENT', EXPM1_ARGUMENT)

IMPORTANT = {'analysis': ['numpy', 'scipy', 'pandas', 'pyarrow', 'statsmodels', 'matplotlib', 'scienceplots',
                          'openpyxl', 'pillow', 'panel-mic'],
             'cluster': ['numpy', 'scipy', 'pandas', 'pyarrow', 'mpmath', 'matplotlib', 'scienceplots', 'pillow',
                         'panel-mic'],
             'page': ['numpy', 'scipy', 'panel-mic']}
PANEL_MIC = '3.1.2'


def _norm(name):
    return name.lower().replace('_', '-').replace('.', '-')


def probe(python, fonts=False, cwd=None):
    """Describe the environment of an interpreter. Returns a dict, or dict(error=...) when it cannot be run."""
    cmd = [str(python), '-c', PROBE] + (['--fonts'] if fonts else [])
    env = dict(os.environ, MPLBACKEND='Agg', PYTHONDONTWRITEBYTECODE='1')
    env.pop('PYTHONPATH', None)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300, env=env, cwd=cwd)
    except (OSError, subprocess.TimeoutExpired) as err:
        return dict(error=str(err))
    if r.returncode != 0:
        return dict(error=(r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip() else 'failed')
    return json.loads(r.stdout.strip().splitlines()[-1])


def c_library(info):
    """(name, version) of the C library the interpreter runs with, as platform.libc_ver() reports it, or
    (None, None) when it gives no answer (Windows, macOS, C libraries other than glibc)."""
    name, version = (list(info.get('libc') or []) + ['', ''])[:2]
    return (name or None), (version or None)


def cpu_flags(cpuinfo_text):
    """The set of processor flags in the text of /proc/cpuinfo (first "flags" line), or None when it has none
    (on ARM the file lists "Features" instead)."""
    for line in cpuinfo_text.splitlines():
        key, _, value = line.partition(':')
        if key.strip() == 'flags':
            return set(value.split())
    return None


def processor_features(cpuinfo='/proc/cpuinfo'):
    """Whether the processor reports FMA and AVX2. On Linux the flags line of /proc/cpuinfo says so; on other
    systems the standard library offers no dependable way, and the answer is None (not determined)."""
    flags = None
    if sys.platform.startswith('linux'):
        try:
            flags = cpu_flags(Path(cpuinfo).read_text(encoding='utf-8', errors='replace'))
        except OSError:
            flags = None
    if flags is None:
        return dict(fma=None, avx2=None, source=None)
    return dict(fma='fma' in flags, avx2='avx2' in flags, source='/proc/cpuinfo')


def pins(requirements):
    """(pinned Python version or None, {package: version}) of a requirements file with exact pins."""
    text = Path(requirements).read_text(encoding='utf-8')
    m = re.search(r'Python (\d+\.\d+\.\d+)', text)
    out = {}
    for line in text.splitlines():
        line = line.split('#')[0].strip()
        if '==' in line:
            name, version = line.split('==', 1)
            out[_norm(name.strip())] = version.strip().split(';')[0].split(' ')[0]
    return (m.group(1) if m else None), out


def against_pins(info, requirements, kind):
    """Compare a probed environment with a requirements file. Returns a dict for the report."""
    py, pinned = pins(requirements)
    pinned = dict(pinned)
    pinned.setdefault('panel-mic', PANEL_MIC)
    have = info.get('packages', {})
    other = sorted(f'{n} {have[n]} (pinned {v})' for n, v in pinned.items() if n in have and have[n] != v)
    missing = sorted(n for n in pinned if n not in have)
    needed = [n for n in IMPORTANT[kind] if n not in have]
    return dict(requirements=Path(requirements).name, python_pinned=py, python_found=info.get('python'),
                python_matches=(py == info.get('python')), packages_pinned=len(pinned),
                packages_at_pinned_version=len(pinned) - len(other) - len(missing), packages_other_version=other,
                packages_missing=missing, needed_missing=needed)


def find_node(info, extra_path=()):
    """Locate Node.js: first the one installed by the pinned nodejs-wheel-binaries of the environment, which puts
    no node command on PATH, then PATH. Returns dict(path, folder, version, source) or None."""
    candidates = []
    base = info.get('nodejs_wheel')
    if base:
        for rel in ('bin/node', 'bin/node.exe', 'node.exe', 'node'):
            p = Path(base) / rel
            if p.is_file():
                candidates.append((p, 'nodejs-wheel-binaries of the environment'))
                break
    path = os.pathsep.join([str(p) for p in extra_path] + [os.environ.get('PATH', '')])
    found = shutil.which('node', path=path)
    if found:
        candidates.append((Path(found), 'PATH (not the pinned package)'))
    for p, source in candidates:
        try:
            r = subprocess.run([str(p), '--version'], capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if r.returncode == 0:
            return dict(path=p, folder=p.parent, version=r.stdout.strip(), source=source)
    return None


def find_pandoc():
    """The pandoc that check_numbers.py will call: the variable PANDOC, else pandoc on PATH."""
    name = os.environ.get('PANDOC', 'pandoc')
    found = shutil.which(name)
    if not found:
        return None
    try:
        r = subprocess.run([found, '--version'], capture_output=True, text=True, timeout=60)
        version = r.stdout.splitlines()[0].strip() if r.returncode == 0 and r.stdout else 'unknown version'
    except (OSError, subprocess.TimeoutExpired):
        return None
    return dict(path=found, version=version)


def child_environment(workdir_tmp, path_first):
    """Environment variables for the steps: non-interactive matplotlib, a fixed hash seed, no bytecode files,
    temporary files inside the scratch folder, and the given folders first on PATH. PYTHONPATH and PYTHONSAFEPATH
    are removed: the scripts import the modules next to them, which PYTHONSAFEPATH keeps off sys.path."""
    env = dict(os.environ)
    env.pop('PYTHONPATH', None)
    env.pop('PYTHONSAFEPATH', None)
    env.update(MPLBACKEND='Agg', PYTHONHASHSEED='0', PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8',
               TMPDIR=str(workdir_tmp), TEMP=str(workdir_tmp), TMP=str(workdir_tmp))
    env['PATH'] = os.pathsep.join([str(p) for p in path_first] + [env.get('PATH', '')])
    return env


def this_python():
    return sys.executable
