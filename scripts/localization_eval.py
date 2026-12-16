"""Localization error and uncertainty calibration on synthetic jammers planted in real traffic.

For each trial: plant one random jammer in the cleaned real day (as in injection_eval.py),
run detect + corroborate, take the kept events' time span, fit both localizers, and compare
with the true position. Calibration: share of trials whose true position falls inside the 50%
and 95% ellipses, from the Jacobian covariance and from the aircraft bootstrap. A calibrated
ellipse contains the truth at its stated rate.

Usage: uv run python scripts/localization_eval.py data/parquet/baltic/2026-12-15.parquet [trials] [seed] [boot]
"""

import sys
import tempfile
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from gnss_hunter.aggregate import corroborate
from gnss_hunter.detect import detect, points
from gnss_hunter.ingest import REGIONS
from gnss_hunter.inject import Jammer, clean, inject
from gnss_hunter.localize import bootstrap, fit_horizon, fit_nls, mahalanobis2, prepare

day = sys.argv[1]
trials = int(sys.argv[2]) if len(sys.argv) > 2 else 30
rng = np.random.default_rng(int(sys.argv[3]) if len(sys.argv) > 3 else 0)
n_boot = int(sys.argv[4]) if len(sys.argv) > 4 else 30
lat0, lat1, lon0, lon1 = REGIONS["baltic"]
base = clean(pq.read_table(day))
t_start = base.column("ts").to_numpy().min()
tmp = Path(tempfile.mkdtemp()) / "trial.parquet"
CHI2 = {0.5: -2 * np.log(0.5), 0.95: -2 * np.log(0.05)}
results = {"nls": [], "horizon": []}

for k in range(1, trials + 1):
    on = t_start + rng.uniform(0, 18) * 3600
    j = Jammer(lat=rng.uniform(lat0 + 1, lat1 - 1), lon=rng.uniform(lon0 + 2, lon1 - 2),
               height_m=rng.uniform(5, 30), range_km=rng.uniform(100, 300), t_on=on, t_off=on + rng.uniform(2, 6) * 3600,
               edge_km=rng.uniform(0, 20))
    t, _ = inject(base, [j], seed=k)
    pq.write_table(t, tmp)
    ev = corroborate(detect(tmp))
    kept = ev.filter(ev.column("kept"))
    line = f"trial {k}: jammer {j.lat:.2f},{j.lon:.2f} range {j.range_km:.0f} km, {kept.num_rows} kept events"
    if kept.num_rows == 0:
        print(line + " -> nothing to fit")
        continue
    d = prepare(points(tmp), kept, min(kept.column("start_ts").to_pylist()), max(kept.column("end_ts").to_pylist()))
    for name, fit in (("nls", fit_nls), ("horizon", fit_horizon)):
        est = fit(d)
        if est is None:
            line += f" | {name}: no fit"
            continue
        # true position in the same local km frame
        tx = (j.lon - d.lon0) * 111.195 * d.coslat
        ty = (j.lat - d.lat0) * 111.195
        dx, dy = tx - est["x"], ty - est["y"]
        boot = bootstrap(fit, d, est, n=n_boot, seed=k)
        results[name].append((dx, dy, est["cov"], boot, est["rp_km"], j.range_km))
        line += f" | {name}: err {np.hypot(dx, dy):.0f} km, Rp {est['rp_km']:.0f}"
    print(line)



def coverage(rows, sys2):
    """Share of rows whose truth lies inside the 50% / 95% ellipse of cov + sys2 * I (km^2)."""
    out = {}
    for which in (2, 3):  # Jacobian, bootstrap
        m = np.array([mahalanobis2(r[0], r[1], r[which] + sys2 * np.eye(2)) for r in rows])
        m = m[np.isfinite(m)]
        out[which] = (np.mean(m < CHI2[0.5]), np.mean(m < CHI2[0.95]), len(m))
    return out


for name, r in results.items():
    if not r:
        continue
    e = np.array([np.hypot(x[0], x[1]) for x in r])
    print(f"\n{name}: {len(r)} fits")
    print(f"  position error km: median {np.median(e):.1f}, 90th pct {np.percentile(e, 90):.1f}")
    print(f"  range error km: median {np.median([abs(x[4] - x[5]) for x in r]):.1f}")
    for lab, c in (("Jacobian", coverage(r, 0)[2]), ("bootstrap", coverage(r, 0)[3])):
        print(f"  {lab} ellipse alone contains truth: 50% ellipse {c[0]:.2f}, 95% ellipse {c[1]:.2f} (n={c[2]})")
    # inflation: scale the bootstrap covariance by k^2 so that, on odd trials, the median squared
    # Mahalanobis distance equals the chi-square(2) median 2 ln 2; then test coverage on even trials
    train, test = r[1::2], r[0::2]
    m = np.array([mahalanobis2(x[0], x[1], x[3]) for x in train])
    k2 = float(np.nanmedian(m) / (2 * np.log(2)))
    c = coverage([(x[0], x[1], x[2], x[3] * k2) for x in test], 0)[3]
    print(f"  bootstrap x {np.sqrt(k2):.2f} (scale learned on {len(train)} trials), on {c[2]} held-out trials: "
          f"50% ellipse {c[0]:.2f}, 95% ellipse {c[1]:.2f}")
