"""Compare our daily affected-aircraft share with gpsjam.org's for the same day, on gpsjam's H3 res-4 grid.

gpsjam.org (https://gpsjam.org/faq/) publishes, per res-4 hex and day, counts of aircraft with good
and bad navigation accuracy, from ADS-B Exchange receivers: an independent receiver network and an
independent definition of "bad". Download its file first:
  curl -s --compressed -o data/reference/gpsjam-2026-12-15-h3_4.csv https://gpsjam.org/data/2026-12-15-h3_4.csv

Usage: uv run python scripts/compare_gpsjam.py data/parquet/baltic/2026-12-15.parquet data/reference/gpsjam-2026-12-15-h3_4.csv
"""

import sys

import duckdb
import h3
from pathlib import Path

import pyarrow as pa

from gnss_hunter.aggregate import corroborate, grid
from gnss_hunter.detect import detect, points
from gnss_hunter.ingest import REGIONS

MIN_AIRCRAFT = 10  # both sources must see at least this many aircraft in a hex

day_file, ref_file = sys.argv[1], sys.argv[2]
lat0, lat1, lon0, lon1 = REGIONS[Path(day_file).parent.name]  # region box; only hexes centred inside it
ref_sql = f"select * from read_csv('{ref_file}', header=true, columns={{'hex':'varchar','count_good_aircraft':'int','count_bad_aircraft':'int'}})"


def compare(use_dropout):
    events = corroborate(detect(day_file, USE_DROPOUT=use_dropout))
    daily, _ = grid(points(day_file, USE_DROPOUT=use_dropout), events.filter(events.column("kept")), res=4)
    inside = [c for c in daily.column("cell").to_pylist()
              if lat0 <= h3.cell_to_latlng(c)[0] <= lat1 and lon0 <= h3.cell_to_latlng(c)[1] <= lon1]
    con = duckdb.connect()
    con.register("ours", daily)
    con.register("inside", pa.table({"cell": inside}))
    con.execute(f"create view ref as {ref_sql}")
    con.execute(f"""create view j as
        select o.cell, o.n_affected::double / o.n_aircraft as ours,
               r.count_bad_aircraft::double / (r.count_good_aircraft + r.count_bad_aircraft) as theirs
        from ours o join ref r on o.cell = r.hex join inside using (cell)
        where o.n_aircraft >= {MIN_AIRCRAFT} and r.count_good_aircraft + r.count_bad_aircraft >= {MIN_AIRCRAFT}""")
    q = lambda s: con.execute(s).fetchall()
    print(f"== affected = {'integrity collapse or MLAT dropout' if use_dropout else 'integrity collapse only (closest to gpsjam)'}")
    print("hexes compared:", q("select count(*) from j")[0][0])
    print("Pearson r:", round(q("select corr(ours, theirs) from j")[0][0], 3))
    print("Spearman rho:", round(q("select corr(r1, r2) from (select rank() over (order by ours) r1, rank() over (order by theirs) r2 from j)")[0][0], 3))
    print("median share, ours vs gpsjam:", q("select round(median(ours), 3), round(median(theirs), 3) from j")[0])
    print("hexes >10% affected (ours, gpsjam, both):", q("select count(*) filter (where ours > 0.1), count(*) filter (where theirs > 0.1), count(*) filter (where ours > 0.1 and theirs > 0.1) from j")[0])
    print("top 8 hexes by gpsjam share (lat, lon, ours, gpsjam):")
    for cell, o, t in q("select cell, round(ours, 2), round(theirs, 2) from j order by theirs desc limit 8"):
        la, lo = h3.cell_to_latlng(cell)
        print(f"  {la:.1f}, {lo:.1f}: ours {o}, gpsjam {t}")


compare(True)
compare(False)
