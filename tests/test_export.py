import datetime as dt
import json

import h3
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from gnss_hunter.export import _spots, export, export_sources


def grid(tmp_path, res=6):
    c1, c2 = h3.latlng_to_cell(55.0, 20.0, res), h3.latlng_to_cell(56.0, 21.0, res)
    f = tmp_path / "grid" / "baltic" / "2026-12-15-daily-res6.parquet"
    f.parent.mkdir(parents=True)
    pq.write_table(pa.table({"cell": [c1, c2], "n_aircraft": [10, 2], "n_affected": [4, 1], "n_jamming": [3, 1], "n_spoofing": [1, 0], "n_shared": [5, 0]}), f)
    return f, c1


def test_export_writes_cells_with_enough_aircraft_and_index(tmp_path):
    f, c1 = grid(tmp_path)
    out = export(f, tmp_path / "site", today=dt.date(2026, 12, 17))
    assert json.loads(out.read_text())["cells"] == {c1: [10, 4, 3, 1]}
    assert json.loads(out.read_text())["spots"] == [{"cell": c1, "aircraft": 5}]
    export(f, tmp_path / "site", today=dt.date(2026, 12, 17))  # re-export does not duplicate the index entry
    assert json.loads((tmp_path / "site/data/index.json").read_text()) == [
        {"region": "baltic", "day": "2026-12-15", "sources": False, "counts": [1, 1, 1, 1], "spots": 1}]


def test_nearby_shared_cells_are_one_spot():
    a, b, c, d = (h3.latlng_to_cell(lat, 36.0, 6) for lat in (31.7, 31.8, 33.0, 34.0))
    assert _spots({a: 38, b: 20, c: 6, d: 3}) == [{"cell": a, "aircraft": 38}, {"cell": c, "aircraft": 6}]


def test_export_refuses_days_inside_the_delay(tmp_path):
    f, _ = grid(tmp_path)
    with pytest.raises(ValueError, match="delay"):
        export(f, tmp_path / "site", today=dt.date(2026, 12, 15))


def test_export_refuses_finer_cells_than_the_policy(tmp_path):
    f, _ = grid(tmp_path, res=8)
    with pytest.raises(ValueError, match="resolution"):
        export(f, tmp_path / "site", today=dt.date(2026, 12, 17))


def test_export_refuses_hourly_grids(tmp_path):
    f, _ = grid(tmp_path)
    hourly = f.with_name("2026-12-15-hourly-res6.parquet")
    f.rename(hourly)
    with pytest.raises(ValueError, match="daily"):
        export(hourly, tmp_path / "site", today=dt.date(2026, 12, 17))


def test_sources_are_published_coarse_and_late(tmp_path):
    f, _ = grid(tmp_path)
    export(f, tmp_path / "site", today=dt.date(2026, 12, 22))
    src = tmp_path / "s.json"
    s = {"lat": 55.1234, "lon": 20.5678, "r95_km": 21.3, "windows": [0, 2], "n_aircraft": 40}
    src.write_text(json.dumps({"region": "baltic", "day": "2026-12-15", "sources": [s], "windows": [[s]]}))
    with pytest.raises(ValueError, match="7-day"):
        export_sources(src, tmp_path / "site", today=dt.date(2026, 12, 22))
    out = export_sources(src, tmp_path / "site", today=dt.date(2026, 12, 23))
    got = json.loads(out.read_text())["sources"]
    assert set(got[0]) == {"cell", "radius_km", "windows"}  # nothing more precise than the policy
    assert h3.get_resolution(got[0]["cell"]) == 5 and got[0]["radius_km"] in (25, 30, 35) and got[0]["windows"] == 2
    assert json.loads((tmp_path / "site/data/index.json").read_text())[0]["sources"] is True


def test_sources_only_for_validated_regions(tmp_path):
    src = tmp_path / "s.json"
    src.write_text(json.dumps({"region": "black_sea", "day": "2026-12-01", "sources": []}))
    with pytest.raises(ValueError, match="not validated"):
        export_sources(src, tmp_path / "site", today=dt.date(2026, 12, 22))
