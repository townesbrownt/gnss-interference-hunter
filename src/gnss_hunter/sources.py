"""Find the likely interference sources behind one region-day: how many, where, and how sure.

localize.py fits one jammer to one cluster of events. A real day has several, switching on and off,
with overlapping reach. Here each 6-hour window is fitted with a sum of sources:

  P(affected) = 1 - (1 - b) * prod_k (1 - a_k * logistic((R_k(h) - d_k) / s))

with R_k(h) = min(radio horizon, power-limited range), strength a_k, shared edge width s and
background b. Sources are added one at a time. A new one is kept only if it predicts aircraft that
were left out of the fit better than before (FOLDS-fold cross-validation over whole aircraft, since
points of one aircraft are correlated). The same refits give a jackknife position covariance.

A source counts as found only if it passes the gates in `good` and is found again, independently, in
at least MIN_WINDOWS windows of the day. `refine` then fits one position per found source to all its
windows at once. It also allows for jammed aircraft that vanish: where no MLAT exists, an aircraft that
loses GPS usually disappears from the data, so "only healthy aircraft seen" is weak evidence there.

Several days can be combined: the same linking and the same final fit run over the windows of all of them, and a
source must then be found on at least MIN_DAYS days. Each run keeps its day's evidence (thinned aircraft points,
no estimates) in data/evidence/ and uses whatever the COMBINE_DAYS - 1 days before it left there.

Usage: uv run python -m gnss_hunter.sources data/parquet/baltic/2026-12-15.parquet
Writes data/sources/<region>/<day>.json at full precision, for local study only. That folder is
git-ignored; `export` applies the publishing policy (resolution 5, 7 days late).
"""

import argparse
import datetime as dt
import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from scipy.optimize import least_squares

from gnss_hunter.aggregate import region_day
from gnss_hunter.detect import mlat_file
from gnss_hunter.geo import KM_PER_DEG, ground_km, horizon_km
from gnss_hunter.ingest import REGIONS, be_gentle
from gnss_hunter.localize import JAMMER_H_M, Data, MIN_S_KM, ellipse, prepare

WINDOW_H = 6
FOLDS = 8
MAX_SOURCES = 5
MIN_Z = 3.0  # improvement on held-out aircraft, in standard errors
MAX_RP_KM = 450.0  # about the radio horizon of a cruising airliner
GRID_KM = 25.0
MIN_AIRCRAFT = 20  # affected aircraft this source explains best, per window (a 3-event fit once missed by 110 km)
MIN_STRENGTH = 0.3  # share of aircraft affected well inside the source's reach
MAX_R95_KM = 50.0
MIN_WINDOWS = 2
MIN_DAYS = 2  # when days are combined: a source must be found on this many of them
COMBINE_DAYS = 3  # the day itself and the ones before it
DISPUTE_KM = 150.0  # a window without this source that points this close may mean the same jammer: the radius must reach it
TWIN_KM = 20.0  # fitted positions this close are one jammer, even if one window saw two
LINK_KM = 50.0  # estimates from different windows closer than this are the same source
COVER_DEG = 0.5  # cell size of the MLAT coverage map
R95_SCALE, R95_FLOOR_KM = 1.5, 20.0  # final radius = hypot(scale * spread, floor); learned on synthetic days (docs/validation.md)


def _sig(z):
    return 1 / (1 + np.exp(-np.clip(z, -50, 50)))


def _model(p, x, y, hor):
    """p = [log s, logit b, then x, y, log R, logit a per source]."""
    q = np.full(len(x), 1 - _sig(p[1]))
    for sx, sy, lr, la in p[2:].reshape(-1, 4):
        q *= 1 - _sig(la) * _sig((np.minimum(hor, np.exp(lr)) - np.hypot(x - sx, y - sy)) / np.exp(p[0]))
    return 1 - q


def _fit(p0, x, y, hor, aff):
    k = (len(p0) - 2) // 4
    lo = np.array([np.log(MIN_S_KM), -8] + [-np.inf, -np.inf, np.log(20), -3] * k)
    hi = np.array([np.log(60), 0] + [np.inf, np.inf, np.log(MAX_RP_KM), 6] * k)
    return least_squares(lambda p: aff - _model(p, x, y, hor), np.clip(p0, lo + 1e-6, hi - 1e-6), bounds=(lo, hi),
                         x_scale=[1, 1] + [50, 50, 1, 1] * k, max_nfev=60).x


