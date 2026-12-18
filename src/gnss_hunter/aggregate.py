"""Filter coverage artifacts from events and aggregate affected aircraft on an H3 grid.

Usage: uv run python -m gnss_hunter.aggregate data/parquet/baltic/2026-12-15.parquet

Artifact filter: real jamming hits every aircraft in range, so an event is kept only if at
least MIN_NEIGHBORS other aircraft have an event within NEIGHBOR_KM and NEIGHBOR_S of it.
An isolated event from one aircraft is more likely a coverage gap or an avionics glitch.
Likewise a spoofing label stands only if another aircraft nearby also has a spoofing event;
otherwise it becomes unknown.

Grid: for each H3 cell (resolution 6, about 36 km², per the publishing policy) and each day
and hour, the number of eligible airborne aircraft seen and how many were in a kept event there.
"""

import argparse
import datetime as dt
import json
from pathlib import Path

import duckdb
import h3
import pyarrow as pa
import pyarrow.parquet as pq

from gnss_hunter.detect import detect, mlat_file, points

FILTER = dict(MIN_NEIGHBORS=2, NEIGHBOR_KM=150.0, NEIGHBOR_S=900, MIN_SPOOF_NEIGHBORS=1)
RES = 6

HAVERSINE = """create or replace macro km(la1, lo1, la2, lo2) as
    2 * 6371 * asin(sqrt(pow(sin(radians(la2 - la1) / 2), 2)
        + cos(radians(la1)) * cos(radians(la2)) * pow(sin(radians(lo2 - lo1) / 2), 2)))"""

CORROBORATE = """
select * replace (
        -- a lone aircraft's spoofing evidence is more often an MLAT or decoding error (docs/validation.md)
        case when label = 'spoofing' and spoof_neighbors < {MIN_SPOOF_NEIGHBORS} then 'unknown' else label end as label),
    neighbors >= {MIN_NEIGHBORS} as kept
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
select cell, {period} as period,
    count(distinct icao) as n_aircraft,
    count(distinct icao) filter (where affected) as n_affected,
    count(distinct icao) filter (where label = 'jamming') as n_jamming,
    count(distinct icao) filter (where label = 'spoofing') as n_spoofing
from pts group by all order by all
"""


def corroborate(events, **overrides):
    """Add `neighbors` and `kept` columns to an events table."""
    con = duckdb.connect()
    con.execute(HAVERSINE)
    con.register("ev", events)
    return con.sql(CORROBORATE.format(**{**FILTER, **overrides})).to_arrow_table()


def grid(pts, kept_events, res=RES, day=None):
    """Return (daily, hourly) per-cell aircraft counts, all affected and by label. pts: icao, ts, lat, lon, event_no.

    day (YYYY-MM-DD) drops points of other UTC dates: a trace can end at exactly 00:00:00 of the next day.
    """
    if day:
        t0 = dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp()
        ts = pts.column("ts").to_numpy()
        pts = pts.filter((ts >= t0) & (ts < t0 + 86400))
    cells = [h3.latlng_to_cell(la, lo, res) for la, lo in zip(pts.column("lat").to_pylist(), pts.column("lon").to_pylist())]
    con = duckdb.connect()
    con.register("raw", pts.append_column("cell", pa.array(cells)))
    con.register("kept", kept_events.select(["icao", "event_no", "label"]))
    con.execute("""create view pts as select r.*, k.icao is not null as affected, k.label
                   from raw r left join kept k using (icao, event_no)""")
    daily = con.sql(GRID.format(period="cast(to_timestamp(ts) at time zone 'UTC' as date)")).to_arrow_table()
    hourly = con.sql(GRID.format(period="date_trunc('hour', to_timestamp(ts) at time zone 'UTC')")).to_arrow_table()
    return daily, hourly


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("parquet", type=Path)
    a = ap.parse_args()
    region, day = a.parquet.parent.name, a.parquet.stem
    mlat = mlat_file(a.parquet)
    events = corroborate(detect(a.parquet, mlat))
    kept = events.filter(events.column("kept"))
    daily, hourly = grid(points(a.parquet, mlat), kept, day=day)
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
