"""Print the event breakdown quoted in CHANGELOG.md for one events Parquet file.

Run after gnss_hunter.aggregate to include the artifact-filter numbers.

Usage: uv run python scripts/profile_events.py data/events/baltic/2026-12-15.parquet
"""

import sys

import duckdb

con = duckdb.connect()
con.execute(f"create view e as select * from read_parquet('{sys.argv[1]}')")
queries = {
    "events, aircraft": "select count(*), count(distinct icao) from e",
    "by label": "select label, count(*) from e group by 1 order by 2 desc",
    "by signs (degraded, dropout, jump), label, count, median duration s":
        "select n_degraded > 0, n_dropout > 0, n_jump > 0, label, count(*), round(median(duration_s)) from e group by all order by 5 desc",
    "top 1-degree cells by start of degraded events":
        "select round(start_lat), round(start_lon), count(*) from e where n_degraded > 0 group by 1, 2 order by 3 desc limit 6",
}
if "kept" in [d[0] for d in con.execute("select * from e limit 0").description]:
    queries["artifact filter: signs, events, dropped"] = (
        "select n_degraded > 0, n_dropout > 0, n_jump > 0, count(*), count(*) filter (where not kept) from e group by all order by 4 desc")
    queries["kept events, aircraft"] = "select count(*), count(distinct icao) from e where kept"
for name, sql in queries.items():
    print(f"{name}: {con.execute(sql).fetchall()}")