def _best_disc(resid, x, y, hor, box):
    """Starting point for a new source: the disc whose mean residual explains the most error."""
    best, start = 0.0, None
    for rp in (60, 120, 200, 300):
        r2 = np.minimum(hor, rp) ** 2
        for gx in np.arange(box[0], box[1] + 1, GRID_KM):
            near = (x - gx) ** 2
            for gy in np.arange(box[2], box[3] + 1, GRID_KM):
                m = near + (y - gy) ** 2 < r2
                n, s = m.sum(), resid[m].sum()
                if n >= 30 and s > 0 and s * s / n > best:
                    a = np.clip(s / n, 0.05, 0.95)
                    best, start = s * s / n, [gx, gy, np.log(rp), np.log(a / (1 - a))]
    return start


def find_sources(d, bbox, seed=0, n_search=8000):
    """Sources in one window. d: localize.Data. Returns dicts with lat, lon, rp_km, strength, z, r95_km, n_aircraft."""
    if d.affected.sum() < 5:
        return []
    k1 = KM_PER_DEG * d.coslat
    box = ((bbox[2] - 1 - d.lon0) * k1, (bbox[3] + 1 - d.lon0) * k1,
           (bbox[0] - 0.5 - d.lat0) * KM_PER_DEG, (bbox[1] + 0.5 - d.lat0) * KM_PER_DEG)
    rng = np.random.default_rng(seed)
    hor = horizon_km(JAMMER_H_M, d.alt_m)
    ids, ac = np.unique(d.aircraft, return_inverse=True)
    if len(ids) < 2 * FOLDS:
        return []
    fold = (rng.permutation(len(ids)) % FOLDS)[ac]
    sets = [np.nonzero(fold != k)[0] for k in range(FOLDS)] + [np.arange(len(ac))]  # last: every aircraft
    search = [rng.choice(s, min(len(s), n_search), replace=False) for s in sets]
    take = lambda s: (d.x[s], d.y[s], hor[s])

    def held_out(fits):
        err = np.zeros(len(ac))
        for k in range(FOLDS):
            t = fold == k
            err[t] = (d.affected[t] - _model(fits[k], *take(t))) ** 2
        return np.bincount(ac, err)

    fits = [_fit(np.array([np.log(10), -4.0]), *take(s), d.affected[s]) for s in sets]
    err, zs = held_out(fits), []
    for _ in range(MAX_SOURCES):
        starts = [_best_disc(d.affected[s] - _model(p, *take(s)), *take(s), box) for s, p in zip(search, fits)]
        if any(s is None for s in starts):
            break
        new = [_fit(np.concatenate([p, c]), *take(s), d.affected[s]) for p, c, s in zip(fits, starts, sets)]
        gain = err - (new_err := held_out(new))
        z = float(gain.sum() / (np.sqrt(len(gain)) * gain.std() + 1e-9))
        if z < MIN_Z:
            break
        fits, err = new, new_err
        zs.append(z)

    out = []
    last = fits[-1][2:].reshape(-1, 4)
    edge = np.exp(fits[-1][0])
    pull = np.array([_sig(la) * _sig((np.minimum(hor, np.exp(lr)) - np.hypot(d.x - x, d.y - y)) / edge) for x, y, lr, la in last])
    for i, (x, y, lr, la) in enumerate(last):
        # jackknife over aircraft groups; match by distance, as folds may find sources in another order
        xy = []
        for p in fits[:-1]:
            s = p[2:].reshape(-1, 4)[:, :2]
            xy.append(s[np.argmin(np.hypot(s[:, 0] - x, s[:, 1] - y))])
        xy = np.array(xy)
        dev = xy - xy.mean(0)
        cov = (FOLDS - 1) / FOLDS * dev.T @ dev
        own = (pull.argmax(0) == i) & (pull[i] > _sig(la) / 2) & (d.affected == 1)
        lat, lon = d.to_latlon(x, y)
        out.append(dict(lat=float(lat), lon=float(lon), rp_km=float(np.exp(lr)), strength=float(_sig(la)), z=zs[i],
                        r95_km=ellipse(cov)[0],
                        n_aircraft=len(np.unique(ac[own]))))
    return out


