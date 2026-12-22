"""Does combining days pin jammers down better? Synthetic jammers with known truth on two real days of traffic.

Each trial plants 0-3 jammers on both days, prepared as in sources_eval.py (MLAT dropouts, faulty avionics in the
trials without a jammer). Hours, range and edge are drawn again for the second day. A jammer
- stays put (half of them),
- moves 15-150 km between the days (a quarter), or
- is on during one day only (a quarter).

Each day alone (locate) is compared with both together (combine):
- error and coverage are measured to the nearest true position on any day the source claims
- the same jammer found both ways is compared with the second day alone, which is what a map without combining shows
  (the mean of both days would be no test: an average of positions is never worse than the average error)
- for a jammer that moved, the combined radius should cover every position it was used at: "all positions" counts that

Usage: uv run python scripts/days_eval.py [trials] [seed] [region]
"""

import datetime as dt
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pyarrow.parquet as pq

from gnss_hunter import sources
from gnss_hunter.detect import mlat_file
from gnss_hunter.geo import KM_PER_DEG, ground_km
from gnss_hunter.ingest import be_gentle, default_workers
from gnss_hunter.inject import Jammer, clean, inject
from sources_eval import MATCH_KM, faults, mask_dropouts, paired, report
from trials import run_table

DAYS = ("2026-12-10", "2026-12-15")


def shared_box(tables):
    """The area both days cover: the Baltic box was widened between the two ingests."""
    lat, lon = ([np.percentile(t.column(k).drop_null().to_numpy(), (0.01, 99.99)) for t in tables] for k in ("lat", "lon"))
    return max(a for a, _ in lat), min(b for _, b in lat), max(a for a, _ in lon), min(b for _, b in lon)


def trial(args):
    k, seed, region = args
    rng = np.random.default_rng([seed, k])
    paths = [f"data/parquet/{region}/{d}.parquet" for d in DAYS]
    tables = [pq.read_table(p) for p in paths]
    box = la0, la1, lo0, lo1 = shared_box(tables)
    t0s = [dt.datetime.fromisoformat(d).replace(tzinfo=dt.timezone.utc).timestamp() for d in DAYS]
    plan, truth = [[], []], []
    for _ in range(k % 4):
        lat, lon = rng.uniform(la0, la1), rng.uniform(lo0, lo1)
        what = rng.choice(["still", "moved", "one day"], p=[0.5, 0.25, 0.25])
        spots = [(lat, lon), (lat, lon)]
        if what == "moved":
            far, way = rng.uniform(15, 150), rng.uniform(0, 2 * np.pi)
            spots[1] = lat + far * np.sin(way) / KM_PER_DEG, lon + far * np.cos(way) / (KM_PER_DEG * np.cos(np.radians(lat)))
        if what == "one day":
            spots[rng.integers(2)] = None
        for i, spot in enumerate(spots):
            if spot:
                span = rng.uniform(6, 24) * 3600
                on = t0s[i] + rng.uniform(0, 86400 - span)
                plan[i].append(Jammer(lat=spot[0], lon=spot[1], height_m=rng.uniform(5, 30), range_km=rng.uniform(100, 450),
                                      t_on=on, t_off=on + span, edge_km=rng.uniform(10, 40)))
        truth.append((str(what), spots))
    evidence, single = {}, []
    for i, (day, path, real) in enumerate(zip(DAYS, paths, tables)):
        base = clean(real)
        t = mask_dropouts(inject(base, plan[i], seed=k)[0], path, rng) if plan[i] else faults(base, rng)
        _, kept, pts = run_table(t)
        cover = sources.mlat_cover(path, mlat_file(path))
        data = sources.day_windows(pts, kept, t0s[i])
        windows = sources.estimates(data, box)
        evidence[day] = data, cover, windows
        single.append(sources.locate(windows, data, box, [cover] * len(data)))
    return k, truth, single, sources.combine(evidence, box)


def offsets(s, truth, days):
    """[(what, distance to each position used on these days)] per jammer."""
    return [(what, [float(ground_km(s["lat"], s["lon"], *spots[d])) for d in days if spots[d]]) for what, spots in truth]


if __name__ == "__main__":
    be_gentle()
    n, seed = int(sys.argv[1]) if len(sys.argv) > 1 else 32, int(sys.argv[2]) if len(sys.argv) > 2 else 0
    region = sys.argv[3] if len(sys.argv) > 3 else "baltic"
    with ProcessPoolExecutor(min(4, default_workers())) as pool:
        res = list(pool.map(trial, [(k, seed, region) for k in range(n)]))
    alone, both, pairs, moved = [], [], [], []
    still = found_alone = found_both = 0
    for k, truth, single, combined in res:
        at = [[(*spots[d], True) for _, spots in truth if spots[d]] for d in (0, 1)]
        for d in (0, 1):
            alone += [(min((x for _, xs in offsets(s, truth, [d]) for x in xs), default=np.inf), s["r95_km"]) for s in single[d]]
        for s in combined:
            what, xs = min(offsets(s, truth, (0, 1)), key=lambda o: min(o[1]), default=("", [np.inf]))
            both.append((min(xs), s["r95_km"]))
            if what == "moved" and min(xs) <= MATCH_KM:
                moved.append((max(xs), s["r95_km"]))
            if what == "still":  # the same jammer, estimated each way
                near = [min(((float(ground_km(o["lat"], o["lon"], s["lat"], s["lon"])), o) for o in single[d]), key=lambda x: x[0], default=(np.inf, None)) for d in (0, 1)]
                true = next(sp[0] for w, sp in truth if w == "still" and abs(float(ground_km(s["lat"], s["lon"], *sp[0])) - xs[0]) < 1e-6)
                if all(x <= MATCH_KM for x, _ in near) and xs[0] <= MATCH_KM:
                    e = [float(ground_km(o["lat"], o["lon"], *true)) for _, o in near]
                    pairs.append((e[1], xs[0], near[1][1]["r95_km"], s["r95_km"]))
        stays = [(*spots[0], True) for what, spots in truth if what == "still"]
        still += len(stays)
        got = [paired(stays, single[d]) for d in (0, 1)]
        found_alone += sum(map(sum, got))
        found_both += sum(paired(stays, combined))
        print(f"trial {k}: {[w for w, _ in truth]}, alone {[len(s) for s in single]}, combined "
              + (", ".join(f"r95 {s['r95_km']:.0f} km" for s in combined) or "none"), flush=True)
    print(f"\n{n} trials, {still} jammers that stayed put: found on an average single day {found_alone / max(2 * still, 1):.2f}, by combining {found_both / max(still, 1):.2f}")
    report("one day", alone)
    report("two days", both)
    if pairs:
        a, b, ra, rb = np.array(pairs).T
        print(f"same {len(a)} jammers found both ways: second day alone, error median {np.median(a):.1f} km, combined {np.median(b):.1f} km "
              f"(better in {np.mean(b < a):.2f}); median r95 {np.median(ra):.1f} and {np.median(rb):.1f} km")
    if moved:
        d, r = np.array(moved).T
        print(f"moved jammers reported as one source: {len(d)}, all positions inside r95 {np.mean(d <= r):.2f}, farthest position median {np.median(d):.0f} km")
