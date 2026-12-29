"""
Download the ESA Anomalies Dataset (ESA-AD, the data behind ESA-ADB) into
data/raw/esa_adb/. P1 phase U1.

Source (checked 2026-12-08, see data/ESA_ADB.md for links):
  Zenodo record 15237121, "ESA Anomaly Dataset", version v2, published
  2025-04-17, open access, licence CC BY 3.0 IGO. Three zip files, one per
  mission; only Mission1 and Mission2 are used in the ESA-ADB benchmark.
  No account or token is needed.

Run from the project folder:

    python -m src.download_esa_adb --inspect              # sizes only, a few MB
    python -m src.download_esa_adb                        # Mission1 + Mission2
    python -m src.download_esa_adb --missions 1 --lightweight --delete-zip

--inspect reads only each zip's central directory with HTTP Range requests,
so it reports compressed and uncompressed sizes without downloading the
archives. Use it to check disk before committing to a Kaggle or Colab run.

Safety: we never load or execute anything from the archives here. Note for
later phases: the channel files inside are pandas pickles (the ESA-ADB repo
reads them with pd.read_pickle). Unpickling runs code, so only unpickle files
whose zip passed the MD5 check below.

Every downloaded zip is checked against the MD5 that Zenodo publishes.
Extraction refuses absolute paths and '..' entries. The script is
idempotent: a mission already extracted is left alone.
"""

import argparse
import hashlib
import shutil
import struct
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ESA_RAW_DIR = PROJECT_ROOT / "data" / "raw" / "esa_adb"

ZENODO_RECORD = "15237121"
ZENODO_BASE = f"https://zenodo.org/records/{ZENODO_RECORD}/files"

# MD5s as published on the Zenodo record page for v2 (read 2026-12-08).
MISSIONS = {
    1: {"file": "ESA-Mission1.zip", "md5": "9770ad12ed730238f37c42d5c27ab436"},
    2: {"file": "ESA-Mission2.zip", "md5": "bfc72012691427d9327eb41f726ce45e"},
    3: {"file": "ESA-Mission3.zip", "md5": "d63943f09c81378acd9fc5e565ecc66e"},
}
BENCHMARK_MISSIONS = (1, 2)  # Mission3 is not part of the ESA-ADB benchmark.

# Lightweight channel subsets used by the ESA-ADB authors (subset_channels in
# mission1_experiments.py and mission2_experiments.py of kplabs-pl/ESA-ADB).
LIGHTWEIGHT_CHANNELS = {
    1: tuple(f"channel_{i}" for i in range(41, 47)),   # 6 channels, subsystem 5
    2: tuple(f"channel_{i}" for i in range(18, 29)),   # 11 channels, subsystem 1
}

CHUNK = 1 << 20
DEFLATE64 = 9          # zip compression method that Python's zipfile cannot read
TAIL_BYTES = 1 << 16  # enough for the end-of-central-directory record


def url_for(mission: int, base: str = ZENODO_BASE) -> str:
    return f"{base}/{MISSIONS[mission]['file']}?download=1"


# --- Inspect: read the zip index with Range requests ----------------------

class RangeNotSupported(RuntimeError):
    pass


