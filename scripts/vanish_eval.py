"""Can aircraft that vanish and reappear mid-route help locate jammers where there is no MLAT?

An aircraft that loses GPS usually disappears from the data outside the Baltic. This trial fills each gap with
points on a straight line and counts them as jammed, then runs sources.day_sources. Poor receiver coverage makes
the same gaps, so a gap counts only in cells where aircraft were followed reliably on another day.

Arms, compared on the same planted days:
  now     the published method
  naive   every gap counts
  new     gaps screened by the other day, jammer on that day only
  daily   the same, but the jammers also run on the other day, so they spoil the baseline
Each trial plants 0-2 jammers (on for 12-24 h, traffic in reach). Trials 2 and 3 of every 4
let a jammed aircraft drop out for 10 minutes at a time rather than point by point. A source is false when over 50 km from every jammer.

Usage: uv run python scripts/vanish_eval.py TRIALS SEED ARM,ARM REGION [REGION ...]
       uv run python scripts/vanish_eval.py real      counts only, for the local days themselves
Needs the 2026-12-10 and 2026-12-15 files. Each day is the other's baseline.
"""

import datetime as dt
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from gnss_hunter import sources
from gnss_hunter.aggregate import region_day
from gnss_hunter.detect import mlat_file
from gnss_hunter.geo import ground_km
from gnss_hunter.ingest import REGIONS, be_gentle, default_workers
from gnss_hunter.inject import Jammer, clean, inject
from sources_eval import MATCH_KM, mask_dropouts, nearest
from trials import run_table

DAYS = ("2026-12-10", "2026-12-15")
SLOT_S = 60
MAX_GAP_S = 1800  # over a longer gap the straight line is a poor guess of the track
BASELINE_GAP_S = 7200  # the baseline counts longer gaps too, or a cell where aircraft vanish for an hour looks reliable
MIN_ALT_FT = 10000  # lower down, landing and terrain explain most gaps
SPEED_KT = (200, 650)  # plausible average speed across a gap
MAX_MISSING = 0.1  # share of missing minutes in a reliable cell
MIN_AIRCRAFT = 5  # in the baseline day, for a cell to be judged at all
HIGH_FT = 28000  # receivers see high aircraft further, so cells are judged in two altitude bands
STRICT_WINDOWS = 3


def minutes(pts, max_gap=MAX_GAP_S):
    """(aircraft ids, seen, missing): seen and missing are arrays (aircraft index, ts, lat, lon, altitude), one per minute."""
    t = pts.filter(pc.is_valid(pts.column("alt_baro"))).sort_by([("icao", "ascending"), ("ts", "ascending")])
    ids, ac = np.unique(np.array(t.column("icao").to_pylist()), return_inverse=True)
    ts, lat, lon, alt = (t.column(k).to_numpy().astype(float) for k in ("ts", "lat", "lon", "alt_baro"))
    slot = (ts // SLOT_S).astype(int)
    same = ac[1:] == ac[:-1]
    first = np.r_[True, ~same | (slot[1:] != slot[:-1])]
    gap = ts[1:] - ts[:-1]
    knots = ground_km(lat[:-1], lon[:-1], lat[1:], lon[1:]) / np.maximum(gap, 1) * 3600 / 1.852
    i = np.nonzero(same & (slot[1:] - slot[:-1] > 1) & (gap <= max_gap) & (alt[:-1] > MIN_ALT_FT) & (alt[1:] > MIN_ALT_FT)
                   & (knots > SPEED_KT[0]) & (knots < SPEED_KT[1]))[0]
    n = slot[i + 1] - slot[i] - 1
    j = np.repeat(i, n)
    step = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n) + 1
    when = (slot[j] + step + 0.5) * SLOT_S
    part = (when - ts[j]) / (ts[j + 1] - ts[j])
    line = lambda v: v[j] + part * (v[j + 1] - v[j])
    return ids, tuple(v[first] for v in (ac, ts, lat, lon, alt)), (ac[j], when, line(lat), line(lon), line(alt))


def places(m):
    return [(*c, h) for c, h in zip(sources.cells(m[2], m[3]), (m[4] > HIGH_FT).tolist())]


def reliable(pts):
    """Cells and altitude bands where aircraft rarely vanished on this baseline day."""
    _, seen, missing = minutes(pts, BASELINE_GAP_S)
    seen = tuple(v[seen[4] > MIN_ALT_FT] for v in seen)  # gaps lower down are not counted, so neither are the minutes
    n, lost, who = Counter(places(seen)), Counter(places(missing)), defaultdict(set)
    for c, a in zip(places(seen), seen[0].tolist()):
        who[c].add(a)
    return {c for c in n if len(who[c]) >= MIN_AIRCRAFT and lost[c] / (lost[c] + n[c]) <= MAX_MISSING}


def locate(pts, kept, region, t0, cover, trust=None):
    """day_sources with gaps counted as jammed. trust: cells from reliable(), None for the published method, "all" for every gap."""
    if trust is not None:
        ids, _, missing = minutes(pts)
        use = np.array([trust == "all" or c in trust for c in places(missing)], bool)
        ac, ts, lat, lon, alt = (v[use] for v in missing)
        gone = np.unique(ac)
        rows = lambda like, **cols: pa.table({k: pa.array(v).cast(like.schema.field(k).type, safe=False) for k, v in cols.items()})
        extra = rows(pts, icao=ids[ac].tolist(), ts=ts, lat=lat, lon=lon, alt_baro=alt, event_no=np.full(len(ac), -1))
        pts = pa.concat_tables([pts.select(extra.column_names), extra])
        extra = rows(kept, icao=ids[gone].tolist(), event_no=np.full(len(gone), -1), label=["jamming"] * len(gone))
        kept = pa.concat_tables([kept.select(extra.column_names), extra])
        if trust != "all":
            cover = cover | {(y, x) for y, x, high in trust if high}
    return sources.day_sources(pts, kept, REGIONS[region], t0, cover)[0]


