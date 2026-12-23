"""Download one adsb.lol day and convert one region's trace points to Parquet.

Usage: uv run python -m gnss_hunter.ingest 2026-12-15 [--region baltic black_sea ...] [--keep-raw]
"""

import argparse
import functools
import gzip
import json
import math
import os
import re
import shutil
import sys
import tarfile
import time
import urllib.request
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

# (lat_min, lat_max, lon_min, lon_max). Boxes must not overlap. Hotspots from gpsjam.org and
# public reporting (docs/design-log.md, 2026-12-18).
REGIONS = {
    "baltic": (52.5, 63.0, 14.0, 34.0),  # Kaliningrad, the sea, Poland, the Baltic states, S Finland/Sweden, St Petersburg
    "black_sea": (40.5, 48.0, 27.0, 42.0),  # Black Sea, Crimea, Romania/Bulgaria coast, N Turkey
    "east_med": (29.0, 37.5, 25.0, 37.0),  # Cyprus, Israel, Lebanon, Syria coast, S Turkey, Egypt NE
    "middle_east": (24.0, 40.0, 37.0, 60.0),  # Iraq, Iran, the Gulf, E Turkey, the Caucasus south
}

# Integrity and accuracy keys copied from the per-point aircraft object (index 8).
AC_KEYS = ["nic", "rc", "nac_p", "nac_v", "sil", "nic_baro", "rssi", "flight"]
# What the aircraft measures without GPS (mostly from Mode S replies to radar); gnss_hunter.unmask needs it.
AIR_KEYS = ["mach", "tas", "mag_heading", "true_heading"]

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
        ("ias", pa.float32()),  # knots, on most points
        *((k, pa.float32()) for k in AIR_KEYS),  # on about a quarter of points
        ("flight", pa.string()),
    ]
)

REPO = "adsblol/globe_history_{year}"
TIMEOUT_S = 60  # per socket read: a stalled download fails instead of hanging

# Safeguards for runs on Townes's PC (standing rule: protect the machine's health and lifespan).
MIN_FREE_GB = 1 if os.environ.get("CI") else 10  # spare space to keep; a CI runner has ~14 GB in all


def default_workers():
    """All cores on a CI runner; on a personal machine half of them, so it stays responsive and cooler."""
    n = os.cpu_count() or 1
    return n if os.environ.get("CI") else max(1, n // 2)


def be_gentle():
    """Lower this process's priority (the parsing workers inherit it) so interactive use comes first."""
    if hasattr(os, "nice"):
        os.nice(10)
    elif sys.platform == "win32":
        import ctypes
        BELOW_NORMAL_PRIORITY_CLASS = 0x4000
        k32 = ctypes.windll.kernel32
        # Without these types ctypes cuts the 64-bit handle to 32 bits, and the call fails without a word.
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.SetPriorityClass.argtypes = ctypes.c_void_p, ctypes.c_uint32
        if not k32.SetPriorityClass(k32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS):
            print("warning: could not lower this process's priority", file=sys.stderr)


def prune(data, keep_days, keep=()):
    """Delete local day files (data/{parquet,events,grid}/<region>/<day>...) older than the newest keep_days days.

    They are all rebuilt from the public release, so only recent days are worth keeping on disk.
    Days in keep (the one just ingested) are never deleted.
    """
    files = [f for sub in ("parquet", "events", "grid") for f in Path(data, sub).glob("*/*.parquet")]
    days = sorted({f.name[:10] for f in files}, reverse=True)
    old = set(days[keep_days:]) - set(keep)
    for f in files:
        if f.name[:10] in old:
            f.unlink()
    return sorted(old)


def check_disk(path, need_gb=0.0):
    """Raise before writing anything if the drive holding path would drop under MIN_FREE_GB."""
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    free_gb = shutil.disk_usage(path).free / 1e9
    if free_gb - need_gb < MIN_FREE_GB:
        raise SystemExit(f"only {free_gb:.0f} GB free on {path.resolve().anchor}; need {need_gb:.0f} GB plus "
                         f"{MIN_FREE_GB} GB spare. Free some space or use another --data folder.")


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
                self._f = urllib.request.urlopen(src, timeout=TIMEOUT_S) if str(src).startswith("http") else open(src, "rb")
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
            _num(ext[3]),
            *(_num(ac.get(k)) for k in AIR_KEYS),
            (ac.get("flight") or "").strip() or None,
        )


@functools.cache
def region_pattern(*bboxes):
    """Bytes regex matching a trace point `[t,lat,lon,` whose lat/lon integer parts fall in any bbox.

    A cheap superset test on the raw JSON: a trace with no match has no point in any bbox, so it is
    skipped without json.loads (most of the ingest time). Matches outside the boxes are dropped later.
    """
    def ints(a, b):  # every integer-part string of a number in [a, b]
        out = {str(i) for i in range(math.floor(a), math.ceil(b) + 1)}
        return "|".join(out | ({"-0"} if a < 0 else set()))
    num = r"(?:\.\d*)?,\s*"
    pairs = "|".join(f"(?:{ints(b[0], b[1])}){num}(?:{ints(b[2], b[3])})" for b in bboxes)
    return re.compile(rf"\[\s*-?[\d.]+,\s*(?:{pairs}){num}".encode())


