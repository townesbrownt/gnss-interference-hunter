"""Find per-aircraft GNSS interference events in a region-day Parquet file and label them.

Usage: uv run python -m gnss_hunter.detect data/parquet/baltic/2026-12-15.parquet

Each airborne point gets up to four flags:
  degraded  integrity collapsed: last nic <= 4 or last nac_p <= 4 (values carried forward up to FFILL_S)
  dropout   an ADS-B aircraft is placed by MLAT instead: transponder heard, own GNSS position missing
  jump      consecutive fresh ADS-B positions imply a speed far above the reported ground speed
            (readsb's stale positions, flags & 1, are skipped: each false jump on 2026-12-15 started at one)
  mismatch  the reported position is over MLAT_KM from an independent MLAT fix (adsb.lol's mlatonly
            release) for at least MLAT_RUN of the MLAT_WIN matched points around it; needs mlat_path
Flagged points of one aircraft less than MERGE_GAP_S apart form one event. Labels:
  spoofing  a sustained MLAT mismatch while the aircraft still claimed good integrity (it trusts a false
            position), or, where no MLAT fix covers the event, a jump out and back (2+ jumps) with good
            integrity and nothing else.
            A mismatch at low integrity stays unknown: it can also be inertial drift after GNSS loss.
  jamming   only degraded / dropout points
  unknown   anything else (mixed signs, a single unconfirmed jump, jumps with low integrity)
Only aircraft that report nic >= GOOD_NIC at some point that day are eligible, so avionics
that never report integrity are not counted as affected.
Thresholds are first guesses from the 2026-12-15 Baltic data (docs/design-log.md); phase 2b measures them.
"""

import argparse
import json
from pathlib import Path

import duckdb
import pyarrow.parquet as pq

