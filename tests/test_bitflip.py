"""Runs the bit-flip robustness project's own test scripts (ladder P2).

Same pattern as tests/test_telemetry.py: each script in the project's tests/
folder runs by subprocess from the project folder and must print PASSED.
Skipped cleanly while the project has no tests yet.
"""
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1] / "projects" / "05_bitflip_robustness"
SCRIPTS = sorted(p.name for p in (PROJECT / "tests").glob("test_*.py"))


@pytest.mark.skipif(not SCRIPTS, reason="05_bitflip_robustness has no tests yet")
@pytest.mark.parametrize("script", SCRIPTS or ["none"])
def test_bitflip_suite(script):
    if "import torch" in (PROJECT / "tests" / script).read_text(encoding="utf-8"):
        pytest.importorskip("torch")   # not in the root requirements, as for P1
    mock = PROJECT / "tests" / "make_mock_data.py"
    if mock.is_file():
        subprocess.run([sys.executable, "tests/make_mock_data.py"], cwd=PROJECT,
                       check=True, capture_output=True)
    result = subprocess.run([sys.executable, f"tests/{script}"], cwd=PROJECT,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    assert "PASSED" in result.stdout
