"""Compare both paths from local Parquet to in-memory daily and hourly grids, without publishing."""

import argparse
import datetime as dt
from pathlib import Path
from statistics import median
from time import perf_counter

import h3
import pyarrow as pa

from gnss_hunter.aggregate import RES, corroborate, grid
from gnss_hunter.detect import connect, detect, events_and_points, mlat_file, points
from gnss_hunter.ingest import be_gentle, check_disk

# Previous string and per-period query path, with the same resource limits as the new implementation.
GRID = """
select cell, {period} as period,
    count(distinct icao) as n_aircraft,
    count(distinct icao) filter (where affected) as n_affected,
    count(distinct icao) filter (where label = 'jamming') as n_jamming,
    count(distinct icao) filter (where label = 'spoofing') as n_spoofing
from pts group by all order by all
"""


def reference_grid(pts, kept_events, res=RES, day=None):
    """Return (daily, hourly) per-cell aircraft counts, all affected and by label. pts: icao, ts, lat, lon, event_no.

    day (YYYY-MM-DD) drops points of other UTC dates: a trace can end at exactly 00:00:00 of the next day.
    """
    if day:
        t0 = dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp()
        ts = pts.column("ts").to_numpy()
        pts = pts.filter((ts >= t0) & (ts < t0 + 86400))
    cells = [h3.latlng_to_cell(la, lo, res) for la, lo in zip(pts.column("lat").to_pylist(), pts.column("lon").to_pylist())]
    with connect() as con:
        con.register("raw", pts.append_column("cell", pa.array(cells)))
        con.register("kept", kept_events.select(["icao", "event_no", "label"]))
        con.execute("""create view pts as select r.*, k.icao is not null as affected, k.label
                       from raw r left join kept k using (icao, event_no)""")
        daily = con.sql(GRID.format(period="cast(to_timestamp(ts) at time zone 'UTC' as date)")).to_arrow_table()
        hourly = con.sql(GRID.format(period="date_trunc('hour', to_timestamp(ts) at time zone 'UTC')")).to_arrow_table()
        return daily, hourly


def run(path, shared):
    ref = mlat_file(path)
    start = perf_counter()
    if shared:
        events, pts = events_and_points(path, ref)
    else:
        events, pts = detect(path, ref), points(path, ref)
    checked = corroborate(events)
    kept = checked.filter(checked["kept"])
    t = perf_counter()
    result = (grid if shared else reference_grid)(pts, kept, day=path.stem)
    end = perf_counter()
    return result, end - start, end - t


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parquet", type=Path)
    path = parser.parse_args().parquet
    be_gentle()
    check_disk(path.parent, 2)
    total, grids = [[], []], [[], []]
    for i in range(3):
        results = {}
        for k in ([1, 0] if i % 2 else [0, 1]):
            results[k], elapsed, cells = run(path, k)
            total[k].append(elapsed)
            grids[k].append(cells)
        for old, new in zip(results[0], results[1]):
            if not old.equals(new):
                raise RuntimeError("Grid mismatch in " + str([c for c in old.column_names if not old[c].equals(new[c])]))
        print("Verified daily and hourly rows:", *(len(t) for t in results[0]), flush=True)
    for name, runs in [("grid", grids), ("local Parquet to grids", total)]:
        old, new = map(median, runs)
        print(f"{name}: {old:.3f} -> {new:.3f} s ({old/new:.2f}x)")


if __name__ == "__main__":
    main()
