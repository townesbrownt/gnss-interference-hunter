"""Measure spoofing detection on synthetic spoofers in real traffic, and count spoofing labels on the real day.

Synthetic: clean the real day (inject.clean), shift the positions of aircraft near a random spoofer by a
random offset with integrity unchanged (inject.spoof), and give the detector synthetic MLAT fixes at the
true positions. Per aircraft: truth = >= 3 spoofed points; detected = a spoofing-labelled event after
corroborate(). Trial 0 has no spoofer (false-alarm baseline with synthetic MLAT noise).
Real: run detect + corroborate with the real mlatonly file and print every spoofing candidate.

Usage: uv run python scripts/spoofing_eval.py data/parquet/baltic/2026-12-15.parquet [trials] [seed]
"""

import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from gnss_hunter.aggregate import region_day
from gnss_hunter.detect import mlat_file
from gnss_hunter.ingest import REGIONS, be_gentle
from gnss_hunter.inject import Spoofer, clean, spoof
from trials import aircraft_hit, pooled, run_table

be_gentle()
day = sys.argv[1]
trials = int(sys.argv[2]) if len(sys.argv) > 2 else 10
rng = np.random.default_rng(int(sys.argv[3]) if len(sys.argv) > 3 else 0)
lat0, lat1, lon0, lon1 = REGIONS[Path(day).parent.name]
base = clean(pq.read_table(day))
t_start = base.column("ts").to_numpy().min()


def run(spoofers, seed):
    t, hit, mlat = spoof(base, spoofers, seed=seed)
    ev = run_table(t, mlat)[0].to_pylist()
    det = {e["icao"] for e in ev if e["label"] == "spoofing"}
    return aircraft_hit(t, hit, 3), det, Counter(e["label"] for e in ev)


truth, det, labels = run([], 0)
print(f"no spoofer: {len(det)} aircraft labelled spoofing; labels {dict(labels)}")
rows = []
for k in range(1, trials + 1):
    on = t_start + rng.uniform(0, 18) * 3600
    s = Spoofer(lat=rng.uniform(lat0 + 1, lat1 - 1), lon=rng.uniform(lon0 + 2, lon1 - 2), range_km=rng.uniform(100, 250),
                t_on=on, t_off=on + rng.uniform(1, 4) * 3600, offset_km=rng.uniform(20, 150), bearing_deg=rng.uniform(0, 360))
    truth, det, labels = run([s], k)
    rows.append((len(truth), len(det), len(truth & det)))
    print(f"trial {k}: spoofer {s.lat:.2f},{s.lon:.2f} range {s.range_km:.0f} km offset {s.offset_km:.0f} km | "
          f"truth {len(truth)}, detected {len(det)}, both {len(truth & det)}")
print(pooled(rows, trials))

mlat = mlat_file(day)
if mlat:
    ev = region_day(day, mlat)[0]
    rows = [e for e in ev.to_pylist() if e["n_mlat_mismatch_good_nic"] or e["n_jump"]]
    print(f"\nreal day with real MLAT: labels {dict(Counter(ev.column('label').to_pylist()))}")
    print("events with good-integrity MLAT mismatch or jumps (icao, flight, label, mismatch good-nic, max km, jumps, spoof neighbours):")
    for e in sorted(rows, key=lambda e: -e["n_mlat_mismatch_good_nic"]):
        km = f"{e['max_mlat_km']:.0f}" if e["max_mlat_km"] is not None else "-"
        print(f"  {e['icao']} {e['flight']} {e['label']} {e['n_mlat_mismatch_good_nic']} {km} {e['n_jump']} {e['spoof_neighbors']}")
