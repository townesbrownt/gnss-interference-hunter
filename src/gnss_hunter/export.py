"""Export a daily H3 grid, or a day's source estimates, for the public map, enforcing the publishing policy.

Usage: uv run python -m gnss_hunter.export data/grid/baltic/2026-12-15-daily-res6.parquet
       uv run python -m gnss_hunter.export data/sources/baltic/2026-12-08.json

Writes site/data/<region>/<day>.json ({"cells": {h3_cell: [n_aircraft, n_affected, n_jamming, n_spoofing]}}) and adds the day
to site/data/index.json. "spots" lists the cells where the most aircraft falsely claimed one shared position. The browser draws the hexagons with h3-js, so only counts are stored.
Policy (docs/design-log.md): affected-area cells at resolution 6, at least 1 full day after the data day.
Cells seen by fewer than MIN_AIRCRAFT aircraft are left out: their share means little.
Source estimates go to <day>-sources.json only as resolution-5 cells (about 250 km²) with a radius rounded
up to 5 km around the cell's centre, at least 7 full days after the data day. Exact positions never leave data/.
"""

import argparse
import datetime as dt
import json
import math
from pathlib import Path

import h3
import pyarrow.parquet as pq

from gnss_hunter.detect import PARAMS

RES = 6
DELAY_DAYS = 1
MIN_AIRCRAFT = 3
SPOT_KM = 25  # shared false positions closer than this are one spot
SOURCE_RES = 5
SOURCE_DELAY_DAYS = 7
SOURCE_REGIONS = ("baltic",)  # the only region that passes realistic tests (docs/validation.md)


def _check_delay(day, days, today):
    """Refuse a day until `days` full days have passed since it ended (UTC)."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    if dt.date.fromisoformat(day) > today - dt.timedelta(days=days + 1):
        raise ValueError(f"{day} is inside the {days}-day publishing delay")


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _spots(shared):
    """[{cell, aircraft}], most aircraft first, from {cell: aircraft that claimed a shared spot in it}."""
    out = []
    for cell, n in sorted(shared.items(), key=lambda x: (-x[1], x[0])):
        here = h3.cell_to_latlng(cell)
        if n >= PARAMS["SHARED_N"] and all(h3.great_circle_distance(here, h3.cell_to_latlng(s["cell"])) > SPOT_KM for s in out):
            out.append({"cell": cell, "aircraft": n})
    return out


def _counts(path):
    """[published cells, cells with any affected / jammed / spoofed aircraft] of one exported day, for the day strip."""
    cells = _load(path)["cells"].values()
    return [len(cells), *(sum(c[k] > 0 for c in cells) for k in (1, 2, 3))]


def _write(site_dir, region, name, data):
    """Write one data file and rebuild index.json from the files present."""
    root = Path(site_dir) / "data"
    out = root / region / name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8", newline="\n")
    days = [f for f in root.glob("*/*.json") if not f.stem.endswith("-sources")]
    index = [{"region": f.parent.name, "day": f.stem, "sources": f.with_name(f"{f.stem}-sources.json").exists(), "counts": _counts(f), "spots": len(_load(f).get("spots", []))}
             for f in sorted(days, key=lambda f: (f.stem, f.parent.name), reverse=True)]
    (root / "index.json").write_text(json.dumps(index, separators=(",", ":")).replace("},", "},\n") + "\n", encoding="utf-8", newline="\n")
    return out


def export_sources(path, site_dir="site", today=None):
    """Publish a day's sources (sources.py output) coarsened to the policy. Returns the written path."""
    src = json.loads(Path(path).read_text(encoding="utf-8"))
    if src["region"] not in SOURCE_REGIONS:
        raise ValueError(f"source estimates are not validated for {src['region']}")
    _check_delay(src["day"], SOURCE_DELAY_DAYS, today)
    out = []
    for s in src["sources"]:
        cell = h3.latlng_to_cell(s["lat"], s["lon"], SOURCE_RES)
        shift = h3.great_circle_distance((s["lat"], s["lon"]), h3.cell_to_latlng(cell), unit="km")
        out.append({"cell": cell, "radius_km": 5 * math.ceil((s["r95_km"] + shift) / 5), "windows": len(s["windows"])})
    return _write(site_dir, src["region"], f"{src['day']}-sources.json", {"res": SOURCE_RES, "sources": out})


def export(grid_path, site_dir="site", today=None):
    """Write the day's JSON and update the index. Returns the written path."""
    region, day = Path(grid_path).parent.name, Path(grid_path).name[:10]
    _check_delay(day, DELAY_DAYS, today)
    if not Path(grid_path).name.endswith(f"-daily-res{RES}.parquet"):
        raise ValueError(f"{grid_path} is not a daily res-{RES} grid")
    t = pq.read_table(grid_path)
    if "period" in t.column_names and {str(p) for p in t.column("period").to_pylist()} - {day}:
        raise ValueError(f"{grid_path} holds periods other than {day}")
    cells = {}
    keys = ("cell", "n_aircraft", "n_affected", "n_jamming", "n_spoofing")
    shared = t.column("n_shared").to_pylist()
    for c, n, *counts in zip(*(t.column(k).to_pylist() for k in keys)):
        if h3.get_resolution(c) != RES:
            raise ValueError(f"cell {c} is not resolution {RES}")
        if n >= MIN_AIRCRAFT:
            cells[c] = [n, *counts]
    return _write(site_dir, region, f"{day}.json", {"region": region, "day": day, "res": RES, "cells": cells,
                                                    "spots": _spots(dict(zip(t.column("cell").to_pylist(), shared)))})


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", type=Path, help="daily grid (.parquet) or source estimates (.json)")
    ap.add_argument("--site", default="site")
    a = ap.parse_args()
    print((export_sources if a.file.suffix == ".json" else export)(a.file, a.site))


if __name__ == "__main__":
    main()
