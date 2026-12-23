import gzip
import io
import json
import os
import random
import subprocess
import sys
import tarfile

import duckdb
import pytest

from gnss_hunter import ingest
from gnss_hunter.ingest import REGIONS, check_disk, convert, default_workers, prune, region_pattern, trace_rows

BALTIC = REGIONS["baltic"]

# Shaped like readsb trace_full files (see docs/data-access.md).
INSIDE = {
    "icao": "4ca7b5",
    "timestamp": 1765756800.0,
    "trace": [
        [0.0, 54.7, 20.5, 35000, 450.1, 90.0, 0, 0,
         {"type": "adsb_icao", "flight": "RYR1AB  ", "nic": 8, "rc": 186, "nac_p": 9, "sil": 3, "rssi": -20.5,
          "mach": 0.78, "tas": 450, "mag_heading": 85.1, "true_heading": 91.2},
         "adsb_icao", 35500, None, 262, None],
        [5.0, 54.7, 20.6, 35000, 450.0, 90.0, 0, 0, None, "adsb_icao", 35500, None, None, None],
        [10.0, 54.7, 20.7, "ground", 10.0, 180.0, 0, None,
         {"nic": 0, "rc": 0, "nac_p": 0}, "adsb_icao", None, None, None, None],
        [15.0, 40.0, 20.7, 35000, 450.0, 90.0, 0, 0, None, "mlat", None, None, None, None],  # outside
    ],
}
OUTSIDE = {"icao": "a1b2c3", "timestamp": 1765756800.0, "trace": [[0.0, 30.0, -97.0, 5000, 200, 0, 0, 0, None]]}


def make_tar_parts(tmp_path):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for t in (INSIDE, OUTSIDE):
            data = gzip.compress(json.dumps(t).encode())
            info = tarfile.TarInfo(f"traces/{t['icao'][-2:]}/trace_full_{t['icao']}.json")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        heat = b"x"
        info = tarfile.TarInfo("heatmap/00.bin.ttf")
        info.size = 1
        tar.addfile(info, io.BytesIO(heat))
    raw = buf.getvalue()
    cut = len(raw) // 3  # split mid-file, like adsb.lol's .tar.aa / .tar.ab
    a, b = tmp_path / "x.tar.aa", tmp_path / "x.tar.ab"
    a.write_bytes(raw[:cut])
    b.write_bytes(raw[cut:])
    return [a, b]


def test_trace_rows_maps_fields_and_filters_region():
    rows = list(trace_rows(INSIDE, BALTIC))
    assert len(rows) == 3
    r0 = rows[0]
    assert r0[0] == "4ca7b5" and r0[1] == 1765756800.0
    assert r0[4] == 35000 and r0[5] is False
    assert r0[10] == "adsb_icao" and r0[11] == 35500
    assert r0[12:15] == (8, 186, 9) and r0[-1] == "RYR1AB"
    assert r0[19:24] == (262.0, 0.78, 450.0, 85.1, 91.2)
    assert rows[1][12] is None  # no aircraft object -> nulls, not carried forward
    assert rows[2][4] is None and rows[2][5] is True  # "ground"


def test_short_pre2022_points_are_accepted():
    rows = list(trace_rows({"icao": "x", "timestamp": 0, "trace": [[1.0, 55.0, 20.0, 1000, 1, 2, 0, 0, None]]}, BALTIC))
    assert rows[0][10] is None and rows[0][12] is None


def test_unknown_altitude_and_very_short_point():
    rows = list(trace_rows({"icao": "x", "timestamp": 0, "trace": [[1.0, 55.0, 20.0, None, 1, 2, 0]]}, BALTIC))
    assert rows[0][4] is None and rows[0][5] is None and rows[0][9] is None


