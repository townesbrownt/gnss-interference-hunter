"""Download one adsb.lol day and convert one region's trace points to Parquet.

Usage: uv run python -m gnss_hunter.ingest 2026-12-15 --region baltic [--keep-raw]
"""

import argparse
import functools
import gzip
import json
import math
import os
import re
import tarfile
import time
import urllib.request
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

# (lat_min, lat_max, lon_min, lon_max). Baltic box covers Kaliningrad plus the
# surrounding sea, Poland, Lithuania, Latvia and southern Finland/Sweden.
REGIONS = {"baltic": (52.5, 60.0, 14.0, 28.0)}

# Integrity and accuracy keys copied from the per-point aircraft object (index 8).
AC_KEYS = ["nic", "rc", "nac_p", "nac_v", "sil", "nic_baro", "rssi", "flight"]

SCHEMA = pa.schema(
    [
        ("icao", pa.string()),
        ("ts", pa.float64()),  # Unix seconds, UTC
        ("lat", pa.float64()),
        ("lon", pa.float64()),
        ("alt_baro", pa.int32()),  # ft, null when on ground or unknown
        ("on_ground", pa.bool_()),
        ("gs", pa.float32()),
        ("track", pa.float32()),
        ("flags", pa.int16()),
        ("baro_rate", pa.int32()),
        ("source", pa.string()),
        ("alt_geom", pa.int32()),
        ("nic", pa.int8()),
        ("rc", pa.int32()),
        ("nac_p", pa.int8()),
        ("nac_v", pa.int8()),
        ("sil", pa.int8()),
        ("nic_baro", pa.int8()),
        ("rssi", pa.float32()),
        ("flight", pa.string()),
    ]
)

REPO = "adsblol/globe_history_{year}"


class ChainedReader:
    """Read several files as one stream, like `cat a b | ...`, without joining them on disk."""

    def __init__(self, paths):
        self._paths = list(paths)
        self._f = None

    def read(self, n=-1):
        out = b""
        while n < 0 or len(out) < n:
            if self._f is None:
                if not self._paths:
                    break
                src = self._paths.pop(0)
                # a URL streams straight from the release: no disk copy, and parsing overlaps the download
                self._f = urllib.request.urlopen(src) if str(src).startswith("http") else open(src, "rb")
            chunk = self._f.read(-1 if n < 0 else n - len(out))
            if not chunk:
                self._f.close()
                self._f = None
                continue
            out += chunk
        return out


def _int(v):
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def trace_rows(trace, bbox):
    """Yield one row tuple per trace point that falls inside bbox."""
    lat0, lat1, lon0, lon1 = bbox
    icao = trace["icao"]
    t0 = trace["timestamp"]
    for p in trace["trace"]:
        lat, lon = p[1], p[2]
        if lat is None or lon is None or not (lat0 <= lat <= lat1 and lon0 <= lon <= lon1):
            continue
        p = p + [None] * (14 - len(p))  # pre-2022 files have 9 fields; pad so short points don't abort
        alt = p[3]
        ac = p[8] if isinstance(p[8], dict) else {}
        ext = p[9:14]
        yield (
            icao,
            t0 + p[0],
            lat,
            lon,
            _int(alt),
            None if alt is None else alt == "ground",  # unknown altitude is not "airborne"
            _num(p[4]),
            _num(p[5]),
            _int(p[6]),
            _int(p[7]),
            ext[0],
            _int(ext[1]),
            *(_int(ac.get(k)) for k in ("nic", "rc", "nac_p", "nac_v", "sil", "nic_baro")),
            _num(ac.get("rssi")),
            (ac.get("flight") or "").strip() or None,
        )


@functools.cache
def region_pattern(bbox):
    """Bytes regex matching a trace point `[t,lat,lon,` whose lat/lon integer parts fall in bbox.

    A cheap superset test on the raw JSON: a trace with no match has no point in bbox, so it is
    skipped without json.loads (most of the ingest time). Matches outside bbox are dropped later.
    """
    def ints(a, b):  # every integer-part string of a number in [a, b]
        out = {str(i) for i in range(math.floor(a), math.ceil(b) + 1)}
        return "|".join(out | ({"-0"} if a < 0 else set()))
    lat0, lat1, lon0, lon1 = bbox
    num = r"(?:\.\d*)?,\s*"
    return re.compile(rf"\[\s*-?[\d.]+,\s*(?:{ints(lat0, lat1)}){num}(?:{ints(lon0, lon1)}){num}".encode())


