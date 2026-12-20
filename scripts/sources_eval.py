"""How well does sources.py find several jammers at once? Synthetic days with known truth.

Each trial plants 0-3 random jammers (on for 6-24 h, range 100-450 km, soft edge 10-40 km, up to 1 degree
outside the region) in one region's cleaned real traffic, then runs detect, corroborate and day_sources as
on a real day. Two things make it realistic:
- an aircraft that loses GPS stays visible only where MLAT really works: injected dropouts are deleted in
  0.5-degree cells that had no MLAT that day, and partly in the others (see mask_dropouts)
- trials without a jammer get faulty avionics instead: 5% of aircraft report bad integrity all day

- findable: a jammer inside the region, on for at least 2 whole windows with at least MIN_AIRCRAFT aircraft in range
- recall: findable jammers paired one-to-one with a reported source within 50 km
- false source: a reported source more than 50 km from every jammer
- extra: a second source reported for a jammer that already has one
- plain: the same days without sources.refine (mean of the windows, radius times 2.6: the method until 2026-12-18)
- coverage: share of ALL reported sources with a jammer inside the reported r95 radius

Usage: uv run python scripts/sources_eval.py 2026-12-15 [trials] [seed] [region ...]
       uv run python scripts/sources_eval.py 2026-12-10 30 4 baltic 59.3,61,28.5,32
With an area (lat0,lat1,lon0,lon1), every trial gets an all-day jammer inside it plus 0-2 random ones, and the
sources reported within 1 degree of the area are also scored on their own, against the nearest jammer of any kind: can a source in this corner be trusted?
"""

import datetime as dt
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from scipy.optimize import linear_sum_assignment

from gnss_hunter import sources
from gnss_hunter.aggregate import corroborate
from gnss_hunter.detect import detect, mlat_file, points
from gnss_hunter.ingest import REGIONS, be_gentle, default_workers
from gnss_hunter.inject import Jammer, clean, ground_km, inject

MATCH_KM = 50


def mask_dropouts(t, path, rng):
    """Remove injected MLAT points where no MLAT was received that day, and some where it was.

    sources.refine assumes every jammed aircraft stays visible in a covered cell. Here each covered cell shows
    only a random 30-100% of them, so the test does not simply repeat the model's own assumption.
    """
    share = {c: rng.uniform(0.3, 1) for c in sorted(sources.mlat_cover(path, mlat_file(path)))}
    luck = {}
    keep = []
    for s, c, a in zip(t.column("source").to_pylist(), sources.cells(t.column("lat"), t.column("lon")), t.column("icao").to_pylist()):
        keep.append(s != "mlat" or luck.setdefault((a, c), rng.random()) < share.get(c, 0))
    return t.filter(pa.array(keep))


def faults(t, rng, share=0.05):
    """Bad integrity all day on a random share of aircraft."""
    ids = sorted(set(t.column("icao").to_pylist()))
    bad = pc.is_in(t.column("icao"), pa.array(rng.choice(ids, int(share * len(ids)), replace=False).tolist()))
    for k in ("nic", "rc", "nac_p"):
        c = t.column(k)
        t = t.set_column(t.schema.get_field_index(k), k, pc.if_else(pc.and_(bad, pc.is_valid(c)), pa.scalar(0, c.type), c))
    return t


