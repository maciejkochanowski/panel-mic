"""Panel-MIC: deciding whether MIC90, P95 and P99 lie within the dilution panel."""
import os as _os

# openpyxl reads and writes workbooks with lxml when lxml is installed (as in Anaconda) and with the standard
# library otherwise, and the two differ: lxml refuses a workbook whose XML uses an undeclared namespace prefix,
# which the standard library and the calculator page read. Panel-MIC reads and writes workbooks with the standard
# library, as the page does, unless OPENPYXL_LXML is already set. This takes effect where openpyxl is first
# imported after panel_mic, which the command line always does.
_os.environ.setdefault("OPENPYXL_LXML", "False")

from .errors import ValidationError
from .models import Reference, Interval
from .integrated import certify, n_zero
from . import report  # a module that can be called: report(ref, p, ...) is panel_mic.wording.report
from ._version import __version__

__all__=['Reference','Interval','ValidationError','certify','report','n_zero']