def parse_blobs(blobs, boxes):
    """Worker: raw (maybe gzipped) trace files -> {region: [n_aircraft_in_region, Arrow table]}.

    boxes: tuple of (region, bbox) pairs. Each trace is parsed at most once for all regions.
    """
    pat = region_pattern(*(b for _, b in boxes))
    out = {name: [0, []] for name, _ in boxes}
    for data in blobs:
        if data[:2] == b"\x1f\x8b":
            data = gzip.decompress(data)
        if not pat.search(data):
            continue
        trace = json.loads(data)
        for name, bbox in boxes:
            r = list(trace_rows(trace, bbox))
            out[name][0] += bool(r)
            out[name][1] += r
    for v in out.values():  # Arrow is far smaller than Python tuples while the main process collects
        v[1] = _table(v[1])
    return out


def _table(rows):
    cols = list(zip(*rows)) or [[] for _ in SCHEMA]
    return pa.table([pa.array(c, type=f.type) for c, f in zip(cols, SCHEMA)], schema=SCHEMA)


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


def convert(parts, regions, workers=None):
    """Stream the tar parts (paths or URLs) once and write each region's points to its Parquet file.

    regions: {out_path: bbox}. The tar is read in this process; decompressing and parsing run in a
    process pool. Returns {"traces": n, str(out_path): {"aircraft_in_region": n, "points": n}}.
    """
    workers = workers or default_workers()
    boxes = tuple((str(p), b) for p, b in regions.items())
    rows = {name: [] for name, _ in boxes}
    hits = dict.fromkeys(rows, 0)
    n_traces = 0
    pending = deque()

    def collect():
        n, fut = pending.popleft()
        for name, (h, t) in fut.result().items():
            hits[name] += h
            rows[name].append(t)
        return n

    with ProcessPoolExecutor(workers) as pool:
        for blobs in iter_blobs(ChainedReader(parts)):
            if len(pending) >= 2 * workers:  # bounded: never hold more than a few batches in memory
                n_traces += collect()
            pending.append((len(blobs), pool.submit(parse_blobs, blobs, boxes)))
        while pending:
            n_traces += collect()
    stats = {"traces": n_traces}
    for name, tables in rows.items():
        table = pa.concat_tables(tables).combine_chunks() if tables else _table([])
        Path(name).parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(table, name, compression="zstd", compression_level=9)  # 14% smaller than the default 3
        stats[name] = {"aircraft_in_region": hits[name], "points": table.num_rows}
    return stats


def assets(day, release="prod-0"):
    """The release's tar parts for day (YYYY-MM-DD), in order, as GitHub API asset dicts."""
    tag = f"v{day.replace('-', '.')}-planes-readsb-{release}"
    api = f"https://api.github.com/repos/{REPO.format(year=day[:4])}/releases/tags/{tag}"
    req = urllib.request.Request(api)
    if os.environ.get("GITHUB_TOKEN"):  # anonymous calls are limited per IP address, which GitHub's runners share
        req.add_unredirected_header("Authorization", f"Bearer {os.environ['GITHUB_TOKEN']}")
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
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
    ap.add_argument("--region", nargs="+", default=list(REGIONS), choices=REGIONS,
                    help="one or more regions, all read in one pass (default: all)")
    ap.add_argument("--data", default="data", type=Path)
    ap.add_argument("--release", default="prod-0", choices=["prod-0", "mlatonly-0"],
                    help="mlatonly-0: MLAT positions only, an independent check on reported GNSS positions")
    ap.add_argument("--workers", type=int, default=default_workers(),
                    help="parsing processes (default: all cores on CI, half on a personal machine)")
    ap.add_argument("--keep-days", type=int, default=7,
                    help="after ingesting, delete local day files beyond the newest N days (0: keep all)")
    ap.add_argument("--keep-raw", action="store_true",
                    help="save the tar parts under data/raw and keep them (default: stream, nothing saved)")
    a = ap.parse_args()

    be_gentle()
    # streaming writes only the Parquet output (tens of MB); --keep-raw also stores the whole release
    raw_gb = sum(x["size"] for x in assets(a.day, a.release)) / 1e9 if a.keep_raw else 0
    check_disk(a.data, raw_gb + 0.5)
    if a.keep_raw:
        parts = download(a.day, a.data / "raw", a.release)
    else:
        # shortcut: a dropped connection fails the run (no resume); retry the run, or use --keep-raw
        parts = [x["browser_download_url"] for x in assets(a.day, a.release)]
    suffix = "" if a.release == "prod-0" else "-" + a.release.removesuffix("-0")
    outs = {a.data / "parquet" / f"{r}{suffix}" / f"{a.day}.parquet": REGIONS[r] for r in a.region}
    start = time.time()
    stats = convert(parts, outs, a.workers)
    stats["seconds"] = round(time.time() - start)
    for out in outs:
        stats[str(out)]["parquet_mb"] = round(out.stat().st_size / 1e6, 1)
    if a.keep_days > 0:
        stats["pruned_days"] = prune(a.data, a.keep_days, keep=[a.day])
    print(json.dumps(stats, indent=1))


if __name__ == "__main__":
    main()
