"""List the false positions that many aircraft claimed at once (the "shared" flag in detect.py) on real days.

Neighbouring shared cells less than an hour apart are one spot. Positions are the false ones the aircraft broadcast,
not where the aircraft or the spoofer were. Also counts how often 2, 3 and 4+ aircraft meet in one cell, which is
the evidence for SHARED_N.

Usage: uv run python scripts/shared_spots.py data/parquet/east_med/2026-12-15.parquet [more files] [--near LAT,LON]
"""

import sys

from gnss_hunter.detect import PARAMS, connect
from gnss_hunter.geo import ground_km

near = next((tuple(map(float, sys.argv[i + 1].split(","))) for i, a in enumerate(sys.argv) if a == "--near"), None)
S, (DLAT, DLON), N = PARAMS["SHARED_S"], PARAMS["SHARED_DEG"], PARAMS["SHARED_N"]
for path in [a for a in sys.argv[1:] if a.endswith(".parquet")]:
    with connect() as con:
        con.execute(f"""create temp table p as
            select icao, ts, lat, lon, alt_baro, gs, nic, floor(ts / {S}) as t, floor(lat / {DLAT}) as y, floor(lon / {DLON}) as x
            from read_parquet($path)
            where on_ground is not true and source like 'adsb%' and coalesce(flags & 1, 0) = 0
              and icao in (select icao from read_parquet($path) group by 1 having max(nic) >= {PARAMS['GOOD_NIC']})""", {"path": path})
        con.execute("create temp table g as select t, y, x, count(distinct icao) as n, max(alt_baro) - min(alt_baro) as spread from p group by all having n > 1")
        meets = dict(con.sql("select least(n, 4), count(*) from g group by 1 order by 1").fetchall())
        rows = con.sql(f"select icao, ts, lat, lon, alt_baro, gs, n from p join g using (t, y, x) where n >= {N} and spread > {PARAMS['SHARED_FT']} order by ts").fetchall()
    print(f"{path}: cells of {S} s with 2 aircraft {meets.get(2, 0)}, 3 aircraft {meets.get(3, 0)}, {N}+ aircraft {meets.get(4, 0)} (any height)")
    spots = []
    for r in rows:
        for s in spots:
            if r[1] - s[-1][1] < 3600 and ground_km(r[2], r[3], s[-1][2], s[-1][3]) < 5:
                s.append(r)
                break
        else:
            spots.append([r])
    for s in sorted(spots, key=lambda s: -len({r[0] for r in s})):
        icao, ts, lat, lon, alt, gs, n = zip(*s)
        mid = sorted(lat)[len(s) // 2], sorted(lon)[len(s) // 2]
        clock = lambda t: f"{int(t % 86400) // 3600:02d}:{int(t % 3600) // 60:02d}"
        alts = [a for a in alt if a is not None]
        speeds = sorted(v for v in gs if v is not None) or [float("nan")]
        print(f"  {len(set(icao))} aircraft (up to {max(n)} at once) near {mid[0]:.1f} N {mid[1]:.1f} E, {clock(ts[0])}-{clock(ts[-1])} UTC, "
              f"altitudes {min(alts):,}-{max(alts):,} ft, median ground speed {speeds[len(speeds) // 2]:.0f} kt"
              + (f", {ground_km(*mid, *near):.1f} km from {near[0]},{near[1]}" if near else ""))
