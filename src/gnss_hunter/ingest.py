"""Download one adsb.lol day and convert one region's trace points to Parquet.

Usage: uv run python -m gnss_hunter.ingest 2026-12-15 --region baltic [--keep-raw]
"""

import argparse
import gzip
import json
import tarfile
import time
import urllib.request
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
                self._f = open(self._paths.pop(0), "rb")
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


def iter_traces(fileobj):
    """Yield parsed trace dicts from a streamed globe_history tar."""
    with tarfile.open(fileobj=fileobj, mode="r|") as tar:
        for m in tar:
            if not m.isfile() or "/traces/" not in "/" + m.name or "trace_full" not in m.name:
                continue
            data = tar.extractfile(m).read()
            if data[:2] == b"\x1f\x8b":
                data = gzip.decompress(data)
            yield json.loads(data)


def convert(parts, bbox, out_path):
    """Stream the tar parts and write the region's points to one Parquet file. Returns stats."""
    cols = {f.name: [] for f in SCHEMA}
    names = SCHEMA.names
    n_traces = n_hit = 0
    for trace in iter_traces(ChainedReader(parts)):
        n_traces += 1
        hit = False
        for row in trace_rows(trace, bbox):
            hit = True
            for k, v in zip(names, row):
                cols[k].append(v)
        n_hit += hit
    table = pa.table(cols, schema=SCHEMA)
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, out_path, compression="zstd")
    return {"traces": n_traces, "aircraft_in_region": n_hit, "points": table.num_rows}


def download(day, raw_dir, release="prod-0"):
    """Download all tar parts of the prod release for day (YYYY-MM-DD). Returns part paths."""
    tag = f"v{day.replace('-', '.')}-planes-readsb-{release}"
    api = f"https://api.github.com/repos/{REPO.format(year=day[:4])}/releases/tags/{tag}"
    with urllib.request.urlopen(api) as r:
        assets = sorted(json.load(r)["assets"], key=lambda a: a["name"])
    raw_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for a in assets:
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
    ap.add_argument("--keep-raw", action="store_true", help="keep the downloaded tar parts")
    a = ap.parse_args()

    parts = download(a.day, a.data / "raw", a.release)
    region_dir = a.region if a.release == "prod-0" else f"{a.region}-{a.release.removesuffix('-0')}"
    out = a.data / "parquet" / region_dir / f"{a.day}.parquet"
    start = time.time()
    stats = convert(parts, REGIONS[a.region], out)
    stats["seconds"] = round(time.time() - start)
    stats["parquet_mb"] = round(out.stat().st_size / 1e6, 1)
    print(json.dumps(stats))
    if not a.keep_raw:
        for p in parts:
            p.unlink()


if __name__ == "__main__":
    main()