def good(s, bbox):
    """Gates for one window's estimate: enough aircraft, strong enough, a stable position, inside the region."""
    return (s["n_aircraft"] >= MIN_AIRCRAFT and s["strength"] >= MIN_STRENGTH and s["r95_km"] <= MAX_R95_KM
            and bbox[0] <= s["lat"] <= bbox[1] and bbox[2] <= s["lon"] <= bbox[3])


def link(windows, days=None):
    """Group estimates from different windows into sources seen in at least MIN_WINDOWS of them, and, when the
    windows come from several days (days: one label per window), on at least MIN_DAYS of those days.

    windows: one list of estimates per window. Position: mean weighted by 1/r95². Radius: the larger of
    the best single window's r95 and the distance to the furthest member, so disagreement widens it.
    Unscaled: `refine` makes the final position and radius.
    """
    left = sorted(((s, w) for w, ss in enumerate(windows) for s in ss), key=lambda t: t[0]["r95_km"])
    out = []
    while left:
        seed = left[0][0]
        group = {}
        for s, w in sorted(left, key=lambda t: ground_km(seed["lat"], seed["lon"], t[0]["lat"], t[0]["lon"])):
            if w not in group and ground_km(seed["lat"], seed["lon"], s["lat"], s["lon"]) <= LINK_KM:
                group[w] = s
        left = [t for t in left if not any(t[0] is g for g in group.values())]
        if len(group) < MIN_WINDOWS or (days and len({days[w] for w in group}) < MIN_DAYS):
            continue
        g = list(group.values())
        wt = np.array([1 / max(s["r95_km"], 1.0) ** 2 for s in g])
        lat, lon = (float(np.average([s[k] for s in g], weights=wt)) for k in ("lat", "lon"))
        out.append(dict(lat=lat, lon=lon, windows=sorted(group), n_aircraft=max(s["n_aircraft"] for s in g),
                        r95_km=float(max(min(s["r95_km"] for s in g), max(ground_km(lat, lon, s["lat"], s["lon"]) for s in g)))))
    return out


def cells(lat, lon):
    return list(zip(np.floor(np.asarray(lat) / COVER_DEG).astype(int).tolist(), np.floor(np.asarray(lon) / COVER_DEG).astype(int).tolist()))


def mlat_cover(parquet, mlat=None):
    """Cells where any aircraft was tracked by MLAT that day, so one that lost GPS would still be seen."""
    t = pq.read_table(parquet, columns=["lat", "lon", "source"])
    t = t.filter(pc.equal(t.column("source"), "mlat"))
    out = set(cells(t.column("lat"), t.column("lon")))
    if mlat:
        t = pq.read_table(mlat, columns=["lat", "lon"])
        out |= set(cells(t.column("lat"), t.column("lon")))
    return out


def _logit(a):
    a = np.clip(a, 0.01, 0.99)
    return np.log(a / (1 - a))


