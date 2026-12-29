"""Runs the runtime assurance shield project's own test scripts (ladder P3, Python 3.10).

Same pattern as tests/test_telemetry.py: each script in the project's tests/
folder runs by subprocess from the project folder and must print PASSED.
Skipped cleanly while the project has no tests yet, and outside Python 3.10:
the repo's 3.11 job does not install this project's requirements, and the
separate 3.10 job runs every one of these scripts.
"""
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[1] / "projects" / "06_rta_shield"
SCRIPTS = sorted(p.name for p in (PROJECT / "tests").glob("test_*.py"))


@pytest.mark.skipif(not SCRIPTS, reason="06_rta_shield has no tests yet")
@pytest.mark.skipif(sys.version_info[:2] != (3, 10), reason="P3 runs on Python 3.10, in its own CI job")
@pytest.mark.parametrize("script", SCRIPTS or ["none"])
def test_rta_suite(script):
    mock = PROJECT / "tests" / "make_mock_data.py"
    if mock.is_file():
        subprocess.run([sys.executable, "tests/make_mock_data.py"], cwd=PROJECT,
                       check=True, capture_output=True)
    result = subprocess.run([sys.executable, f"tests/{script}"], cwd=PROJECT,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    assert "PASSED" in result.stdout
