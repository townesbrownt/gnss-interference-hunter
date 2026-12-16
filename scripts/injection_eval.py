"""Measure the detector on synthetic jammers planted in real traffic (known truth).

Cleans the real region-day (gnss_hunter.inject.clean), then for each trial plants one random
jammer, runs detect + corroborate, and scores per aircraft: truth = aircraft with >= 2 jammed
points, detected = aircraft with a kept event. Trial 0 plants nothing (false-alarm baseline).

Usage: uv run python scripts/injection_eval.py data/parquet/baltic/2026-12-15.parquet [trials] [seed]
"""

import sys
import tempfile
from collections import Counter
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from gnss_hunter.aggregate import corroborate
from gnss_hunter.detect import detect
from gnss_hunter.ingest import REGIONS
from gnss_hunter.inject import Jammer, clean, inject

day = sys.argv[1]
trials = int(sys.argv[2]) if len(sys.argv) > 2 else 20
rng = np.random.default_rng(int(sys.argv[3]) if len(sys.argv) > 3 else 0)
lat0, lat1, lon0, lon1 = REGIONS["baltic"]
base = clean(pq.read_table(day))
t_start = base.column("ts").to_numpy().min()
tmp = Path(tempfile.mkdtemp()) / "trial.parquet"


def run(jammers, seed):
    t, jammed = inject(base, jammers, seed=seed)
    counts = Counter(a for a, j in zip(t.column("icao").to_pylist(), jammed) if j)
    truth = {a for a, n in counts.items() if n >= 2}
    pq.write_table(t, tmp)
    ev = corroborate(detect(tmp))
    det = {r["icao"] for r in ev.to_pylist() if r["kept"]}
    return truth, det


truth, det = run([], 0)
print(f"no jammer: {len(det)} aircraft flagged (false alarms after cleaning)")
rows = []
for k in range(1, trials + 1):
    on = t_start + rng.uniform(0, 18) * 3600
    j = Jammer(lat=rng.uniform(lat0 + 1, lat1 - 1), lon=rng.uniform(lon0 + 2, lon1 - 2),
               height_m=rng.uniform(5, 30), range_km=rng.uniform(100, 300), t_on=on, t_off=on + rng.uniform(2, 6) * 3600)
    truth, det = run([j], k)
    hit = len(truth & det)
    rows.append((len(truth), len(det), hit))
    print(f"trial {k}: jammer {j.lat:.2f},{j.lon:.2f} range {j.range_km:.0f} km {(j.t_off - j.t_on) / 3600:.1f} h | "
          f"truth {len(truth)}, detected {len(det)}, both {hit}")
T, D, H = (sum(r[i] for r in rows) for i in range(3))
print(f"pooled over {trials} trials: recall {H / T:.3f}, precision {H / D:.3f} (truth {T}, detected {D})")
