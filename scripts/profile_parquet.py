"""Print the summary numbers quoted in docs/schema.md for one region-day Parquet file.

Usage: uv run python scripts/profile_parquet.py data/parquet/baltic/2026-12-15.parquet
"""

import sys

import duckdb

f = sys.argv[1]
queries = {
    "points, aircraft, first UTC, last UTC": "select count(*), count(distinct icao), to_timestamp(min(ts)) at time zone 'UTC', to_timestamp(max(ts)) at time zone 'UTC' from t",
    "share of points with nic / nac_p / rc missing": "select round(avg((nic is null)::int),3), round(avg((nac_p is null)::int),3), round(avg((rc is null)::int),3) from t",
    "share of points on ground": "select round(avg(on_ground::int),3) from t",
    "points by position source": "select source, count(*) from t group by 1 order by 2 desc",
    "points by nic (non-null)": "select nic, count(*) from t where nic is not null group by 1 order by 1",
    "airborne ADS-B aircraft with any nic <= 4": "select count(distinct icao) from t where nic <= 4 and source like 'adsb%' and not on_ground",
}
con = duckdb.connect()
con.execute(f"create view t as select * from read_parquet('{f}')")
for name, sql in queries.items():
    print(f"{name}: {con.execute(sql).fetchall()}")
