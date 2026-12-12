"""Unit tests of the comparison rules and of the expected-outputs manifest. They run no analysis script.

    python3 -m pytest tests -p no:cacheprovider

Author: Maciej Kochanowski. Licence: MIT (see LICENSE).
"""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
