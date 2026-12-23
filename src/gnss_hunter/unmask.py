"""Recover where spoofed aircraft really flew, from what they measure without GPS.

A spoofed aircraft broadcasts a false position, but its airspeed comes from air pressure and its heading from a
compass or gyros, and it keeps sending both. Between the last genuine position before the spoofing and the first one
after it, this module adds up airspeed and heading (dead reckoning) and lets a slowly changing wind close the gap.
`scripts/unmask_eval.py` measures the error; docs/validation.md has the results and limits.
Needs Parquet files written since the ias, mach and mag_heading columns were added.
"""

import numpy as np

from gnss_hunter.aggregate import region_day
from gnss_hunter.detect import PARAMS, connect
from gnss_hunter.geo import FT, KM_PER_DEG, ground_km, horizon_km

KT = 1.852 / 3600  # km/s in one knot
STEP_S = 5
SIDE_S = 90  # use air data up to this long outside the gap, so both ends are covered
EPISODE_GAP_S = 1200  # false positions further apart than this are separate episodes
MAX_GAP_S = 5400  # beyond this the genuine positions are too far apart to be one stretch
MIN_SHARED = PARAMS["SHARED_RUN"]


def isa_kelvin(ft):
    return np.maximum(288.15 - 0.0019812 * np.asarray(ft, float), 216.65)


def mach_from_ias(ias, ft):
    """Mach number from indicated airspeed (kt) and pressure altitude; the pressure ratio needs no temperature."""
    ft = np.asarray(ft, float)
    delta = np.where(ft < 36089, (1 - 6.87559e-6 * np.minimum(ft, 36089)) ** 5.25588, 0.22336 * np.exp(-(ft - 36089) / 20806))
    qc = (1 + 0.2 * (np.asarray(ias, float) / 661.47) ** 2) ** 3.5 - 1
    return np.sqrt(5 * ((qc / delta + 1) ** (2 / 7) - 1))


def tas_kt(mach, ft, warmer_k=0.0):
    return 38.967854 * mach * np.sqrt(isa_kelvin(ft) + warmer_k)


def load(parquet_path, mlat_path=None):
    """All airborne points of eligible aircraft, as a list of {column: array} dicts, one per aircraft.

    Added columns: stale (not a fresh ADS-B position), nic (carried forward 120 s), shared (one of the crowd claiming
    one spot), hit (aircraft has any event that day), odd (has one that is not plain jamming).
    """
    events, _, pts = region_day(parquet_path, mlat_path)
    with connect() as con:
        con.register("ev", events)
        con.register("pts", pts)
        q = con.execute(f"""
            with a as (select * from read_parquet($path) where on_ground is not true
                       qualify row_number() over (partition by icao, ts order by source, lat, lon) = 1)
            select a.icao, a.ts, a.lat, a.lon, a.alt_baro::double as alt, a.gs::double as gs, a.track::double as track,
                coalesce(a.flags & 1, 0) = 1 or coalesce(a.source not like 'adsb%', true) as stale,
                last_value(a.nic ignore nulls) over (partition by a.icao order by a.ts
                    range between {PARAMS['FFILL_S']} preceding and current row)::double as nic,
                a.ias::double as ias, a.mach::double as mach, a.tas::double as tas,
                a.mag_heading::double as mag, a.true_heading::double as true_hdg,
                p.shared, a.icao in (select icao from ev) as hit,
                a.icao in (select icao from ev where label <> 'jamming') as odd
            from a join pts p using (icao, ts) order by a.icao, a.ts""", {"path": str(parquet_path)}).fetchnumpy()
    q = {k: np.ma.filled(v, np.nan) if np.ma.isMA(v) and v.dtype.kind == "f" else np.ma.getdata(v) for k, v in q.items()}
    cuts = np.flatnonzero(q["icao"][1:] != q["icao"][:-1]) + 1
    return [{k: v[ix] for k, v in q.items()} for ix in np.split(np.arange(len(q["ts"])), cuts)]


def calibrate(aircraft):
    """(magnetic declination as a plane in lat/lon, degrees C above the standard atmosphere), from aircraft never spoofed."""
    col = lambda k: np.concatenate([a[k] for a in aircraft if not a["odd"].any()])
    lat, lon, mag, true, tas, mach, alt = map(col, ("lat", "lon", "mag", "true_hdg", "tas", "mach", "alt"))
    ok = np.isfinite(mag) & np.isfinite(true) & (col("nic") >= PARAMS["GOOD_NIC"])
    diff = (true[ok] - mag[ok] + 180) % 360 - 180
    plane = np.linalg.lstsq(np.c_[np.ones(ok.sum()), lat[ok], lon[ok]], diff, rcond=None)[0]
    ok = np.isfinite(tas) & (mach > 0.4) & np.isfinite(alt)
    return plane, float(np.median((tas[ok] / (38.967854 * mach[ok])) ** 2 - isa_kelvin(alt[ok])))


