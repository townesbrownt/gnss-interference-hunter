import datetime as dt
import json

import h3
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from gnss_hunter.export import export


def grid(tmp_path, res=6):
    c1, c2 = h3.latlng_to_cell(55.0, 20.0, res), h3.latlng_to_cell(56.0, 21.0, res)
    f = tmp_path / "grid" / "baltic" / "2026-12-15-daily-res6.parquet"
    f.parent.mkdir(parents=True)
    pq.write_table(pa.table({"cell": [c1, c2], "n_aircraft": [10, 2], "n_affected": [4, 1], "n_jamming": [3, 1], "n_spoofing": [1, 0]}), f)
    return f, c1


def test_export_writes_cells_with_enough_aircraft_and_index(tmp_path):
    f, c1 = grid(tmp_path)
    out = export(f, tmp_path / "site", today=dt.date(2026, 12, 17))
    assert json.loads(out.read_text())["cells"] == {c1: [10, 4, 3, 1]}
    export(f, tmp_path / "site", today=dt.date(2026, 12, 17))  # re-export does not duplicate the index entry
    assert json.loads((tmp_path / "site/data/index.json").read_text()) == [{"region": "baltic", "day": "2026-12-15"}]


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