def test_convert_split_tar_to_parquet(tmp_path):
    out, empty = tmp_path / "out.parquet", tmp_path / "empty.parquet"
    stats = convert(make_tar_parts(tmp_path), {out: BALTIC, empty: REGIONS["east_med"]})
    assert stats == {"traces": 2, str(out): {"aircraft_in_region": 1, "points": 3},
                     str(empty): {"aircraft_in_region": 0, "points": 0}}
    n, nic_max = duckdb.sql(f"select count(*), max(nic) from '{out.as_posix()}'").fetchall()[0]
    assert (n, nic_max) == (3, 8)


def test_region_pattern_never_misses_a_point_in_the_box():
    rng = random.Random(0)
    boxes = [*REGIONS.values(), (-12.5, -3.0, -8.0, 2.0)]  # last box straddles 0 in lon, negative lat
    for bbox in boxes:
        pat = region_pattern(*boxes)
        for _ in range(2000):
            lat = round(rng.uniform(bbox[0], bbox[1]), rng.choice([0, 1, 6]))
            lon = round(rng.uniform(bbox[2], bbox[3]), rng.choice([0, 1, 6]))
            pt = [round(rng.uniform(0, 86400), 2), lat, lon, 35000, None]
            for sep in ((",", ":"), (", ", ": ")):  # readsb writes compact JSON; json.dumps adds spaces
                blob = json.dumps({"icao": "x", "trace": [pt]}, separators=sep).encode()
                assert pat.search(blob), blob
    assert not region_pattern(BALTIC).search(json.dumps(OUTSIDE).encode())
    assert not region_pattern(*REGIONS.values()).search(json.dumps(OUTSIDE).encode())


def test_regions_do_not_overlap():
    boxes = list(REGIONS.values())
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            assert a[1] <= b[0] or b[1] <= a[0] or a[3] <= b[2] or b[3] <= a[2], (a, b)


def test_pc_safeguards(tmp_path, monkeypatch):
    monkeypatch.delenv("CI", raising=False)
    assert 1 <= default_workers() <= max(1, (os.cpu_count() or 1) // 2)
    check_disk(tmp_path)  # this machine has room
    monkeypatch.setattr(ingest, "MIN_FREE_GB", 10**9)
    with pytest.raises(SystemExit, match="GB free"):
        check_disk(tmp_path)


def test_prune_keeps_the_newest_days_only(tmp_path):
    names = {"parquet/baltic": ["2026-12-13.parquet", "2026-12-14.parquet", "2026-12-15.parquet"],
             "parquet/baltic-mlatonly": ["2026-12-13.parquet", "2026-12-15.parquet"],
             "grid/baltic": ["2026-12-13-daily-res6.parquet", "2026-12-15-hourly-res6.parquet"]}
    for d, fs in names.items():
        (tmp_path / d).mkdir(parents=True)
        for f in fs:
            (tmp_path / d / f).write_bytes(b"x")
    (tmp_path / "reference").mkdir()
    (tmp_path / "reference" / "gpsjam.csv").write_bytes(b"x")  # not a day file: never touched
    assert prune(tmp_path, 1, keep=["2026-12-14"]) == ["2026-12-13"]  # the day just ingested survives
    left = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*.*"))
    assert left == ["grid/baltic/2026-12-15-hourly-res6.parquet", "parquet/baltic-mlatonly/2026-12-15.parquet",
                    "parquet/baltic/2026-12-14.parquet", "parquet/baltic/2026-12-15.parquet", "reference/gpsjam.csv"]


def test_be_gentle_lowers_the_priority():
    show = ("import ctypes; k = ctypes.windll.kernel32; k.GetCurrentProcess.restype = ctypes.c_void_p; "
            "k.GetPriorityClass.argtypes = (ctypes.c_void_p,); print(k.GetPriorityClass(k.GetCurrentProcess()) == 0x4000)"
            if sys.platform == "win32" else "import os; print(os.nice(0) >= 10)")
    code = "from gnss_hunter.ingest import be_gentle; be_gentle(); " + show
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip() == "True"
