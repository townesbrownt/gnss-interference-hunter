"""Find per-aircraft GNSS interference events in a region-day Parquet file and label them.

Usage: uv run python -m gnss_hunter.detect data/parquet/baltic/2026-12-15.parquet

Each airborne point gets up to three flags:
  degraded  integrity collapsed: last nic <= 4 or last nac_p <= 4 (values carried forward up to FFILL_S)
  dropout   an ADS-B aircraft is placed by MLAT instead: transponder heard, own GNSS position missing
  jump      consecutive ADS-B positions imply a speed far above the reported ground speed
Flagged points of one aircraft less than MERGE_GAP_S apart form one event. Labels:
  spoofing  only jumps, and the aircraft still claimed good integrity (nic >= GOOD_NIC) during them
  jamming   only degraded / dropout points
  unknown   anything else (mixed signs, or jumps with low integrity); M4 refines these
Only aircraft that report nic >= GOOD_NIC at some point that day are eligible, so avionics
that never report integrity are not counted as affected.
Thresholds are first guesses from the 2026-12-15 Baltic data (docs/design-log.md); phase 2b measures them.
"""

import argparse
import json
from pathlib import Path

import duckdb
import pyarrow.parquet as pq

PARAMS = dict(
    FFILL_S=120,  # nic arrives every ~27 s (median), 90th pct 79 s
    LOW_NIC=4,  # nic <= 4 means containment radius >= 1 NM or unknown
    LOW_NACP=4,  # nac_p <= 4 means accuracy worse than 0.5 NM
    GOOD_NIC=7,
    JUMP_KM=5.0,  # ignore small position noise
    JUMP_DT_S=120,  # only compare points this close in time
    JUMP_FACTOR=2.0,  # implied speed > JUMP_FACTOR * gs + JUMP_MARGIN_KT
    JUMP_MARGIN_KT=200.0,
    MERGE_GAP_S=300,
    MIN_POINTS=2,  # jump events are exempt: a spoof shows only at its jump-out/jump-back points
    USE_DROPOUT=True,  # False counts only integrity collapse (for comparison with gpsjam.org)
)

CTES = """
with pts as (
    select *,
        last_value(nic ignore nulls) over w_ff as nic_ff,
        last_value(nac_p ignore nulls) over w_ff as nacp_ff
    from read_parquet($path)
    where icao in (select icao from read_parquet($path) group by 1 having max(nic) >= {GOOD_NIC})
    window w_ff as (partition by icao order by ts range between {FFILL_S} preceding and current row)
    -- 2% of (icao, ts) pairs repeat with differing fields; keep one so joins on (icao, ts) don't multiply rows
    qualify row_number() over (partition by icao, ts order by source, lat, lon) = 1
),
air as (select * from pts where on_ground is not true),
adsb as (
    select icao, ts,
        ts - lag(ts) over w as dt,
        2 * 6371 * asin(sqrt(
            pow(sin(radians(lat - lag(lat) over w) / 2), 2)
            + cos(radians(lat)) * cos(radians(lag(lat) over w))
              * pow(sin(radians(lon - lag(lon) over w) / 2), 2))) as km,
        greatest(gs, lag(gs) over w) as gs_max
    from air where source like 'adsb%'
    window w as (partition by icao order by ts)
),
flagged as (
    select a.*,
        coalesce(a.nic_ff <= {LOW_NIC} or a.nacp_ff <= {LOW_NACP}, false) and a.source like 'adsb%' as degraded,
        {USE_DROPOUT} and a.source = 'mlat' as dropout,
        coalesce(j.dt > 0 and j.dt <= {JUMP_DT_S} and j.km > {JUMP_KM}
            and j.km / (j.dt / 3600.0) / 1.852 > {JUMP_FACTOR} * coalesce(j.gs_max, 0) + {JUMP_MARGIN_KT}, false) as jump
    from air a left join adsb j using (icao, ts)
),
hits as (
    select *, case when ts - lag(ts) over (partition by icao order by ts) <= {MERGE_GAP_S} then 0 else 1 end as new_event
    from flagged where degraded or dropout or jump
),
numbered as (select *, sum(new_event) over (partition by icao order by ts) as event_no from hits)
"""

SQL = CTES + """
select
    icao, event_no,
    any_value(flight) filter (where flight is not null) as flight,
    min(ts) as start_ts, max(ts) as end_ts, max(ts) - min(ts) as duration_s,
    count(*) as n_points,
    count(*) filter (where degraded) as n_degraded,
    count(*) filter (where dropout) as n_dropout,
    count(*) filter (where jump) as n_jump,
    count(*) filter (where jump and nic_ff >= {GOOD_NIC}) as n_jump_good_nic,
    min(nic_ff) as min_nic,
    arg_min(lat, ts) as start_lat, arg_min(lon, ts) as start_lon,
    arg_max(lat, ts) as end_lat, arg_max(lon, ts) as end_lon,
    min(alt_baro) as min_alt, max(alt_baro) as max_alt,
    case
        when count(*) filter (where degraded or dropout) = 0
             and count(*) filter (where jump) = count(*) filter (where jump and nic_ff >= {GOOD_NIC})
            then 'spoofing'
        when count(*) filter (where jump) = 0 then 'jamming'
        else 'unknown'
    end as label
from numbered
group by icao, event_no
having count(*) >= {MIN_POINTS} or count(*) filter (where jump) > 0
order by start_ts
"""


def detect(parquet_path, **overrides):
    """Return the events table (pyarrow) for one region-day Parquet file."""
    params = {**PARAMS, **overrides}
    sql = SQL.format(**params)
    return duckdb.connect().sql(sql, params={"path": str(parquet_path)}).to_arrow_table()


POINTS_SQL = CTES + """
select a.icao, a.ts, a.lat, a.lon, a.alt_baro, n.event_no
from air a left join numbered n using (icao, ts)
"""


def points(parquet_path, **overrides):
    """Every airborne point of eligible aircraft, with the event_no it belongs to (null if unflagged)."""
    sql = POINTS_SQL.format(**{**PARAMS, **overrides})
    return duckdb.connect().sql(sql, params={"path": str(parquet_path)}).to_arrow_table()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("parquet", type=Path)
    a = ap.parse_args()
    events = detect(a.parquet)
    out = Path("data/events") / a.parquet.parent.name / a.parquet.name
    out.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(events, out)
    labels = events.column("label").to_pylist()
    print(json.dumps({"events": len(labels), "aircraft": len(set(events.column("icao").to_pylist())),
                      **{k: labels.count(k) for k in ("jamming", "spoofing", "unknown")}, "out": out.as_posix()}))


if __name__ == "__main__":
    main()
