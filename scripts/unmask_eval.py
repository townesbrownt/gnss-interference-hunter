"""How well do rebuilt paths of spoofed aircraft (gnss_hunter.unmask) match the truth?

For every real spoofed stretch, TRIALS healthy flights of the same day and the same kind (altitude, climb) have their
GPS hidden for the same time and their airspeed and heading silenced where the real flight was not heard. Their true
path is known. The real flights are then checked where they can be: how far off is the rebuilt path when the aircraft
gets its GPS back, before that point is used, and how far is it from MLAT fixes in between, where there are any?
Also bounds the area where one ground transmitter per false spot could stand. Prints sizes, never places or times.

Usage: uv run python scripts/unmask_eval.py DAY TRIALS SEED REGION... [--data data/parquet] [--replay FILE]
--replay writes the paths as JSON for a local animation. Names, heights and times of day are left out, but the ends of
each path are public positions, so someone could still look the flights up. It only writes inside the --data folder.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from gnss_hunter.detect import connect, mlat_file
from gnss_hunter.geo import KM_PER_DEG, ground_km
from gnss_hunter.ingest import REGIONS, be_gentle
from gnss_hunter.unmask import at, calibrate, episodes, load, mast_needed_m, rebuild

HEARD_S = 20  # a healthy flight keeps a report if the real flight had one this close in time
ALIKE_FT = 7000
F = np.linspace(0, 1, 41)
ARMS = ("path", "spline", "line")


def heard(times, x):
    """Is each x within HEARD_S of one of the sorted times?"""
    if not len(times):
        return np.zeros(len(x), bool)
    i = np.searchsorted(times, x)
    return np.minimum(np.abs(times[np.minimum(i, len(times) - 1)] - x), np.abs(times[np.maximum(i - 1, 0)] - x)) <= HEARD_S


def trials(healthy, ep, cal, rng, n):
    """n healthy flights flown through the gaps of episode ep: list of ({arm: error at F, km}, miss, miss_coast)."""
    a0, _, s, e, _ = ep
    rel = a0["ts"][s:e + 1] - a0["ts"][s]
    T, lo, hi = rel[-1], np.nanmin(a0["alt"][s:e + 1]), np.nanmax(a0["alt"][s:e + 1])
    mag, speed = rel[np.isfinite(a0["mag"][s:e + 1])], rel[np.isfinite(a0["ias"][s:e + 1]) | np.isfinite(a0["mach"][s:e + 1])]
    out = []
    for _ in range(150 * n):
        if len(out) == n:
            break
        a, ok = healthy[rng.integers(len(healthy))]
        t = a["ts"]
        i = rng.integers(len(t) - 1)
        j = np.searchsorted(t, t[i] + T)
        if j >= len(t) or not ok[i] or not ok[j] or np.diff(t[i:j + 1]).max() > 90 or not np.isfinite(a["alt"][i:j + 1]).any():
            continue
        l, h = np.nanmin(a["alt"][i:j + 1]), np.nanmax(a["alt"][i:j + 1])
        if abs(l + h - lo - hi) / 2 > ALIKE_FT or abs(h - l - hi + lo) > ALIKE_FT:
            continue
        x, inside = t - t[i], np.zeros(len(t), bool)
        inside[i + 1:j] = True
        b = dict(a, mag=np.where(inside & ~heard(mag, x), np.nan, a["mag"]))
        for k in ("ias", "mach"):
            b[k] = np.where(inside & ~heard(speed, x), np.nan, a[k])
        r = rebuild(b, i, j, cal)
        if r is None:
            continue
        w = t[i] + F * (t[j] - t[i])
        truth = np.c_[np.interp(w, t, a["lon"]) - a["lon"][i], np.interp(w, t, a["lat"]) - a["lat"][i]] * [r["kx"], KM_PER_DEG]
        out.append(({k: np.hypot(*(at(r, k, w) - truth).T) for k in ARMS}, r["miss"], r["miss_coast"]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("day")
    ap.add_argument("trials", type=int)
    ap.add_argument("seed", type=int)
    ap.add_argument("region", nargs="+", choices=REGIONS)
    ap.add_argument("--data", default="data/parquet", type=Path)
    ap.add_argument("--replay", type=Path)
    o = ap.parse_args()
    if o.replay and not o.replay.resolve().is_relative_to(o.data.resolve()):
        ap.error("--replay must stay inside the --data folder, which git ignores")
    be_gentle()
    rng, rows, replay = np.random.default_rng(o.seed), [], {}
    for region in o.region:
        p = o.data / region / f"{o.day}.parquet"
        aircraft = load(p, mlat_file(p))
        cal = calibrate(aircraft)
        healthy = [(a, (a["nic"] >= 7) & ~a["stale"] & np.isfinite(a["gs"]) & np.isfinite(a["track"]))
                   for a in aircraft if len(a["ts"]) > 100 and not a["hit"].any()]
        eps, mlat = list(episodes(aircraft, cal)), mlat_fixes(mlat_file(p))
        done = [(ep, t) for ep in eps if ep[4] is not None and len(t := trials(healthy, ep, cal, rng, o.trials)) >= o.trials / 3]
        rows += [(region, ep, t, mlat_error(ep, mlat)) for ep, t in done]
        print(f"{region}: {len(eps)} spoofed stretches, {sum(e[4] is not None for e in eps)} rebuilt, {len(done)} with enough look-alikes")
        bound(region, done)
        replay[region] = [record(ep, t) for ep, t in done]
    for region in [*o.region, "all"]:
        report(region, [r[1:] for r in rows if region in (r[0], "all")])
    if o.replay:
        for recs in replay.values():
            t0 = min((r["t"][0] for r in recs), default=0)
            for r in recs:
                r["t"] = [round((x - t0) / 60, 2) for x in r["t"]]
        o.replay.write_text(json.dumps(replay, separators=(",", ":")), encoding="utf-8", newline="\n")


def mlat_fixes(path):
    if not path:
        return None
    with connect() as con:
        return con.execute("select icao, ts, lat, lon from read_parquet($p) where coalesce(flags & 1, 0) = 0", {"p": str(path)}).fetchnumpy()


def mlat_error(ep, m):
    """Median distance, km, of each arm from independent MLAT fixes inside the stretch, or None with fewer than 3."""
    a, _, s, _, r = ep
    if m is None:
        return None
    k = (m["icao"] == a["icao"][0]) & (m["ts"] > r["ts"][0]) & (m["ts"] < r["ts"][-1])
    if k.sum() < 3:
        return None
    fix = np.c_[(m["lon"][k] - a["lon"][s]) * r["kx"], (m["lat"][k] - a["lat"][s]) * KM_PER_DEG]
    return [float(np.median(np.hypot(*(at(r, arm, m["ts"][k]) - fix).T))) for arm in ARMS]


def tube(t, pct=90):
    """Error radius along the path that held pct% of the look-alike flights."""
    return np.percentile([x[0]["path"] for x in t], pct, axis=0)


def report(name, done):
    if not done:
        return
    pool = [x for _, t, _ in done for x in t]
    print(f"\n{name}: {len(done)} stretches, {len(pool)} look-alike trials; km, median (90th percentile)")
    for k, label in zip(ARMS, ("airspeed + heading", "smooth curve", "straight line")):
        mid, worst = [np.median(x[0][k]) for x in pool], [x[0][k].max() for x in pool]
        print(f"  {label:19s} typical point {np.median(mid):5.1f} ({np.percentile(mid, 90):5.1f})   worst point {np.median(worst):5.1f} ({np.percentile(worst, 90):5.1f})")
    print(f"  airspeed + heading beats the smooth curve in {np.mean([np.median(x[0]['path']) < np.median(x[0]['spline']) for x in pool]):.0%} of trials")
    hidden = np.array([ep[4]["ts"][-1] - ep[4]["ts"][0] for ep, _, _ in done]) / 60
    print(f"  GPS hidden for a median {np.median(hidden):.0f} minutes")
    for lo, hi in ((0, 10), (10, 20), (20, 40), (40, 90)):
        some = [np.median([x[0][k] for k in ARMS], axis=1) for m, (_, t, _) in zip(hidden, done) if lo <= m < hi for x in t]
        if some:
            print(f"  {lo}-{hi} minutes, {np.sum((hidden >= lo) & (hidden < hi))} stretches: typical point "
                  + ", ".join(f"{k} {m:.1f} ({p:.1f})" for k, m, p in zip(ARMS, np.median(some, 0), np.percentile(some, 90, 0))))
    real, coast = [ep[4]["miss"] for ep, _, _ in done], [ep[4]["miss_coast"] for ep, _, _ in done]
    rank = np.array([np.mean([x[1] < ep[4]["miss"] for x in t]) for ep, t, _ in done])
    print(f"  off at return, return point not used: real flights {np.median(real):.1f}, look-alikes {np.median([x[1] for x in pool]):.1f}; "
          f"constant velocity {np.median(coast):.1f} and {np.median([x[2] for x in pool]):.1f}")
    print(f"  real flights worse than 90% of their look-alikes: {np.mean(rank > .9):.0%} (10% expected); median rank {np.median(rank):.2f}")
    print(f"  real flights over 30 km off at return: {sum(m > 30 for m in real)}, worst {max(real):.0f}")
    for m in (m for *_, m in done if m):
        print("  real stretch against MLAT fixes, " + ", ".join(f"{k} {v:.1f}" for k, v in zip(ARMS, m)))


def fixes(ep, t):
    """(ts, lat, lon, ft, error km) of the aircraft every 10 s while it claimed the shared spot. The error is the
    largest of any look-alike: every aircraft of a burst has to be inside its tube at once, so 90% each is too little."""
    a, part, s, _, r = ep
    ts = np.unique(np.round(a["ts"][part] / 10) * 10)
    p, ok = at(r, "path", ts), np.isfinite(a["alt"])
    err = np.interp((ts - r["ts"][0]) / (r["ts"][-1] - r["ts"][0]), F, tube(t, 100))
    return np.c_[ts, a["lat"][s] + p[:, 1] / KM_PER_DEG, a["lon"][s] + p[:, 0] / r["kx"], np.interp(ts, a["ts"][ok], a["alt"][ok]), err]


def bound(region, done, step=0.05):
    """Area from which one antenna of a given height could reach every aircraft sent to one spot in one burst.

    Assumes a single fixed antenna per false spot, a 4/3 earth and no terrain. Over high ground the aircraft's height
    above the surroundings is less than its altitude, so the real area is smaller.
    """
    box, bursts = REGIONS[region], []
    for ep, t in sorted(done, key=lambda d: d[0][0]["ts"][d[0][1][0]]):
        a, part = ep[:2]
        spot, start, end = (np.median(a["lat"][part]), np.median(a["lon"][part])), a["ts"][part[0]], a["ts"][part[-1]]
        for b in bursts:
            if start - b["end"] < 1800 and ground_km(*spot, *b["spot"]) < 5:
                b["end"] = max(b["end"], end)
                b["fixes"].append(fixes(ep, t))
                break
        else:
            bursts.append(dict(spot=spot, end=end, fixes=[fixes(ep, t)]))
    lat, lon = np.meshgrid(np.arange(box[0], box[1], step), np.arange(box[2], box[3], step), indexing="ij")
    cell = (step * KM_PER_DEG) ** 2 * np.cos(np.radians(lat))
    for b in bursts:
        if len(b["fixes"]) >= 5:
            h = mast_needed_m(lat, lon, np.concatenate(b["fixes"])[:, 1:])
            print(f"  burst of {len(b['fixes'])} aircraft on one spot: an antenna up to 30 / 100 / 1000 m above sea level fits in "
                  + " / ".join(f"{cell[h <= m].sum():,.0f}" for m in (30, 100, 1000)) + f" km2 of {cell.sum():,.0f}")


def record(ep, t):
    a, part, s, e, r = ep
    k = np.unique(np.linspace(0, len(r["ts"]) - 1, min(len(r["ts"]), 160)).astype(int))
    p = r["path"][k]
    return dict(t=r["ts"][k].tolist(), lat=np.round(a["lat"][s] + p[:, 1] / KM_PER_DEG, 2).tolist(),
                lon=np.round(a["lon"][s] + p[:, 0] / r["kx"], 2).tolist(),
                err=np.round(np.interp((r["ts"][k] - r["ts"][0]) / (r["ts"][-1] - r["ts"][0]), F, tube(t)), 1).tolist(),
                caught=[round(float((a["ts"][i] - r["ts"][0]) / 60), 2) for i in (part[0], part[-1])],
                false=[round(float(np.median(a["lat"][part])), 2), round(float(np.median(a["lon"][part])), 2)])


if __name__ == "__main__":
    main()