def _get_range(url: str, start: int, end: int) -> bytes:
    """Bytes start..end inclusive. Refuses to fall back to a full download."""
    req = urllib.request.Request(url, headers={"Range": f"bytes={start}-{end}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        if r.status != 206:
            raise RangeNotSupported(f"{url}: server answered {r.status}, not 206")
        return r.read()


def _remote_size(url: str) -> int:
    """Total size from a 1-byte Range request (Content-Range: bytes 0-0/N)."""
    req = urllib.request.Request(url, headers={"Range": "bytes=0-0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        if r.status != 206:
            raise RangeNotSupported(f"{url}: server answered {r.status}, not 206")
        content_range = r.headers.get("Content-Range", "")
        r.read()
    return int(content_range.rsplit("/", 1)[1])


def _central_directory(url: str) -> tuple[int, bytes]:
    """Return (archive size, central directory bytes), handling zip64."""
    size = _remote_size(url)
    tail_start = max(0, size - TAIL_BYTES)
    tail = _get_range(url, tail_start, size - 1)
    eocd = tail.rfind(b"PK\x05\x06")
    if eocd < 0:
        raise ValueError(f"{url}: no end-of-central-directory record found")
    cd_size, cd_offset = struct.unpack("<II", tail[eocd + 12: eocd + 20])
    if cd_offset == 0xFFFFFFFF or cd_size == 0xFFFFFFFF:
        loc = tail.rfind(b"PK\x06\x07", 0, eocd)
        if loc < 0:
            raise ValueError(f"{url}: zip64 locator missing")
        (z64_eocd_off,) = struct.unpack("<Q", tail[loc + 8: loc + 16])
        rec = _get_range(url, z64_eocd_off, z64_eocd_off + 55)
        if rec[:4] != b"PK\x06\x06":
            raise ValueError(f"{url}: zip64 end record missing")
        cd_size, cd_offset = struct.unpack("<QQ", rec[40:56])
    return size, _get_range(url, cd_offset, cd_offset + cd_size - 1)


def _parse_central_directory(cd: bytes) -> list[dict]:
    """Name, compressed and uncompressed size of every entry."""
    entries, pos = [], 0
    while pos + 46 <= len(cd) and cd[pos: pos + 4] == b"PK\x01\x02":
        comp, uncomp = struct.unpack("<II", cd[pos + 20: pos + 28])
        n_len, x_len, c_len = struct.unpack("<HHH", cd[pos + 28: pos + 34])
        name = cd[pos + 46: pos + 46 + n_len].decode("utf-8", "replace")
        extra = cd[pos + 46 + n_len: pos + 46 + n_len + x_len]
        if 0xFFFFFFFF in (comp, uncomp):
            # Zip64 extra field: uncompressed first, then compressed, each
            # present only if the 32-bit field is 0xFFFFFFFF.
            e = 0
            while e + 4 <= len(extra):
                tag, sz = struct.unpack("<HH", extra[e: e + 4])
                if tag == 0x0001:
                    vals, p = [], e + 4
                    while p + 8 <= e + 4 + sz:
                        vals.append(struct.unpack("<Q", extra[p: p + 8])[0])
                        p += 8
                    it = iter(vals)
                    if uncomp == 0xFFFFFFFF:
                        uncomp = next(it)
                    if comp == 0xFFFFFFFF:
                        comp = next(it)
                    break
                e += 4 + sz
        entries.append({"name": name, "compressed": comp, "uncompressed": uncomp})
        pos += 46 + n_len + x_len + c_len
    return entries


def inspect_remote(url: str) -> dict:
    size, cd = _central_directory(url)
    entries = _parse_central_directory(cd)
    files = [e for e in entries if not e["name"].endswith("/")]
    return {
        "archive_bytes": size,
        "n_files": len(files),
        "uncompressed_bytes": sum(e["uncompressed"] for e in files),
        "channel_files": sum(1 for e in files if "/channels/" in "/" + e["name"]),
        "telecommand_files": sum(1 for e in files if "/telecommands/" in "/" + e["name"]),
        "top_level": sorted({e["name"].split("/", 1)[0] for e in entries}),
        "entries": files,
    }


# --- Download, verify, extract --------------------------------------------

def md5_of(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def download(url: str, dest: Path, expected_md5: str) -> None:
    """Stream to a .part file, check the MD5, then rename. Reuse a good zip."""
    if dest.exists():
        if md5_of(dest) == expected_md5:
            print(f"  {dest.name}: already downloaded, MD5 ok")
            return
        print(f"  {dest.name}: MD5 mismatch on existing file, downloading again")
        dest.unlink()
    part = dest.with_suffix(dest.suffix + ".part")
    dest.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.md5()
    with urllib.request.urlopen(url, timeout=120) as r, open(part, "wb") as out:
        total = int(r.headers.get("Content-Length") or 0)
        done, next_report = 0, 256 * CHUNK
        for block in iter(lambda: r.read(CHUNK), b""):
            out.write(block)
            h.update(block)
            done += len(block)
            if done >= next_report:
                print(f"  {dest.name}: {done / 1e9:.2f} / {total / 1e9:.2f} GB")
                next_report += 256 * CHUNK
    got = h.hexdigest()
    if got != expected_md5:
        part.unlink()
        raise RuntimeError(f"{dest.name}: MD5 {got} != published {expected_md5}")
    part.rename(dest)
    print(f"  {dest.name}: downloaded, MD5 ok")


def _safe_target(root: Path, name: str) -> Path:
    target = (root / name).resolve()
    if name.startswith(("/", "\\")) or ".." in Path(name).parts or not target.is_relative_to(root.resolve()):
        raise ValueError(f"unsafe path in archive: {name!r}")
    return target


def _wanted(name: str, channels: set[str] | None) -> bool:
    """Keep everything except channel files outside the chosen subset."""
    if channels is None:
        return True
    parts = Path(name).parts
    if "channels" in parts[:-1]:
        return Path(name).name.removesuffix(".zip") in channels
    return True


def _unzip_member(zip_path: Path, info: zipfile.ZipInfo, target: Path) -> None:
    """Write one member with the ``unzip`` program, which also checks its CRC.

    One file in ESA-Mission1.zip is packed with Deflate64, which Python's zipfile
    cannot read. ``unzip`` can, and is present on Colab, Kaggle, Linux and macOS.
    """
    if shutil.which("unzip") is None:
        raise RuntimeError(f"{info.filename} needs the 'unzip' program; install it and run again")
    with open(target, "wb") as out:
        subprocess.run(["unzip", "-p", str(zip_path), info.filename], stdout=out, check=True)
    if target.stat().st_size != info.file_size:
        raise RuntimeError(f"{info.filename}: unzip wrote {target.stat().st_size} bytes, "
                           f"expected {info.file_size}")


def extract(zip_path: Path, dest: Path, channels: set[str] | None = None) -> list[str]:
    """Extract members (optionally a channel subset) safely; return names."""
    written = []
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            target = _safe_target(dest, info.filename)
            if info.is_dir() or not _wanted(info.filename, channels):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            if info.compress_type == DEFLATE64:
                _unzip_member(zip_path, info, target)
            else:
                with zf.open(info) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out, CHUNK)
            written.append(info.filename)
    return written


def _marker(dest: Path, mission: int) -> Path:
    return dest / f".mission{mission}_complete"


def fetch_mission(mission: int, dest: Path, base: str = ZENODO_BASE,
                  lightweight: bool = False, delete_zip: bool = False,
                  md5: str | None = None) -> None:
    info = MISSIONS[mission]
    marker = _marker(dest, mission)
    if marker.exists():
        print(f"Mission{mission}: already extracted, nothing to do.")
        return
    zip_path = dest / "zips" / info["file"]
    download(url_for(mission, base), zip_path, md5 or info["md5"])
    channels = set(LIGHTWEIGHT_CHANNELS[mission]) if lightweight else None
    names = extract(zip_path, dest, channels)
    n_channels = sum(1 for n in names if "channels" in Path(n).parts[:-1])
    if not any(Path(n).name == "labels.csv" for n in names):
        raise RuntimeError(f"Mission{mission}: labels.csv not found in archive")
    if lightweight and n_channels != len(channels):
        raise RuntimeError(f"Mission{mission}: expected {len(channels)} lightweight "
                           f"channel files, extracted {n_channels}")
    marker.write_text("lightweight\n" if lightweight else "full\n")
    print(f"Mission{mission}: extracted {len(names)} files ({n_channels} channel files)")
    if delete_zip:
        zip_path.unlink()
        print(f"  deleted {zip_path.name}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--missions", type=int, nargs="+", default=list(BENCHMARK_MISSIONS),
                   choices=sorted(MISSIONS))
    p.add_argument("--inspect", action="store_true",
                   help="report sizes from the zip index only; download nothing")
    p.add_argument("--lightweight", action="store_true",
                   help="extract only the authors' lightweight channel subset")
    p.add_argument("--delete-zip", action="store_true",
                   help="delete each zip after a verified extraction")
    p.add_argument("--dest", type=Path, default=ESA_RAW_DIR)
    p.add_argument("--base-url", default=ZENODO_BASE, help=argparse.SUPPRESS)
    args = p.parse_args(argv)

    if args.inspect:
        for m in args.missions:
            r = inspect_remote(url_for(m, args.base_url))
            print(f"Mission{m}: archive {r['archive_bytes']:,} B, "
                  f"uncompressed {r['uncompressed_bytes']:,} B, "
                  f"{r['n_files']} files ({r['channel_files']} channel, "
                  f"{r['telecommand_files']} telecommand), top level {r['top_level']}")
        return 0

    probe = args.dest
    while not probe.exists():
        probe = probe.parent
    print(f"Free disk at destination: {shutil.disk_usage(probe).free / 1e9:.1f} GB")
    for m in args.missions:
        fetch_mission(m, args.dest, args.base_url, args.lightweight, args.delete_zip)
    return 0


if __name__ == "__main__":
    sys.exit(main())
