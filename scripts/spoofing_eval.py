"""Measure spoofing detection on synthetic spoofers in real traffic, and count spoofing labels on the real day.

Synthetic: clean the real day (inject.clean), falsify the positions of aircraft near a random spoofer with
integrity unchanged (inject.spoof), and run the detector with and without synthetic MLAT fixes at the true
positions. Three kinds: a fixed offset (step), an offset that grows over 10-60 minutes (slow drift), and every
aircraft sent to one spot (one shared target). Per aircraft: truth = >= 3 spoofed points; detected = a spoofing-labelled event after
corroborate(). The first runs have no spoofer (false-alarm baseline with synthetic MLAT noise).
Real: run detect + corroborate with the real mlatonly file and print every spoofing candidate.

Usage: uv run python scripts/spoofing_eval.py data/parquet/baltic/2026-12-15.parquet [trials] [seed]
"""

import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from gnss_hunter.aggregate import region_day
from gnss_hunter.detect import PARAMS, mlat_file
from gnss_hunter.geo import ground_km
from gnss_hunter.ingest import REGIONS, be_gentle
from gnss_hunter.inject import Spoofer, clean, spoof
from trials import aircraft_hit, pooled, run_table

be_gentle()
day = sys.argv[1]
trials = int(sys.argv[2]) if len(sys.argv) > 2 else 10
rng = np.random.default_rng(int(sys.argv[3]) if len(sys.argv) > 3 else 0)
lat0, lat1, lon0, lon1 = REGIONS[Path(day).parent.name]
base = clean(pq.read_table(day))
times, icao = base.column("ts").to_numpy(), np.array(base.column("icao").to_pylist())
t_start = times.min()
why = Counter()  # why slow drift goes unnoticed


def run(spoofers, seed, with_mlat=True):
    t, hit, mlat = spoof(base, spoofers, seed=seed)
    ev = run_table(t, mlat if with_mlat else None)[0].to_pylist()
    det = {e["icao"] for e in ev if e["label"] == "spoofing"}
    truth = aircraft_hit(t, hit, 3)
    if with_mlat and any(s.drift_s for s in spoofers):
        km = ground_km(*(x.column(k).to_numpy() for x in (base, t) for k in ("lat", "lon")))
        for a in truth - det:
            ts = times[hit & (icao == a) & (km > PARAMS["MLAT_KM"])]
            why["never far enough" if not len(ts) else "too briefly" if np.ptp(ts) < PARAMS["MIN_SPOOF_S"] else "other"] += 1
    return truth, det, Counter(e["label"] for e in ev)


def step():
    on = t_start + rng.uniform(0, 18) * 3600
    return Spoofer(lat=rng.uniform(lat0 + 1, lat1 - 1), lon=rng.uniform(lon0 + 2, lon1 - 2), range_km=rng.uniform(100, 250),
                   t_on=on, t_off=on + rng.uniform(1, 4) * 3600, offset_km=rng.uniform(20, 150), bearing_deg=rng.uniform(0, 360))


def drift():
    return replace(step(), drift_s=rng.uniform(600, 3600))


def target():
    s = step()
    return replace(s, target=(rng.uniform(lat0 + 1, lat1 - 1), rng.uniform(lon0 + 2, lon1 - 2)))


for with_mlat in (True, False):
    truth, det, labels = run([], 0, with_mlat)
    print(f"no spoofer, {'with' if with_mlat else 'without'} MLAT: {len(det)} aircraft labelled spoofing; labels {dict(labels)}")
for name, make in (("step", step), ("slow drift", drift), ("one shared target", target)):
    rows = {True: [], False: []}
    for k in range(1, trials + 1):
        s = make()
        for with_mlat in rows:
            truth, det, labels = run([s], k, with_mlat)
            rows[with_mlat].append((len(truth), len(det), len(truth & det)))
        print(f"{name} {k}: range {s.range_km:.0f} km | truth {len(truth)}, detected with MLAT {rows[True][-1][1]}, without {rows[False][-1][1]}", flush=True)
    for with_mlat, r in rows.items():
        print(f"{name}, {'with' if with_mlat else 'without'} MLAT, {pooled(r, trials)}")
print(f"slow drift missed with MLAT: {why['never far enough']} never {PARAMS['MLAT_KM']:.0f} km from their true position, "
      f"{why['too briefly']} for under {PARAMS['MIN_SPOOF_S']} s, {why['other']} other")

mlat = mlat_file(day)
if mlat:
    ev = region_day(day, mlat)[0]
    rows = [e for e in ev.to_pylist() if e["n_mlat_mismatch_good_nic"] or e["n_jump"]]
    print(f"\nreal day with real MLAT: labels {dict(Counter(ev.column('label').to_pylist()))}")
    print("events with good-integrity MLAT mismatch or jumps (icao, flight, label, mismatch good-nic, max km, jumps, spoof neighbours):")
    for e in sorted(rows, key=lambda e: -e["n_mlat_mismatch_good_nic"]):
        km = f"{e['max_mlat_km']:.0f}" if e["max_mlat_km"] is not None else "-"
        print(f"  {e['icao']} {e['flight']} {e['label']} {e['n_mlat_mismatch_good_nic']} {km} {e['n_jump']} {e['spoof_neighbors']}")