def refine(found, windows, data, cover):
    """One position per found source, fitted to every window it was seen in, with a fresh jackknife radius.

    windows: all estimates per window; data: the matching localize.Data (or None); cover: mlat_cover() for each window.
    Range, strength, edge and background stay free per window, and a window's other sources are fitted along.
    A jammed aircraft is visible with probability v (1 in `cover`, a fitted v0 elsewhere), so the share of
    VISIBLE aircraft that are affected is P v / (1 - P + P v).
    """
    if not found:
        return []
    lat0, lon0 = (np.mean([f[k] for f in found]) for k in ("lat", "lon"))
    # x is in equator km: the region spans 10 degrees of latitude, so each distance uses the cosine at its own mid-latitude
    xy = lambda lat, lon: ((lon - lon0) * KM_PER_DEG, (lat - lat0) * KM_PER_DEG)
    cos_at = lambda y: np.cos(np.radians(lat0 + y / KM_PER_DEG))
    # p = [logit v0, x, y per found source, then per window: log s, logit b, (log R, logit a) per found, (x, y, log R, logit a) per other]
    p0, lo, hi, scale, parts = [], [], [], [], []

    def add(vals, low, high, sc):
        for a, b in zip((p0, lo, hi, scale), (vals, low, high, sc)):
            a.extend(b)
        return len(p0) - len(vals)

    reach = lambda s: add([np.log(s["rp_km"]), _logit(s["strength"])], [np.log(20), -3], [np.log(MAX_RP_KM), 6], [1, 1])
    place = lambda s: add(xy(s["lat"], s["lon"]), [-np.inf] * 2, [np.inf] * 2, [50, 50])
    add([-1.0], [-5], [5], [1])
    at = [place(f) for f in found]
    for w, d in enumerate(data):
        left, terms = list(windows[w]), []
        edge = None
        for i, f in enumerate(found):
            if w in f["windows"]:
                s = min(left, key=lambda s: ground_km(f["lat"], f["lon"], s["lat"], s["lon"]))
                left.remove(s)
                edge = add([np.log(10), -4.0], [np.log(MIN_S_KM), -8], [np.log(60), 0], [1, 1]) if edge is None else edge
                terms.append((at[i], reach(s)))
        if not terms:
            continue
        terms += [(place(s), reach(s)) for s in left]
        lat, lon = d.to_latlon(d.x, d.y)
        seen = np.array([c in cover[w] for c in cells(lat, lon)], float)
        parts.append((edge, terms, *xy(lat, lon), horizon_km(JAMMER_H_M, d.alt_m), seen, d.affected, d.aircraft))
    lo, hi = np.array(lo, float), np.array(hi, float)
    ids = np.unique(np.concatenate([q[-1] for q in parts]))
    fold = np.random.default_rng(0).permutation(len(ids)) % FOLDS
    folds = [fold[np.searchsorted(ids, q[-1])] for q in parts]

    def fit(start, k=None):
        use = [(q[0], q[1], *(a[f != k] for a in q[2:7])) for q, f in zip(parts, folds)]

        def both(p):
            rs, js = [], []
            v0 = _sig(p[0])
            for e, terms, x, y, hor, seen, aff in use:
                s, jac = np.exp(p[e]), np.zeros((len(x), len(p)))
                clear, bg = np.full(len(x), 1 - _sig(p[e + 1])), _sig(p[e + 1])  # probability of no jamming
                slopes = []
                for c, r in terms:
                    mid = np.radians(lat0 + (y + p[c + 1]) / 2 / KM_PER_DEG)
                    dx, dy, rp, a = (x - p[c]) * np.cos(mid), y - p[c + 1], np.exp(p[r]), _sig(p[r + 1])
                    turn = (x - p[c]) * np.sin(mid) * np.radians(0.5) / KM_PER_DEG  # -d(dx)/d(source y)
                    dist = np.hypot(dx, dy) + 1e-6
                    z = (np.minimum(hor, rp) - dist) / s
                    g = _sig(z)
                    one = 1 - a * g
                    clear *= one
                    slopes.append((c, r, a * g * (1 - g) / one, dx * np.cos(mid) / dist / s, (dy + dx * turn) / dist / s, (rp < hor) * rp / s, z, g * a * (1 - a) / one))
                jac[:, e + 1] = bg * clear
                for c, r, u, ux, uy, ur, z, ua in slopes:  # d(probability of jamming)
                    u, ua = u * clear, ua * clear
                    jac[:, c] += u * ux
                    jac[:, c + 1] += u * uy
                    jac[:, r] += u * ur
                    jac[:, r + 1] += ua
                    jac[:, e] -= u * z
                v = v0 + (1 - v0) * seen
                den = clear + (1 - clear) * v
                jac *= (v / den ** 2)[:, None]
                jac[:, 0] = (1 - clear) * clear / den ** 2 * (1 - seen) * v0 * (1 - v0)
                rs.append((1 - clear) * v / den - aff)
                js.append(jac)
            return np.concatenate(rs), np.concatenate(js)

        last = {}

        def res(p):
            last["p"], (r, last["j"]) = p.copy(), both(p)
            return r

        jac = lambda p: last["j"] if np.array_equal(last["p"], p) else both(p)[1]
        return least_squares(res, np.clip(start, lo + 1e-6, hi - 1e-6), jac=jac, bounds=(lo, hi), x_scale=scale, max_nfev=60).x

    best = fit(np.array(p0, float))
    jack = np.array([fit(best, k) for k in range(FOLDS)])
    out = []
    for f, c in zip(found, at):
        dev = (jack[:, c:c + 2] - jack[:, c:c + 2].mean(0)) * [cos_at(best[c + 1]), 1]
        spread = max(ellipse((FOLDS - 1) / FOLDS * dev.T @ dev)[0], f["r95_km"])
        out.append({**f, "lat": float(lat0 + best[c + 1] / KM_PER_DEG), "lon": float(lon0 + best[c] / KM_PER_DEG), "r95_km": float(np.hypot(R95_SCALE * spread, R95_FLOOR_KM))})
    return out