from gnss_hunter.ingest import default_workers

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
    MLAT_KM=10.0,  # ADS-B vs MLAT on 2026-12-15: median 0.58 km, 99th pct 2.7 km
    MLAT_DT_S=10,  # MLAT fix must be at most this old
    MLAT_WIN=5,
    MLAT_RUN=3,  # sustained: 3 of 5 neighbouring matched points disagree; lone MLAT outliers do not count
    MLAT_SPEED_TOL=0.5,  # an MLAT fix counts only if the MLAT track moves at least 50% of reported gs
    MLAT_BASE_S=(30, 120),
    MIN_SPOOF_S=60,  # MLAT-confirmed false positions must span this long (Tel Aviv MLAT glitches lasted 5-7 s)  # ...measured against the MLAT fix 30-120 s earlier (shorter is noise)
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
    from air where source like 'adsb%' and coalesce(flags & 1, 0) = 0
    window w as (partition by icao order by ts)
),
-- MLAT from a few receivers in a line can stick near one point (2026-12-15, Tel Aviv departures);
-- drop fixes whose own track is much slower than the reported gs, so a stuck solution cannot fake a spoof.
-- One-sided on purpose: a spoofer can hold the reported position (and gs) still while MLAT shows the
-- aircraft flying, and that must still count. Unknown gs keeps the fix.
mlat_raw as (select icao, ts, lat, lon from ({MLAT_SRC}) where coalesce(flags & 1, 0) = 0),
mlat as (
    select icao, ts, lat, lon, 2 * 6371 * asin(sqrt(
            pow(sin(radians(lat - lat0) / 2), 2)
            + cos(radians(lat)) * cos(radians(lat0)) * pow(sin(radians(lon - lon0) / 2), 2)))
        / ((ts - ts0) / 3600.0) / 1.852 as mlat_kt
    from (select *, first_value(lat) over w0 as lat0, first_value(lon) over w0 as lon0, first_value(ts) over w0 as ts0
          from mlat_raw
          window w0 as (partition by icao order by ts range between {MLAT_BASE_S[1]} preceding and {MLAT_BASE_S[0]} preceding))
    where ts0 is not null
),
matched as (
    select icao, ts, 2 * 6371 * asin(sqrt(
            pow(sin(radians(m_lat - lat) / 2), 2)
            + cos(radians(lat)) * cos(radians(m_lat)) * pow(sin(radians(m_lon - lon) / 2), 2))) as mlat_km
    from (
        select a.icao, a.ts, a.lat, a.lon, m.lat as m_lat, m.lon as m_lon, a.ts - m.ts as age, a.gs, m.mlat_kt
        from (select * from air where source like 'adsb%' and coalesce(flags & 1, 0) = 0) a
        asof join mlat m on a.icao = m.icao and a.ts >= m.ts
    ) where age <= {MLAT_DT_S} and coalesce(mlat_kt >= (1 - {MLAT_SPEED_TOL}) * gs, true)
),
mismatched as (
    select icao, ts, mlat_km, mlat_km > {MLAT_KM}
        and sum((mlat_km > {MLAT_KM})::int) over (partition by icao order by ts
            rows between {MLAT_WIN} // 2 preceding and {MLAT_WIN} // 2 following) >= {MLAT_RUN} as mismatch
    from matched
),
flagged as (
    select a.*,
        coalesce(a.nic_ff <= {LOW_NIC} or a.nacp_ff <= {LOW_NACP}, false) and a.source like 'adsb%' as degraded,
        {USE_DROPOUT} and a.source = 'mlat' as dropout,
        coalesce(j.dt > 0 and j.dt <= {JUMP_DT_S} and j.km > {JUMP_KM}
            and j.km / (j.dt / 3600.0) / 1.852 > {JUMP_FACTOR} * coalesce(j.gs_max, 0) + {JUMP_MARGIN_KT}, false) as jump,
        coalesce(mm.mismatch, false) as mismatch, mm.mlat_km
    from air a left join adsb j using (icao, ts) left join mismatched mm using (icao, ts)
),
hits as (
    select *, case when ts - lag(ts) over (partition by icao order by ts) <= {MERGE_GAP_S} then 0 else 1 end as new_event
    from flagged where degraded or dropout or jump or mismatch
),
numbered as (select *, sum(new_event) over (partition by icao order by ts) as event_no from hits)
"""

EVENTS = """
select
    icao, event_no,
    arg_min(flight, ts) as flight,  -- earliest non-null callsign, independent of join order
    min(ts) as start_ts, max(ts) as end_ts, max(ts) - min(ts) as duration_s,
    count(*) as n_points,
    count(*) filter (where degraded) as n_degraded,
    count(*) filter (where dropout) as n_dropout,
    count(*) filter (where jump) as n_jump,
    count(*) filter (where jump and nic_ff >= {GOOD_NIC}) as n_jump_good_nic,
    count(*) filter (where mismatch) as n_mlat_mismatch,
    count(*) filter (where mismatch and nic_ff >= {GOOD_NIC}) as n_mlat_mismatch_good_nic,
    max(mlat_km) filter (where mismatch) as max_mlat_km,
    min(nic_ff) as min_nic,
    arg_min(lat, ts) as start_lat, arg_min(lon, ts) as start_lon,
    arg_max(lat, ts) as end_lat, arg_max(lon, ts) as end_lon,
    min(alt_baro) as min_alt, max(alt_baro) as max_alt,
    case
        -- MLAT-confirmed false positions, sustained: a few seconds of disagreement is usually bad MLAT geometry
        when count(*) filter (where mismatch and nic_ff >= {GOOD_NIC}) >= {MLAT_RUN}
            and max(ts) filter (where mismatch and nic_ff >= {GOOD_NIC})
                - min(ts) filter (where mismatch and nic_ff >= {GOOD_NIC}) >= {MIN_SPOOF_S} then 'spoofing'
        -- jump rule only where MLAT could not check: an MLAT fix agreeing with the position overrules a jump
        when count(*) filter (where degraded or dropout) = 0 and count(*) filter (where jump) >= 2 and count(mlat_km) = 0
             and count(*) filter (where jump) = count(*) filter (where jump and nic_ff >= {GOOD_NIC})
            then 'spoofing'
        when count(*) filter (where jump or mismatch) = 0 then 'jamming'
        else 'unknown'
    end as label
from numbered
group by icao, event_no
having count(*) >= {MIN_POINTS} or count(*) filter (where jump) > 0
order by start_ts
"""


SQL = CTES + EVENTS

NO_MLAT = "select null::varchar as icao, null::double as ts, null::double as lat, null::double as lon, null::smallint as flags limit 0"


def _parameters(parquet_path, mlat_path, overrides):
    params = {**PARAMS, **overrides, "MLAT_SRC": "select * from read_parquet($mlat)" if mlat_path else NO_MLAT}
    args = {"path": str(parquet_path)} | ({"mlat": str(mlat_path)} if mlat_path else {})
    return params, args


def connect():
    """A private DuckDB connection with the local worker and memory limits."""
    return duckdb.connect(config={"threads": default_workers(), "memory_limit": "2GB"})


def _run(sql, parquet_path, mlat_path, overrides):
    params, args = _parameters(parquet_path, mlat_path, overrides)
    with connect() as con:
        return con.sql(sql.format(**params), params=args).to_arrow_table()


def mlat_file(parquet_path):
    """The matching mlatonly file (data/parquet/<region>-mlatonly/<day>.parquet), or None if not downloaded."""
    p = Path(parquet_path).resolve()
    m = p.parent.with_name(p.parent.name + "-mlatonly") / p.name
    return m if m.exists() else None


def detect(parquet_path, mlat_path=None, **overrides):
    """Return the events table (pyarrow) for one region-day Parquet file."""
    return _run(SQL, parquet_path, mlat_path, overrides)


POINTS_SQL = CTES + """
select a.icao, a.ts, a.lat, a.lon, a.alt_baro, n.event_no
from air a left join numbered n using (icao, ts)
"""


def points(parquet_path, mlat_path=None, **overrides):
    """Every airborne point of eligible aircraft, with the event_no it belongs to (null if unflagged)."""
    return _run(POINTS_SQL, parquet_path, mlat_path, overrides)


def events_and_points(parquet_path, mlat_path=None, **overrides):
    """Compute both outputs on one snapshot, keeping healthy aircraft in the denominator.

    Materialize only the columns needed downstream. No persistent cache or shared connection.
    Even hits too short for an event keep their number, just as in points().
    """
    params, args = _parameters(parquet_path, mlat_path, overrides)
    stage = "create temp table tagged as " + CTES + """
        select a.icao, a.ts, a.lat, a.lon, a.alt_baro, n.event_no, n.flight,
               n.degraded, n.dropout, n.jump, n.nic_ff, n.mismatch, n.mlat_km
        from air a left join numbered n using (icao, ts)
    """
    with connect() as con:
        con.execute(stage.format(**params), args)
        events = con.sql("with numbered as (select * from tagged where event_no is not null) "
                         + EVENTS.format(**params)).to_arrow_table()
        pts = con.sql("select icao, ts, lat, lon, alt_baro, event_no from tagged").to_arrow_table()
        return events, pts


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("parquet", type=Path)
    a = ap.parse_args()
    events = detect(a.parquet, mlat_file(a.parquet))
    out = Path("data/events") / a.parquet.parent.name / a.parquet.name
    out.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(events, out)
    labels = events.column("label").to_pylist()
    print(json.dumps({"events": len(labels), "aircraft": len(set(events.column("icao").to_pylist())),
                      **{k: labels.count(k) for k in ("jamming", "spoofing", "unknown")}, "out": out.as_posix()}))


if __name__ == "__main__":
    main()
