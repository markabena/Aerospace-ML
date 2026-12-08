"""
Offline checks on src/download_esa_adb.py (P1 phase U1).

No network: a local HTTP server with Range support serves small fake mission
zips laid out like the real ones (channels/*.zip, telecommands/*.zip,
labels.csv, anomaly_types.csv, telecommands.csv). The fake channel files are
plain bytes, never pickles, and nothing is ever unpickled.

Run from projects/02_telemetry_anomaly:  python tests/test_download_esa_adb.py
"""
import hashlib
import http.server
import os
import re
import sys
import tempfile
import threading
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import download_esa_adb as esa  # noqa: E402


class RangeHandler(http.server.SimpleHTTPRequestHandler):
    """Static files with single-range support; '/norange/' ignores Range."""

    def log_message(self, *args):
        pass

    def do_GET(self):
        no_range = self.path.startswith("/norange/")
        if no_range:
            self.path = self.path[len("/norange"):]
        rng = self.headers.get("Range")
        path = Path(self.translate_path(self.path))
        if not rng or no_range or not path.is_file():
            return super().do_GET()
        data = path.read_bytes()
        start, end = (int(x) for x in re.match(r"bytes=(\d+)-(\d+)", rng).groups())
        end = min(end, len(data) - 1)
        body = data[start: end + 1]
        self.send_response(206)
        self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def make_mission_zip(path: Path, root: str, n_channels: int) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{root}/", b"")
        zf.writestr(f"{root}/labels.csv", "ID,Channel,StartTime,EndTime\n")
        zf.writestr(f"{root}/anomaly_types.csv", "ID,Category\n")
        zf.writestr(f"{root}/telecommands.csv", "Telecommand,Priority\n")
        zf.writestr(f"{root}/telecommands/telecommand_1.zip", b"tc" * 100)
        for i in range(1, n_channels + 1):
            zf.writestr(f"{root}/channels/channel_{i}.zip", os.urandom(50) + b"x" * 2000)


def md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


tmp = Path(tempfile.mkdtemp())
served = tmp / "served"
served.mkdir()
make_mission_zip(served / "ESA-Mission1.zip", "ESA-Mission1", 50)
make_mission_zip(served / "ESA-Mission2.zip", "ESA-Mission2", 20)
real_md5 = {m: esa.MISSIONS[m]["md5"] for m in (1, 2)}
for m in (1, 2):
    esa.MISSIONS[m]["md5"] = md5(served / f"ESA-Mission{m}.zip")

handler = lambda *a, **k: RangeHandler(*a, directory=str(served), **k)  # noqa: E731
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{server.server_address[1]}"