def genuine(a):
    """Which points are trusted positions: good integrity, not in a crowd, a ground speed that fits the airspeed, and
    at least 4 in a row that move the way they say they move."""
    t, ok = a["ts"], np.isfinite(a["alt"])
    out = np.zeros(len(t), bool)
    if not ok.any():
        return out
    tas = tas_kt(mach_from_ias(a["ias"], np.interp(t, t[ok], a["alt"][ok])), np.interp(t, t[ok], a["alt"][ok]))
    f = np.isfinite(tas)
    tas = np.interp(t, t[f], tas[f]) if f.any() else np.full(len(t), np.nan)
    c = ((a["nic"] >= PARAMS["GOOD_NIC"]) & ~a["stale"] & ~a["shared"] & np.isfinite(a["track"]) & (a["gs"] > 90)
         & ~(np.abs(a["gs"] - tas) > np.maximum(0.4 * tas, 120)))
    ix = np.flatnonzero(c)
    if len(ix) < 4:
        return out
    v, dt = velocity(a, ix), np.diff(t[ix])
    step = np.c_[np.diff(a["lon"][ix]) * KM_PER_DEG * np.cos(np.radians(a["lat"][ix][:-1])), np.diff(a["lat"][ix]) * KM_PER_DEG]
    moves = (dt <= 60) & (np.hypot(*(step - (v[1:] + v[:-1]) / 2 * dt[:, None]).T) < 1 + 0.02 * dt)
    run = np.r_[0, np.cumsum(~moves)]
    out[ix] = np.bincount(run)[run] >= 4
    return out


def velocity(a, i):
    """Reported ground velocity, km/s east and north."""
    r = np.radians(a["track"][i])
    return (np.array([np.sin(r), np.cos(r)]) * a["gs"][i] * KT).T


def rebuild(a, i0, i1, cal):
    """Path of one aircraft between points i0 and i1, using no position, ground speed or track in between.

    Returns None without enough air data, else a dict: ts; path (km east/north of point i0); kx (km per degree of
    longitude); silence (longest time without a heading, s); two baselines, line and spline (cubic, uses the velocity
    at both ends); and end offsets before point i1 is used: miss (last known wind) and miss_coast (constant velocity).
    """
    t, plane, warmer = a["ts"], *cal
    near = (t >= t[i0] - SIDE_S) & (t <= t[i1] + SIDE_S)
    alt_ok = near & np.isfinite(a["alt"])
    if not alt_ok.any():
        return None
    alt = np.interp(t, t[alt_ok], a["alt"][alt_ok])
    mach = np.where(a["ias"] > 80, mach_from_ias(a["ias"], alt), a["mach"])
    im, ih = near & np.isfinite(mach), near & np.isfinite(a["mag"])
    if im.sum() < 2 or ih.sum() < 2:
        return None
    T = t[i1] - t[i0]
    g = np.linspace(t[i0], t[i1], max(int(T / STEP_S), 2) + 1)
    f = ((g - t[i0]) / T)[:, None]
    speed = np.interp(g, t[im], tas_kt(mach[im], alt[im], warmer))
    heading = np.interp(g, t[ih], np.unwrap(np.radians(a["mag"][ih] + plane @ [1, a["lat"][i0], a["lon"][i0]])))
    air = np.c_[speed * np.sin(heading), speed * np.cos(heading)] * KT
    v0, v1 = velocity(a, i0), velocity(a, i1)
    wind0, wind1 = v0 - air[0], v1 - air[-1]
    add_up = lambda v: np.r_[[[0, 0]], np.cumsum((v[1:] + v[:-1]) / 2 * np.diff(g)[:, None], 0)]
    kx = KM_PER_DEG * np.cos(np.radians((a["lat"][i0] + a["lat"][i1]) / 2))
    end = np.array([(a["lon"][i1] - a["lon"][i0]) * kx, (a["lat"][i1] - a["lat"][i0]) * KM_PER_DEG])
    flown = add_up(air + wind0 * (1 - f) + wind1 * f)
    heard = np.r_[t[i0], t[ih & (t > t[i0]) & (t < t[i1])], t[i1]]
    return dict(ts=g, kx=kx, silence=float(np.diff(heard).max()), path=flown + (end - flown[-1]) * f, line=f * end,
                spline=(f**3 - 2 * f**2 + f) * T * v0 + (3 * f**2 - 2 * f**3) * end + (f**3 - f**2) * T * v1,
                miss=float(np.hypot(*(add_up(air + wind0)[-1] - end))), miss_coast=float(np.hypot(*(T * v0 - end))))


def episodes(aircraft, cal):
    """Yield (a, shared indices, i0, i1, rebuilt path) for each spoofed stretch; the last three are None if not possible."""
    for a in aircraft:
        s = np.flatnonzero(a["shared"])
        if len(s) < MIN_SHARED:
            continue
        ok = genuine(a)
        for part in np.split(s, np.flatnonzero(np.diff(a["ts"][s]) > EPISODE_GAP_S) + 1):
            if len(part) < MIN_SHARED:
                continue
            before, after = np.flatnonzero(ok[:part[0]]), np.flatnonzero(ok[part[-1]:])
            if len(before) and len(after):
                i0, i1 = before[-1], part[-1] + after[0]
                r = rebuild(a, i0, i1, cal) if a["ts"][i1] - a["ts"][i0] < MAX_GAP_S else None
                if r is not None:
                    yield a, part, i0, i1, r
                    continue
            yield a, part, None, None, None


def at(r, key, ts):
    """Path `key` of a rebuilt stretch at times ts, km east/north."""
    return np.c_[np.interp(ts, r["ts"], r[key][:, 0]), np.interp(ts, r["ts"], r[key][:, 1])]


def mast_needed_m(lat, lon, fixes):
    """Lowest antenna height at each lat/lon from which one ground transmitter reaches every fix over the horizon.

    fixes: rows of (lat, lon, altitude ft, position error km); the error is given to the transmitter's advantage.
    """

    h = np.zeros(np.shape(lat))
    for la, lo, ft, err in fixes:
        short = np.maximum(ground_km(lat, lon, la, lo) - err, 0) - horizon_km(0, max(ft, 0) * FT)
        h = np.maximum(h, (np.maximum(short, 0) / 4.12) ** 2)
    return h
