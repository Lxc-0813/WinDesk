"""Shared repository path constants for tests."""
from pathlib import Path
import sys

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
BACKEND = ROOT / "backend"
SCRIPTS = ROOT / "scripts"
MACOS = ROOT / "macos"
DOCS = ROOT / "docs"
ASSETS = ROOT / "assets"

for _p in (BACKEND, SCRIPTS):
    _s = str(_p)
    if _s not in sys.path:
        sys.path.insert(0, _s)