def locate(windows, data, bbox, cover, days=None):
    """link, then refine; joins two groups that turn out to be one jammer, drops fits that ran away, and widens
    the radius where another window disagrees."""
    km = lambda a, b: float(ground_km(a["lat"], a["lon"], b["lat"], b["lon"]))
    found = link([[s for s in ss if good(s, bbox)] for ss in windows], days)
    origin = [[f] for f in found]  # the linked groups behind each source
    while True:
        fine = refine(found, windows, data, cover)
        # two groups seen in the same window may be two real neighbours, so those must land much closer to count as one
        twins = [(i, j) for i in range(len(fine)) for j in range(i)
                 if km(fine[i], fine[j]) <= (TWIN_KM if set(fine[i]["windows"]) & set(fine[j]["windows"]) else LINK_KM)]
        if not twins:
            break
        i, j = twins[0]
        a, b = found[i], found[j]
        joined = dict(lat=(a["lat"] + b["lat"]) / 2, lon=(a["lon"] + b["lon"]) / 2, windows=sorted(set(a["windows"]) | set(b["windows"])),
                      n_aircraft=max(a["n_aircraft"], b["n_aircraft"]), r95_km=max(a["r95_km"], b["r95_km"]) + km(a, b) / 2)
        rest = [k for k in range(len(found)) if k not in (i, j)]
        found, origin = [found[k] for k in rest] + [joined], [origin[k] for k in rest] + [origin[i] + origin[j]]
    out = [s for s, o in zip(fine, origin) if min(km(s, f) for f in o) <= LINK_KM
           and bbox[0] <= s["lat"] <= bbox[1] and bbox[2] <= s["lon"] <= bbox[3]]
    for w, ss in enumerate(windows):
        for e in ss:
            if out and good(e, bbox):
                far, s = min(((km(s, e), s) for s in out), key=lambda t: t[0])
                if w not in s["windows"] and far <= DISPUTE_KM:
                    s["r95_km"] = max(s["r95_km"], far)
    return out


