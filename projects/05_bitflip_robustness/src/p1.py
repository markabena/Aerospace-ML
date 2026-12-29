"""
Load modules of P1 (projects/02_telemetry_anomaly), read-only.

P2 must use exactly the detector, threshold and scorer of P1, so it imports
them instead of copying them. Both projects name their package ``src``, so a
plain import would mix the two up. ``load`` swaps P1's package in, imports
what is asked for, and swaps ours back. P1 files are never changed.
"""

import importlib
import sys
from pathlib import Path

P1_ROOT = Path(__file__).resolve().parents[2] / "02_telemetry_anomaly"


def _take_src():
    return {k: sys.modules.pop(k) for k in list(sys.modules)
            if k == "src" or k.startswith("src.")}


def load(*names):
    """{name: module} for P1's ``src.<name>``."""
    ours = _take_src()
    sys.path.insert(0, str(P1_ROOT))
    try:
        return {n: importlib.import_module(f"src.{n}") for n in names}
    finally:
        sys.path.remove(str(P1_ROOT))
        _take_src()
        sys.modules.update(ours)