try:
    print("=" * 60)
    print("TEST 1: constants match the Zenodo record and the ESA-ADB repo")
    assert esa.ZENODO_RECORD == "15237121"
    for m, h in real_md5.items():
        assert re.fullmatch(r"[0-9a-f]{32}", h), h
    assert esa.BENCHMARK_MISSIONS == (1, 2)
    assert esa.LIGHTWEIGHT_CHANNELS[1] == tuple(f"channel_{i}" for i in range(41, 47))
    assert len(esa.LIGHTWEIGHT_CHANNELS[2]) == 11
    assert esa.url_for(1).startswith("https://zenodo.org/records/15237121/files/ESA-Mission1.zip")
    print("  PASS\n")

    print("TEST 2: inspect reads sizes from the zip index without downloading")
    r = esa.inspect_remote(esa.url_for(1, BASE))
    with zipfile.ZipFile(served / "ESA-Mission1.zip") as zf:
        files = [i for i in zf.infolist() if not i.is_dir()]
        assert r["uncompressed_bytes"] == sum(i.file_size for i in files)
        assert r["n_files"] == len(files)
    assert r["archive_bytes"] == (served / "ESA-Mission1.zip").stat().st_size
    assert r["channel_files"] == 50 and r["telecommand_files"] == 1, r
    assert r["top_level"] == ["ESA-Mission1"], r["top_level"]
    print("  PASS\n")

    print("TEST 3: inspect refuses a server that ignores Range")
    try:
        esa.inspect_remote(esa.url_for(1, BASE + "/norange"))
        raise AssertionError("expected RangeNotSupported")
    except esa.RangeNotSupported:
        pass
    print("  PASS\n")

    print("TEST 4: full download of one mission, MD5 checked, idempotent")
    dest = tmp / "raw_full"
    esa.fetch_mission(1, dest, BASE)
    root = dest / "ESA-Mission1"
    assert len(list((root / "channels").glob("*.zip"))) == 50
    assert (root / "labels.csv").exists() and (root / "telecommands.csv").exists()
    assert (dest / "zips" / "ESA-Mission1.zip").exists()
    assert not list(dest.rglob("*.part"))
    (root / "labels.csv").write_text("sentinel")
    esa.fetch_mission(1, dest, BASE)  # marker present: must not touch files
    assert (root / "labels.csv").read_text() == "sentinel"
    print("  PASS\n")

    print("TEST 5: lightweight subset extracts only the authors' channels")
    dest = tmp / "raw_light"
    esa.fetch_mission(1, dest, BASE, lightweight=True, delete_zip=True)
    got = sorted(p.stem for p in (dest / "ESA-Mission1" / "channels").glob("*.zip"))
    assert got == sorted(esa.LIGHTWEIGHT_CHANNELS[1]), got
    assert (dest / "ESA-Mission1" / "telecommands" / "telecommand_1.zip").exists()
    assert not (dest / "zips" / "ESA-Mission1.zip").exists()
    print("  PASS\n")

    print("TEST 6: lightweight fails loudly when subset channels are missing")
    try:
        esa.fetch_mission(2, tmp / "raw_bad_subset", BASE, lightweight=True)  # fake has channels 1-20, subset needs 18-28
        raise AssertionError("expected RuntimeError")
    except RuntimeError as e:
        assert "lightweight" in str(e)
    assert not esa._marker(tmp / "raw_bad_subset", 2).exists()
    print("  PASS\n")

    print("TEST 7: wrong MD5 aborts and leaves no file behind")
    dest = tmp / "raw_badmd5"
    try:
        esa.fetch_mission(2, dest, BASE, md5="0" * 32)
        raise AssertionError("expected RuntimeError")
    except RuntimeError as e:
        assert "MD5" in str(e)
    assert not list((dest / "zips").glob("*")), list((dest / "zips").glob("*"))
    print("  PASS\n")

    print("TEST 8: path traversal in an archive is refused")
    evil = tmp / "evil.zip"
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("ok/labels.csv", "x")
        zf.writestr("../escape.txt", "x")
    try:
        esa.extract(evil, tmp / "evil_out")
        raise AssertionError("expected ValueError")
    except ValueError:
        pass
    assert not (tmp / "escape.txt").exists()
    print("  PASS\n")

    print("TEST 9: zip64 central directory is parsed")
    big = served / "z64.zip"
    with zipfile.ZipFile(big, "w", zipfile.ZIP_STORED) as zf:
        for i in range(70000):  # > 65535 entries forces a zip64 end record
            zf.writestr(f"m/channels/c{i}.zip", b"")
    # Mark the 32-bit size and offset as 'see zip64 record', as a >4 GiB
    # archive would, so the zip64 branch is really exercised.
    raw = bytearray(big.read_bytes())
    eocd = raw.rfind(b"PK\x05\x06")
    raw[eocd + 12: eocd + 20] = b"\xff" * 8
    big.write_bytes(bytes(raw))
    r = esa.inspect_remote(f"{BASE}/z64.zip")
    assert r["n_files"] == 70000 and r["channel_files"] == 70000, r["n_files"]
    print("  PASS\n")

    print("TEST 10: CLI --inspect runs end to end")
    assert esa.main(["--inspect", "--missions", "1", "2", "--base-url", BASE]) == 0
    print("  PASS\n")
finally:
    server.shutdown()

print("ALL ESA-ADB DOWNLOAD TESTS PASSED")
