"""Export a daily H3 grid for the public map, enforcing the publishing policy.

Usage: uv run python -m gnss_hunter.export data/grid/baltic/2026-12-15-daily-res6.parquet

Writes site/data/<region>/<day>.json ({"cells": {h3_cell: [n_aircraft, n_affected, n_jamming, n_spoofing]}}) and adds the day
to site/data/index.json. The browser draws the hexagons with h3-js, so only counts are stored.
Policy (docs/design-log.md): affected-area cells at resolution 6, at least 1 full day after the data day.
Cells seen by fewer than MIN_AIRCRAFT aircraft are left out: their share means little.
"""

import argparse
import datetime as dt
import json
from pathlib import Path

import h3
import pyarrow.parquet as pq

RES = 6
DELAY_DAYS = 1
MIN_AIRCRAFT = 3


def export(grid_path, site_dir="site", today=None):
    """Write the day's JSON and update the index. Returns the written path."""
    region, day = Path(grid_path).parent.name, Path(grid_path).name[:10]
    today = today or dt.datetime.now(dt.timezone.utc).date()
    if dt.date.fromisoformat(day) > today - dt.timedelta(days=DELAY_DAYS):
        raise ValueError(f"{day} is inside the {DELAY_DAYS}-day publishing delay")
    if not Path(grid_path).name.endswith(f"-daily-res{RES}.parquet"):
        raise ValueError(f"{grid_path} is not a daily res-{RES} grid")
    t = pq.read_table(grid_path)
    if "period" in t.column_names and {str(p) for p in t.column("period").to_pylist()} - {day}:
        raise ValueError(f"{grid_path} holds periods other than {day}")
    cells = {}
    keys = ("cell", "n_aircraft", "n_affected", "n_jamming", "n_spoofing")
    for c, n, *counts in zip(*(t.column(k).to_pylist() for k in keys)):
        if h3.get_resolution(c) != RES:
            raise ValueError(f"cell {c} is not resolution {RES}")
        if n >= MIN_AIRCRAFT:
            cells[c] = [n, *counts]
    out = Path(site_dir) / "data" / region / f"{day}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"region": region, "day": day, "res": RES, "cells": cells}, separators=(",", ":")), encoding="utf-8", newline="\n")
    index_path = Path(site_dir) / "data" / "index.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else []
    index = sorted({(d["region"], d["day"]) for d in index} | {(region, day)}, key=lambda x: (x[1], x[0]), reverse=True)
    index_path.write_text(json.dumps([{"region": r, "day": d} for r, d in index], indent=1), encoding="utf-8", newline="\n")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("grid", type=Path)
    ap.add_argument("--site", default="site")
    a = ap.parse_args()
    print(export(a.grid, a.site))


if __name__ == "__main__":
    main()