def day_windows(pts, kept, t0):
    """One localize.Data per window of the day starting at Unix time t0; None where nobody was jammed.

    Only jamming events count as affected. Points of other kept events are left out: spoofed positions
    are false, and unknown ones are evidence neither way.
    """
    other = kept.filter(pc.not_equal(kept.column("label"), "jamming"))
    skip = set(zip(other.column("icao").to_pylist(), other.column("event_no").to_pylist()))
    if skip:
        pts = pts.filter(pa.array([k not in skip for k in zip(pts.column("icao").to_pylist(), pts.column("event_no").to_pylist())]))
    ts, data = pts.column("ts").to_numpy(), []
    for a in t0 + WINDOW_H * 3600 * np.arange(24 // WINDOW_H):
        data.append(prepare(pts.filter((ts >= a) & (ts < a + WINDOW_H * 3600)), kept, a, a + WINDOW_H * 3600))
    return data


def estimates(data, bbox):
    return [find_sources(d, bbox) if d is not None else [] for d in data]


def day_sources(pts, kept, bbox, t0, cover):
    """(sources, per-window estimates) for the day starting at Unix time t0. cover: mlat_cover() of the day."""
    data = day_windows(pts, kept, t0)
    windows = estimates(data, bbox)
    return locate(windows, data, bbox, [cover] * len(data)), windows


def combine(evidence, bbox):
    """Sources found on several days, each with one position fitted to all of them.

    evidence: {day: (day_windows(), mlat_cover(), estimates())}. A source's `windows` index into the days in order,
    WINDOW_H hours each. A transmitter that moved shows up as two sources or as a wider radius.
    """
    days = [d for d in sorted(evidence) for _ in evidence[d][0]]
    data, windows = ([x for d in sorted(evidence) for x in evidence[d][k]] for k in (0, 2))
    cover = [evidence[d][1] for d in days]
    out = locate(windows, data, bbox, cover, days)
    return [{**s, "days": sorted({days[w] for w in s["windows"]})} for s in out]


def save_evidence(path, data, cover):
    """Keep what a later fit needs from one day: thinned aircraft points and the MLAT cells. No estimates."""
    columns = {k: [] for k in ("window", "lat", "lon", "alt_m", "affected", "aircraft", "ts")}
    for w, d in enumerate(data):
        if d is not None:
            lat, lon = d.to_latlon(d.x, d.y)
            for k, v in zip(columns, (np.full(len(lat), w), lat, lon, d.alt_m, d.affected, d.aircraft, d.ts)):
                columns[k].extend(map(str, v) if k == "aircraft" else v)
    small = dict(window=pa.int8(), lat=pa.float32(), lon=pa.float32(), alt_m=pa.float32(), affected=pa.int8(), aircraft=pa.string(), ts=pa.float64())
    t = pa.table({k: pa.array(v, small[k]) for k, v in columns.items()})
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(t.replace_schema_metadata({"cover": json.dumps(sorted(cover)), "windows": str(len(data))}), path, compression="zstd", compression_level=9)


def load_evidence(path):
    """(day_windows(), mlat_cover()) from a file written by save_evidence."""
    t = pq.read_table(path)
    c = {k: t.column(k).to_numpy(zero_copy_only=False) for k in t.column_names}
    data = []
    for w in range(int(t.schema.metadata[b"windows"])):
        m = c["window"] == w
        data.append(Data(*(c[k][m].astype(float) for k in ("lat", "lon", "alt_m", "affected")), c["aircraft"][m], c["ts"][m]) if m.any() else None)
    return data, {tuple(x) for x in json.loads(t.schema.metadata[b"cover"])}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("parquet", type=Path)
    a = ap.parse_args()
    be_gentle()
    region, day = a.parquet.parent.name, a.parquet.stem
    mlat = mlat_file(a.parquet)
    _, kept, pts = region_day(a.parquet, mlat)
    t0 = dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp()
    bbox, cover = REGIONS[region], mlat_cover(a.parquet, mlat)
    data = day_windows(pts, kept, t0)
    windows = estimates(data, bbox)
    found = locate(windows, data, bbox, [cover] * len(data))
    store = Path("data/evidence") / region
    save_evidence(store / f"{day}.parquet", data, cover)
    evidence = {day: (data, cover, windows)}
    for back in range(1, COMBINE_DAYS):
        earlier = str(dt.date.fromisoformat(day) - dt.timedelta(days=back))
        if (store / f"{earlier}.parquet").exists():
            d, c = load_evidence(store / f"{earlier}.parquet")
            evidence[earlier] = (d, c, estimates(d, bbox))
    combined = {"days": sorted(evidence), "sources": combine(evidence, bbox)} if len(evidence) > 1 else None
    out = Path("data/sources") / region / f"{day}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"region": region, "day": day, "sources": found, "windows": windows, "combined": combined}, indent=1),
                   encoding="utf-8", newline="\n")
    # counts only: workflow logs are public, positions go through export's policy
    print(json.dumps({"region": region, "day": day, "sources": len(found), "window_estimates": [len(w) for w in windows],
                      "combined_days": len(evidence), "combined_sources": len(combined["sources"]) if combined else None}))


if __name__ == "__main__":
    main()
