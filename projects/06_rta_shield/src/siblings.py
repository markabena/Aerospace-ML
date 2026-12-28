"""
Load modules of P1 and P2 read-only, so P3 uses the same network and the same
bit-flip injector. All projects name their package ``src``; the other package
is swapped in for the import and ours is put back (as in P2's src/p1.py).
"""
import importlib
import sys
from pathlib import Path

PROJECTS = Path(__file__).resolve().parents[2]


def _take_src():
    return {k: sys.modules.pop(k) for k in list(sys.modules) if k == "src" or k.startswith("src.")}


def load(project, *names):
    """{name: module} for ``src.<name>`` of a sibling project folder."""
    ours, root = _take_src(), str(PROJECTS / project)
    sys.path.insert(0, root)
    try:
        return {n: importlib.import_module(f"src.{n}") for n in names}
    finally:
        sys.path.remove(root)
        _take_src()
        sys.modules.update(ours)
