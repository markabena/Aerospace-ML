"""Checks for src/run_esa_fit.py on a made-up mission folder. No network; the timing
test needs torch and is skipped without it (the rest runs in CI)."""
import http.server
import importlib.util
import json
import sys
import tempfile
import threading
import zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from src import download_esa_adb as dl
from src import run_esa_fit as fit

calls = []


def fake_fetch(mission, raw_dir):
    """A tiny mission straddling the test start, in the real folder layout."""
    calls.append(mission)
    d = raw_dir / f"ESA-Mission{mission}"
    (d / "channels").mkdir(parents=True)
    cut = pd.Timestamp({1: "2007-01-01", 2: "2001-10-01"}[mission])
    idx = pd.date_range(cut - pd.Timedelta(hours=6), cut + pd.Timedelta(hours=6), freq="45s")
    for c in dl.LIGHTWEIGHT_CHANNELS[mission]:
        pd.DataFrame({c: np.sin(np.arange(len(idx)) / 9)}, index=idx).to_pickle(d / "channels" / f"{c}.zip")
    c = dl.LIGHTWEIGHT_CHANNELS[mission][0]
    pd.DataFrame({"ID": ["a"], "Channel": [c], "StartTime": [str(cut + pd.Timedelta(hours=1))],
                  "EndTime": [str(cut + pd.Timedelta(hours=2))]}).to_csv(d / "labels.csv", index=False)
    pd.DataFrame({"ID": ["a"], "Category": ["Anomaly"]}).to_csv(d / "anomaly_types.csv", index=False)


tmp = Path(tempfile.mkdtemp())
print("TEST 1: a mission is gridded, saved, cleaned up, and skipped the second time")
info = fit.prepare_mission(1, tmp / "raw", tmp / "grid1", fake_fetch)
assert len(info["channels"]) == 6 and not (tmp / "raw" / "ESA-Mission1").exists()
z = np.load(tmp / "grid1" / "channel_41.npz")
assert len(z["value"]) == 1441 and (z["label"] == 1).sum() == 122   # 121 points, and the last label is held
row = info["channels"][0]
assert row["train_84m"] == 721 and row["test"] == 720 and row["train_3m"] == 0
assert fit.prepare_mission(1, tmp / "raw", tmp / "grid1", fake_fetch) == info and calls == [1]
print("  PASS")

print("TEST 2: projected hours match a hand calculation")
ch = pd.DataFrame([{"mission": 1, "test": 1250, **{f"train_{m}m": 1260 for m in (3, 10, 21, 42, 84)}}])
p = fit.project(ch, {1: {"train_steps_per_s": 10.0, "windows_per_s": 100.0}}).iloc[0]
train = 3 * 35 * (800 / 64 / 10 + 200 / 100) / 3600
forecast = 3 * (200 * 51 + 1000 * 51) / 100 / 3600
assert abs(p["train_hours"] - train) < 1e-12 and abs(p["forecast_hours"] - forecast) < 1e-12
print("  PASS")

print("TEST 3: the plan's choice rule")
t = pd.DataFrame([(1, 3, 1, 9), (1, 3, 10, 2), (1, 84, 1, 40), (1, 84, 10, 14),
                  (2, 1, 1, 16), (2, 1, 10, 3), (2, 5, 10, 8)],
                 columns=["mission", "train_months", "dropout_stride", "total_hours"])
picks = fit.choose(t)
assert (picks[1]["train_months"], picks[1]["dropout_stride"]) == (3, 1)
assert (picks[2]["train_months"], picks[2]["dropout_stride"]) == (5, 10)
assert fit.choose(t, limit=1)[1] is None
print("  PASS")

print("TEST 4: a download that keeps dropping is continued, not restarted")
payload = np.random.default_rng(0).bytes(3_000_000)
seen = []


class Flaky(http.server.BaseHTTPRequestHandler):
    """Answers like Zenodo (206, chunked, no Content-Length), but drops after 1.2 MB."""
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        start = int(self.headers["Range"].split("=")[1].split("-")[0])
        seen.append(start)
        self.send_response(206)
        self.send_header("Content-Range", f"bytes {start}-{len(payload) - 1}/{len(payload)}")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        body = b"" if self.path == "/dead" else payload[start:start + 1_200_000]
        for i in range(0, len(body), 100_000):
            piece = body[i:i + 100_000]
            self.wfile.write(b"%x\r\n" % len(piece) + piece + b"\r\n")
        if body and start + len(body) == len(payload):
            self.wfile.write(b"0\r\n\r\n")
        self.close_connection = True


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Flaky)
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_address[1]}"
fit.download_resumable(base + "/a", tmp / "a.zip", wait=0)
assert (tmp / "a.zip").read_bytes() == payload and len(seen) >= 3 and seen == sorted(set(seen)), seen
try:
    fit.download_resumable(base + "/dead", tmp / "b.zip", max_stalls=2, wait=0)
    raise AssertionError("a dead server must stop the run")
except RuntimeError as e:
    assert "download failed" in str(e)
server.shutdown()
print("  PASS")

print("TEST 5: a Deflate64 member is extracted (Python's zipfile alone cannot)")
# Uncompressed deflate blocks are valid Deflate64 too, so a stored-block zip
# relabelled as method 9 is a real Deflate64 file.
text = b"ID,Channel\n" * 9000
z64 = tmp / "d64.zip"
with zipfile.ZipFile(z64, "w", zipfile.ZIP_DEFLATED, compresslevel=0) as zf:
    zf.writestr("M/labels.csv", text)
raw = bytearray(z64.read_bytes())
raw[8:10] = b"\x09\x00"
raw[raw.index(b"PK\x01\x02") + 10] = 9
z64.write_bytes(raw)
assert dl.extract(z64, tmp / "d64") == ["M/labels.csv"]
assert (tmp / "d64" / "M" / "labels.csv").read_bytes() == text
print("  PASS")

if importlib.util.find_spec("torch"):
    print("TEST 6: the whole run on CPU, both missions")
    fit.main(tmp / "out", tmp / "raw", "cpu", fetch=fake_fetch, train_steps=2, infer_batches=1, n=2000)
    res = json.loads((tmp / "out" / "results" / "u5_fit_info.json").read_text())
    assert res["decision"]["memory_fits"] in (True, False)
    assert res["decision"]["enough_test_anomalies"] == {"1": False, "2": False}
    assert len(pd.read_csv(tmp / "out" / "results" / "u5_fit_channels.csv")) == 17
    print("  PASS")
else:
    print("TEST 6: skipped, torch is not installed")

print("ALL ESA FIT CHECK TESTS PASSED")
