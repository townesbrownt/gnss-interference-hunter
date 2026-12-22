"""Filter coverage artifacts from events and aggregate affected aircraft on an H3 grid.

Usage: uv run python -m gnss_hunter.aggregate data/parquet/baltic/2026-12-15.parquet

Artifact filter: real jamming hits every aircraft in range, so an event is kept only if at
least MIN_NEIGHBORS other aircraft have an event within NEIGHBOR_KM and NEIGHBOR_S of it.
An isolated event from one aircraft is more likely a coverage gap or an avionics glitch.
Likewise a spoofing label stands only if another aircraft nearby also has a spoofing event;
otherwise it becomes unknown. Aircraft reporting one shared spot already corroborate each other.

Grid: for each H3 cell (resolution 6, about 36 km², per the publishing policy) and each day
and hour, the number of eligible airborne aircraft seen and how many were in a kept event there.
"""

import argparse
import datetime as dt
import json
from itertools import repeat
from pathlib import Path

import h3.api.basic_int as h3
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from gnss_hunter.detect import PARAMS, connect, events_and_points, mlat_file
from gnss_hunter.ingest import be_gentle

FILTER = dict(MIN_NEIGHBORS=2, NEIGHBOR_KM=150.0, NEIGHBOR_S=900, MIN_SPOOF_NEIGHBORS=1)
RES = 6

CORROBORATE = """
select * replace (
        -- a lone aircraft's spoofing evidence is more often an MLAT or decoding error (docs/validation.md)
        case when label = 'spoofing' and n_shared < {SHARED_RUN} and spoof_neighbors < {MIN_SPOOF_NEIGHBORS} then 'unknown' else label end as label),
    neighbors >= {MIN_NEIGHBORS} or n_shared >= {SHARED_RUN} as kept
from (
    select e.*, coalesce(n.neighbors, 0) as neighbors, coalesce(n.spoof_neighbors, 0) as spoof_neighbors
    from ev e left join (
        select e.icao, e.event_no, count(distinct o.icao) as neighbors,
            count(distinct o.icao) filter (where o.label = 'spoofing') as spoof_neighbors
        from ev e join ev o
          on o.icao <> e.icao
         and o.start_ts <= e.end_ts + {NEIGHBOR_S} and o.end_ts >= e.start_ts - {NEIGHBOR_S}
         and least(km(e.start_lat, e.start_lon, o.start_lat, o.start_lon),
                   km(e.start_lat, e.start_lon, o.end_lat, o.end_lon),
                   km(e.end_lat, e.end_lon, o.start_lat, o.start_lon),
                   km(e.end_lat, e.end_lon, o.end_lat, o.end_lon)) <= {NEIGHBOR_KM}
        group by 1, 2
    ) n using (icao, event_no)
)
order by start_ts
"""

GRID = """
select lower(hex(cell)) as cell, {period} as period,
    count({distinct}icao) as n_aircraft,
    count({distinct}icao) filter (where affected) as n_affected,
    count({distinct}icao) filter (where jam) as n_jamming,
    count({distinct}icao) filter (where spoof) as n_spoofing,
    count({distinct}icao) filter (where shared) as n_shared
from visits group by cell, {period} order by all
"""


def corroborate(events, **overrides):
    """Add `neighbors` and `kept` columns to an events table."""
    with connect() as con:
        con.register("ev", events)
        return con.sql(CORROBORATE.format(**{**PARAMS, **FILTER, **overrides})).to_arrow_table()


def region_day(parquet_path, mlat_path=None, **overrides):
    """(events, kept events, points) of one region-day file: detection plus the artifact filter."""
    raw, pts = events_and_points(parquet_path, mlat_path, **overrides)
    events = corroborate(raw)
    return events, events.filter(events.column("kept")), pts


def grid(pts, kept_events, res=RES, day=None):
    """Return (daily, hourly) per-cell aircraft counts, all affected by label, and claiming a shared spot. pts: from region_day.

    day (YYYY-MM-DD) drops points of other UTC dates: a trace can end at exactly 00:00:00 of the next day.
    """
    if day:
        t0 = dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp()
        ts = pts.column("ts").to_numpy()
        pts = pts.filter((ts >= t0) & (ts < t0 + 86400))
    # Preserve full input precision. Only format a cell as an H3 string after grouping.
    coords = map(h3.latlng_to_cell, pts["lat"].to_numpy(), pts["lon"].to_numpy(), repeat(res))
    cells = np.fromiter(coords, dtype=np.uint64, count=len(pts))
    with connect() as con:
        raw = pts.select(["icao", "ts", "event_no", "shared"]).append_column("cell", pa.array(cells))
        con.register("raw", raw)
        con.register("kept", kept_events.select(["icao", "event_no", "label"]))
        # One row per aircraft, cell and UTC hour. Keep independent event flags. A flight can
        # contribute to both labels, an unknown event only affects the overall count.
        con.execute("""create temp table visits as
                       select r.cell, r.icao, date_trunc('hour', to_timestamp(r.ts) at time zone 'UTC') as hour,
                              bool_or(k.icao is not null) as affected, bool_or(k.label = 'jamming') as jam,
                              bool_or(k.label = 'spoofing') as spoof,
                              bool_or(k.label = 'spoofing' and r.shared) as shared
                       from raw r left join kept k using (icao, event_no)
                       group by all""")
        daily = con.sql(GRID.format(period="cast(hour as date)", distinct="distinct ")).to_arrow_table()
        hourly = con.sql(GRID.format(period="hour", distinct="")).to_arrow_table()
        return daily, hourly


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("parquet", type=Path)
    a = ap.parse_args()
    be_gentle()
    region, day = a.parquet.parent.name, a.parquet.stem
    events, kept, pts = region_day(a.parquet, mlat_file(a.parquet))
    daily, hourly = grid(pts, kept, day=day)
    out = Path("data/grid") / region
    out.mkdir(parents=True, exist_ok=True)
    (Path("data/events") / region).mkdir(parents=True, exist_ok=True)
    pq.write_table(events, Path("data/events") / region / f"{day}.parquet", compression="zstd")
    pq.write_table(daily, out / f"{day}-daily-res{RES}.parquet", compression="zstd")
    pq.write_table(hourly, out / f"{day}-hourly-res{RES}.parquet", compression="zstd")
    print(json.dumps({"events": events.num_rows, "kept": kept.num_rows, "cells": daily.num_rows,
                      "cells_with_affected": sum(n > 0 for n in daily.column("n_affected").to_pylist())}))


if __name__ == "__main__":
    main()