def trial(args):
    day, region, k, seed, area = args
    rng = np.random.default_rng([seed, k])
    la0, la1, lo0, lo1 = REGIONS[region]
    t0 = dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp()
    jammers = []
    if area:
        jammers.append(Jammer(lat=rng.uniform(*area[:2]), lon=rng.uniform(*area[2:]), height_m=rng.uniform(5, 30),
                              range_km=rng.uniform(100, 450), edge_km=rng.uniform(10, 40), t_on=t0, t_off=t0 + 86400))
    for _ in range(k % 3 if area else k % 4):
        span = rng.uniform(6, 24) * 3600
        on = t0 + rng.uniform(0, 86400 - span)
        jammers.append(Jammer(lat=rng.uniform(la0 - 1, la1 + 1), lon=rng.uniform(lo0 - 1, lo1 + 1), height_m=rng.uniform(5, 30),
                              range_km=rng.uniform(100, 450), t_on=on, t_off=on + span, edge_km=rng.uniform(10, 40)))
    path = f"data/parquet/{region}/{day}.parquet"
    real = pq.read_table(path)
    base = clean(real)
    t = mask_dropouts(inject(base, jammers, seed=k)[0], path, rng) if jammers else faults(base, rng)
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "t.parquet"
        pq.write_table(t, f)
        ev = corroborate(detect(f))
        pts = points(f)
    found, windows = sources.day_sources(pts, ev.filter(ev.column("kept")), REGIONS[region], t0, sources.mlat_cover(path, mlat_file(path)))
    icao, ts = np.array(base.column("icao").to_pylist()), base.column("ts").to_numpy()
    lat, lon = base.column("lat").to_numpy(), base.column("lon").to_numpy()
    truth = []
    for j in jammers:
        w = sources.WINDOW_H * 3600
        whole = [t0 + i * w for i in range(24 // sources.WINDOW_H) if j.t_on <= t0 + i * w and j.t_off >= t0 + (i + 1) * w]
        near = ground_km(j.lat, j.lon, lat, lon) < j.range_km
        enough = [len(set(icao[near & (ts >= a) & (ts < a + w)])) >= sources.MIN_AIRCRAFT for a in whole]
        truth.append((j.lat, j.lon, sum(enough) >= sources.MIN_WINDOWS
                      and la0 <= j.lat <= la1 and lo0 <= j.lon <= lo1))
    return region, k, truth, found, windows


def nearest(s, truth):
    return min((float(ground_km(s["lat"], s["lon"], a, b)) for a, b, _ in truth), default=np.inf)


def contested(truth, found, windows):
    """(distance to nearest jammer, r95) of sources that a window outside their group places 50-150 km away."""
    km = lambda a, b: float(ground_km(a["lat"], a["lon"], b["lat"], b["lon"]))
    odd = set()
    for w, ss in enumerate(windows):
        for e in ss:
            if found and e["n_aircraft"] >= sources.MIN_AIRCRAFT and e["strength"] >= sources.MIN_STRENGTH and e["r95_km"] <= sources.MAX_R95_KM:
                i = min(range(len(found)), key=lambda i: km(found[i], e))
                if w not in found[i]["windows"] and 50 < km(found[i], e) <= 150:
                    odd.add(i)
    return [(nearest(found[i], truth), found[i]["r95_km"]) for i in odd]


def paired(truth, found):
    """For each jammer: does it get its own reported source within MATCH_KM?"""
    got = [False] * len(truth)
    if truth and found:
        dist = np.array([[ground_km(s["lat"], s["lon"], a, b) for s in found] for a, b, _ in truth])
        for i, m in zip(*linear_sum_assignment(np.minimum(dist, MATCH_KM + 1))):
            got[i] = bool(dist[i, m] <= MATCH_KM)
    return got


def report(name, rows):
    """rows: (distance to nearest jammer, r95)."""
    d, r = (np.array([x[i] for x in rows]) for i in (0, 1))
    ok = d <= MATCH_KM
    if not len(d):
        print(f"{name}: none reported")
        return
    print(f"{name}: {len(d)} reported, {int((~ok).sum())} false (over {MATCH_KM} km from every jammer)")
    if ok.any():
        print(f"  matched: error median {np.median(d[ok]):.1f} km, 90th pct {np.percentile(d[ok], 90):.1f} km; "
              f"median r95 {np.median(r[ok]):.1f} km; all reported: jammer inside r95 {np.mean(d <= r):.2f}")


if __name__ == "__main__":
    be_gentle()
    day, n, seed = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 32, int(sys.argv[3]) if len(sys.argv) > 3 else 0
    area = next((tuple(map(float, a.split(","))) for a in sys.argv[4:] if "," in a), None)
    regions = [a for a in sys.argv[4:] if "," not in a] or list(REGIONS)
    if area and (len(area) != 4 or len(regions) != 1):
        sys.exit("an area needs lat0,lat1,lon0,lon1 and exactly one region")
    jobs = [(day, regions[(k // 4) % len(regions)], k, seed, area) for k in range(n)]
    with ProcessPoolExecutor(min(4, default_workers())) as pool:
        res = list(pool.map(trial, jobs))
    final, single, plain, hit, findable, all_j, extra, old_hit = [], [], [], 0, 0, 0, 0, 0
    for region, k, truth, found, windows in res:
        e = [(nearest(s, truth), s["r95_km"]) for s in found]
        final += [(k, *x) for x in e]
        single += [(k, nearest(s, truth), s["r95_km"]) for w in windows for s in w if sources.good(s, REGIONS[region])]
        got = paired(truth, found)
        extra += sum(nearest(s, truth) <= MATCH_KM for s in found) - sum(got)
        old = sources.link([[s for s in w if sources.good(s, REGIONS[region])] for w in windows])
        old_hit += sum(g and f for g, (*_, f) in zip(paired(truth, old), truth))
        plain += [(nearest(s, truth), 2.6 * s["r95_km"]) for s in old
                  if not area or (area[0] - 1 <= s["lat"] <= area[1] + 1 and area[2] - 1 <= s["lon"] <= area[3] + 1)]
        all_j += len(truth)
        findable += sum(f for *_, f in truth)
        hit += sum(g and f for g, (*_, f) in zip(got, truth))
        print(f"trial {k} {region}: {len(truth)} jammers ({sum(f for *_, f in truth)} findable), found {len(found)}: "
              + ", ".join(f"err {d:.0f} km (r95 {r:.0f})" for d, r in e))
    print(f"\n{n} trials, {all_j} jammers, {findable} findable: recall {hit / max(findable, 1):.2f} (plain {old_hit / max(findable, 1):.2f}), {extra} extra")
    if area:
        near = [(nearest(s, truth), s["r95_km"]) for _, _, truth, found, _ in res for s in found
                if area[0] - 1 <= s["lat"] <= area[1] + 1 and area[2] - 1 <= s["lon"] <= area[3] + 1]
        report(f"sources in the area ({n} trials with a jammer there)", near)
        if near:
            print("  error / r95, sorted: " + " ".join(f"{d / r:.2f}" for d, r in sorted(near, key=lambda x: x[0] / x[1])))
    report("plain" + (", in the area" if area else ""), plain)
    report("single windows", [x[1:] for x in single])
    report("sources (2+ windows agree)", [x[1:] for x in final])
    report("  of these, with another window pointing 50-150 km away", [x for *_, truth, found, windows in res for x in contested(truth, found, windows)])
