"""
Tests for src/report_mc_dropout.py on hand-made coverage tables (no torch, no data).
Writes only to a temp dir.
"""
import contextlib
import io
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import pandas as pd

from src import intervals
from src import report_mc_dropout as rep
from src.run_mc_dropout import VARIANTS

print("TEST 1: verdicts, with a gap of exactly 0.05 counted as ok")
assert rep.verdict(0.60) == "overconfident" and rep.verdict(0.99) == "underconfident"
assert rep.verdict(0.85) == rep.verdict(0.95) == rep.verdict(0.90) == "ok"
assert rep.verdict(float("nan")) == "no normal points"
print("  ok")


def table(n_rows, seeds, k90):
    """Coverage rows where label row r covers k90[r] (default 90) of 100 points at 90%."""
    return pd.DataFrame([
        {"seed": s, "chan_id": f"C-{r}", "spacecraft": "SMAP" if r % 2 else "MSL",
         "label_row": r, "sigma": v, "level": lev,
         "k_normal": k90.get(r, 90) if lev == 0.9 else round(100 * lev), "n_normal": 100,
         "k_anom": 5, "n_anom": 10, "width_normal": 1.0, "sigma_noise": 0.1}
        for s in seeds for r in range(n_rows) for v in VARIANTS
        for lev in intervals.CALIBRATION_LEVELS])


print("TEST 2: the worst channel comes first, once per sigma, averaged over seeds")
cov = table(4, (0, 1, 2), {2: 30, 3: 99})
f = rep.channel_failures(cov)
assert len(f) == 4 * len(VARIANTS) and (f["n_seeds"] == 3).all()
mc = f[f["sigma"] == "mc"]
assert list(mc["chan_id"][:2]) == ["C-2", "C-3"]
assert list(mc["verdict"][:2]) == ["overconfident", "underconfident"]
assert mc["coverage_normal_mean"].iloc[0] == 0.3
print("  ok")

print("TEST 3: complete means all 82 label rows on 3 seeds")
assert not rep.is_complete(cov) and not rep.is_complete(table(82, (0, 1), {}))
full = table(82, (0, 1, 2), {})
assert rep.is_complete(full)
assert not rep.is_complete(full[~((full["seed"] == 2) & (full["label_row"] == 81))])
print("  ok")

print("TEST 4: main writes both files, and says PASS, STOP or INCOMPLETE")
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    for data, f1, word in ((full, 0.76, "PASS"), (full, 0.70, "STOP"), (cov, 0.77, "INCOMPLETE")):
        data.to_csv(tmp / "u2_coverage_channels.csv", index=False)
        pd.DataFrame([{"seed": "mean", "spacecraft": "ALL", "event_f1_det": f1}]).to_csv(
            tmp / "u2_calibration_summary.csv", index=False)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rep.main(tmp)
        assert word in buf.getvalue(), word
    assert (tmp / "u2_channel_failures.csv").exists() and (tmp / "u2_calibration.png").exists()
print("  ok")

print("ALL REPORT MC DROPOUT TESTS PASSED")