def plant(base, jammers, k, path, rng, blocks):
    if not jammers:
        return base
    if not blocks:
        return mask_dropouts(inject(base, jammers, seed=k)[0], path, rng)
    lost, kept = (inject(base, [replace(j, dropout_prob=p) for j in jammers], seed=k)[0] for p in (1.0, 0.0))
    luck = {}
    out = pa.array([luck.setdefault((a, int(t // 600)), rng.random()) < 0.9
                    for a, t in zip(base.column("icao").to_pylist(), base.column("ts").to_pylist())])
    return mask_dropouts(pa.table({c: pc.if_else(out, lost[c], kept[c]) for c in base.column_names}, schema=base.schema), path, rng)


def start(day):
    return dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp()


def trial(args):
    region, k, seed, arms = args
    rng = np.random.default_rng([seed, k])
    day, other = DAYS[k % 2], DAYS[1 - k % 2]
    path, other_path = (f"data/parquet/{region}/{d}.parquet" for d in (day, other))
    base, other_base = clean(pq.read_table(path)), clean(pq.read_table(other_path))
    t0, shift = start(day), start(other) - start(day)
    lat, lon, ts = (base.column(c).to_numpy() for c in ("lat", "lon", "ts"))
    icao = np.array(base.column("icao").to_pylist())
    la0, la1, lo0, lo1 = REGIONS[region]
    w, jammers, want = sources.WINDOW_H * 3600, [], (0, 1, 1, 2)[k // 2 % 4]
    for _ in range(500):
        if len(jammers) == want:
            break
        span = rng.uniform(12, 24) * 3600
        on = t0 + rng.uniform(0, 86400 - span)
        j = Jammer(lat=rng.uniform(la0, la1), lon=rng.uniform(lo0, lo1), height_m=rng.uniform(5, 30),
                   range_km=rng.uniform(100, 450), edge_km=rng.uniform(10, 40), t_on=on, t_off=on + span)
        near = ground_km(j.lat, j.lon, lat, lon) < j.range_km
        whole = [a for a in t0 + w * np.arange(86400 // w) if on <= a and j.t_off >= a + w]
        if sum(len(set(icao[near & (ts >= a) & (ts < a + w)])) >= sources.MIN_AIRCRAFT for a in whole) >= sources.MIN_WINDOWS:
            jammers.append(j)  # one without traffic in reach can never be found
    blocks = k % 4 >= 2
    cover = sources.mlat_cover(path, mlat_file(path))
    _, kept, pts = run_table(plant(base, jammers, k, path, rng, blocks))
    out = {}
    for arm in arms:
        trust = {"now": None, "naive": "all"}.get(arm)
        if arm == "new":
            trust = reliable(run_table(other_base)[2])
        elif arm == "daily":
            again = [replace(j, t_on=j.t_on + shift, t_off=j.t_off + shift) for j in jammers]
            trust = reliable(run_table(plant(other_base, again, k + 999, other_path, np.random.default_rng([seed, k, 1]), blocks))[2])
        out[arm] = locate(pts, kept, region, t0, cover, trust)
    return region, [(j.lat, j.lon, True) for j in jammers], out


def report(name, rows):
    """rows: (planted jammers, reported sources) per trial."""
    miss = [(nearest(s, truth), s["r95_km"]) for truth, found in rows for s in found]
    hit = sum(nearest(dict(lat=y, lon=x), [(s["lat"], s["lon"], True) for s in found]) <= MATCH_KM for truth, found in rows for y, x, _ in truth)
    near = [d for d, _ in miss if d <= MATCH_KM]
    print(f"{name}: found {hit} of {sum(len(t) for t, _ in rows)}; {len(miss)} reported, {len(miss) - len(near)} false, "
          f"{sum(d <= r for d, r in miss)} inside r95, median error {np.median(near) if near else np.nan:.1f} km")


def real_days():
    for region in REGIONS:
        paths = [f"data/parquet/{region}/{d}.parquet" for d in DAYS]
        done = [region_day(p, mlat_file(p)) for p in paths]
        for i, (day, path) in enumerate(zip(DAYS, paths)):
            _, kept, pts = done[i]
            trust, cover = reliable(done[1 - i][2]), sources.mlat_cover(path, mlat_file(path))
            now, new = (locate(pts, kept, region, start(day), cover, t) for t in (None, trust))
            same = sum(nearest(s, [(o["lat"], o["lon"], True) for o in now]) <= MATCH_KM for s in new)
            gone = places(minutes(pts)[2])
            print(f"{region} {day}: sources now {len(now)}, new {len(new)} ({same} of them within {MATCH_KM} km of a current one); {sum(c in trust for c in gone)} of {len(gone)} missing minutes in reliable cells")


if __name__ == "__main__":
    be_gentle()
    if sys.argv[1] == "real":
        sys.exit(real_days())
    n, seed, arms, regions = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3].split(","), sys.argv[4:]
    with ProcessPoolExecutor(min(4, default_workers())) as pool:
        res = list(pool.map(trial, [(r, k, seed, arms) for k in range(n) for r in regions]))
    for region in regions:
        for arm in arms:
            rows = [(truth, out[arm]) for r, truth, out in res if r == region]
            report(f"{region} {arm}", rows)
            report(f"{region} {arm}, seen in {STRICT_WINDOWS}+ windows", [(t, [s for s in f if len(s["windows"]) >= STRICT_WINDOWS]) for t, f in rows])