def parse_blobs(blobs, bbox):
    """Worker: raw (maybe gzipped) trace files -> (n_traces, n_aircraft_in_region, rows)."""
    pat = region_pattern(bbox)
    rows, hits = [], 0
    for data in blobs:
        if data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        if not pat.search(data):
            continue
        r = list(trace_rows(json.loads(data), bbox))
        rows += r
        hits += bool(r)
    return len(blobs), hits, rows


def iter_blobs(fileobj, batch=256):
    """Yield lists of raw trace_full file contents from a streamed globe_history tar."""
    out = []
    with tarfile.open(fileobj=fileobj, mode="r|") as tar:
        for m in tar:
            if m.isfile() and "/traces/" in "/" + m.name and "trace_full" in m.name:
                out.append(tar.extractfile(m).read())
                if len(out) == batch:
                    yield out
                    out = []
    if out:
        yield out


def convert(parts, bbox, out_path, workers=None):
    """Stream the tar parts (paths or URLs) and write the region's points to one Parquet file.

    The tar is read in this process; decompressing and parsing run in a process pool.
    Returns stats.
    """
    workers = workers or os.cpu_count() or 1
    rows, n_traces, n_hit = [], 0, 0
    pending = deque()

    def collect():
        nonlocal n_traces, n_hit
        t, h, r = pending.popleft().result()
        n_traces, n_hit = n_traces + t, n_hit + h
        rows.extend(r)

    with ProcessPoolExecutor(workers) as pool:
        for blobs in iter_blobs(ChainedReader(parts)):
            if len(pending) >= 2 * workers:  # bounded: never hold more than a few batches in memory
                collect()
            pending.append(pool.submit(parse_blobs, blobs, bbox))
        while pending:
            collect()
    cols = list(zip(*rows)) or [[] for _ in SCHEMA]
    table = pa.table([pa.array(c, type=f.type) for c, f in zip(cols, SCHEMA)], schema=SCHEMA)
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, out_path, compression="zstd")
    return {"traces": n_traces, "aircraft_in_region": n_hit, "points": table.num_rows}


def assets(day, release="prod-0"):
    """The release's tar parts for day (YYYY-MM-DD), in order, as GitHub API asset dicts."""
    tag = f"v{day.replace('-', '.')}-planes-readsb-{release}"
    api = f"https://api.github.com/repos/{REPO.format(year=day[:4])}/releases/tags/{tag}"
    with urllib.request.urlopen(api) as r:
        return sorted(json.load(r)["assets"], key=lambda a: a["name"])


def download(day, raw_dir, release="prod-0"):
    """Download all tar parts of the release for day (YYYY-MM-DD). Returns part paths."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for a in assets(day, release):
        dest = raw_dir / a["name"]
        if not (dest.exists() and dest.stat().st_size == a["size"]):
            urllib.request.urlretrieve(a["browser_download_url"], dest)
        if dest.stat().st_size != a["size"]:
            raise RuntimeError(f"size mismatch for {dest}")
        paths.append(dest)
    return paths


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("day", help="YYYY-MM-DD")
    ap.add_argument("--region", default="baltic", choices=REGIONS)
    ap.add_argument("--data", default="data", type=Path)
    ap.add_argument("--release", default="prod-0", choices=["prod-0", "mlatonly-0"],
                    help="mlatonly-0: MLAT positions only, an independent check on reported GNSS positions")
    ap.add_argument("--keep-raw", action="store_true",
                    help="save the tar parts under data/raw and keep them (default: stream, nothing saved)")
    a = ap.parse_args()

    if a.keep_raw:
        parts = download(a.day, a.data / "raw", a.release)
    else:
        # shortcut: a dropped connection fails the run (no resume); retry the run, or use --keep-raw
        parts = [x["browser_download_url"] for x in assets(a.day, a.release)]
    region_dir = a.region if a.release == "prod-0" else f"{a.region}-{a.release.removesuffix('-0')}"
    out = a.data / "parquet" / region_dir / f"{a.day}.parquet"
    start = time.time()
    stats = convert(parts, REGIONS[a.region], out)
    stats["seconds"] = round(time.time() - start)
    stats["parquet_mb"] = round(out.stat().st_size / 1e6, 1)
    print(json.dumps(stats))


if __name__ == "__main__":
    main()
