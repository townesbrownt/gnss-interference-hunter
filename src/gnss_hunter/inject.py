"""Plant synthetic jammers with known positions into real traffic, for measuring the detector and localization.

Two steps, both on a region-day table with the ingest schema:
  clean()   make every eligible aircraft look healthy, so the real interference in the data
            does not mix with the synthetic truth: MLAT points of ADS-B aircraft go back to
            ADS-B, and reported integrity is set to good values (nic 8, rc 186 m, nac_p 9).
            Positions, times and traffic density stay real.
  inject()  for each point inside a jammer's reach while it is on, either drop the ADS-B
            position (source becomes MLAT, integrity null) with probability dropout_prob, or
            keep it with collapsed integrity (nic 0, rc 0, nac_p 0).
Reach model: an aircraft is jammed when its ground distance to the jammer is below both the
radio horizon (4/3-earth: 4.12 * (sqrt(h_jammer) + sqrt(h_aircraft)) km, heights in m) and the
jammer's power-limited range. An optional soft edge makes the boundary probabilistic.
"""

import math
from dataclasses import dataclass

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from gnss_hunter.geo import FT, KM_PER_DEG, ground_km, horizon_km

GOOD = dict(nic=8, rc=186, nac_p=9)


@dataclass
class Jammer:
    lat: float
    lon: float
    height_m: float = 10.0
    range_km: float = 200.0  # power-limited reach
    t_on: float | None = None  # Unix s; None = whole day
    t_off: float | None = None
    edge_km: float = 0.0  # 0 = hard edge; else logistic roll-off width
    dropout_prob: float = 0.9  # 90% of affected points in real 2026-12-15 Baltic events were MLAT dropouts


def jam_probability(j, lat, lon, alt_ft, ts):
    """Probability each point is jammed by j (0 or 1 with a hard edge)."""
    alt_m = np.nan_to_num(alt_ft, nan=0.0) * FT
    reach = np.minimum(horizon_km(j.height_m, alt_m), j.range_km)
    d = ground_km(j.lat, j.lon, lat, lon)
    p = (d < reach).astype(float) if j.edge_km == 0 else 1 / (1 + np.exp(np.clip((d - reach) / j.edge_km, -50, 50)))
    on = np.ones_like(d, dtype=bool)
    if j.t_on is not None:
        on &= ts >= j.t_on
    if j.t_off is not None:
        on &= ts < j.t_off
    return np.where(on, p, 0.0)


def _col(t, name, dtype=float):
    return t.column(name).to_numpy(zero_copy_only=False).astype(dtype)


def clean(t):
    """Return t with eligible aircraft made healthy (see module doc)."""
    nic = pc.fill_null(t.column("nic"), -1).to_numpy(zero_copy_only=False)
    icao = t.column("icao").to_numpy(zero_copy_only=False)
    eligible_set = {a for a, n in zip(icao, nic) if n >= 7}
    eligible = np.array([a in eligible_set for a in icao])
    src = np.array(t.column("source").to_pylist(), dtype=object)
    src[eligible & (src == "mlat")] = "adsb_icao"
    t = t.set_column(t.schema.get_field_index("source"), "source", pa.array(src, pa.string()))
    for k, v in GOOD.items():
        col = t.column(k)
        new = pc.if_else(pa.array(eligible & ~pc.is_null(col).to_numpy(zero_copy_only=False)), pa.scalar(v, col.type), col)
        t = t.set_column(t.schema.get_field_index(k), k, new)
    return t


def inject(t, jammers, seed=0):
    """Return (table with jamming applied, boolean array of points that were jammed)."""
    rng = np.random.default_rng(seed)
    lat, lon, ts = _col(t, "lat"), _col(t, "lon"), _col(t, "ts")
    alt = np.array([math.nan if a is None else a for a in t.column("alt_baro").to_pylist()])
    p_none = np.ones(len(lat))
    num = np.zeros(len(lat))
    den = np.zeros(len(lat))
    for j in jammers:
        pj = jam_probability(j, lat, lon, alt, ts)
        p_none *= 1 - pj
        num += pj * j.dropout_prob
        den += pj
    jammed = rng.random(len(lat)) < 1 - p_none
    drop_share = np.divide(num, den, out=np.zeros_like(num), where=den > 0)
    drop = jammed & (rng.random(len(lat)) < drop_share)
    eligible_src = np.array([s is not None and s.startswith("adsb") for s in t.column("source").to_pylist()])
    jammed &= eligible_src  # MLAT-only aircraft carry no GNSS position to lose
    drop &= jammed
    src = np.array(t.column("source").to_pylist(), dtype=object)
    src[drop] = "mlat"
    t = t.set_column(t.schema.get_field_index("source"), "source", pa.array(src, pa.string()))
    for k in ("nic", "rc", "nac_p"):
        col = t.column(k)
        # only sampled values collapse; null stays null, as readsb reports integrity only every ~27 s
        sampled = ~pc.is_null(col).to_numpy(zero_copy_only=False)
        new = pc.if_else(pa.array(drop), pa.scalar(None, col.type), pc.if_else(pa.array(jammed & sampled), pa.scalar(0, col.type), col))
        t = t.set_column(t.schema.get_field_index(k), k, new)
    return t, jammed


@dataclass
class Spoofer:
    """Falsifies the GNSS positions of aircraft in reach; integrity stays good (the receiver is fooled).

    By default each position moves by a fixed offset. With a target, every aircraft reports that one spot, standing
    still. With drift_s, the false position leaves the true one gradually over that many seconds (drag-off).
    """

    lat: float
    lon: float
    range_km: float = 150.0
    t_on: float | None = None
    t_off: float | None = None
    offset_km: float = 50.0
    bearing_deg: float = 90.0
    target: tuple[float, float] | None = None
    drift_s: float = 0.0


def spoof(t, spoofers, mlat_every=3, mlat_noise_km=0.6, seed=0):
    """Return (table with spoofed positions, spoofed mask, synthetic MLAT table at the true positions).

    MLAT fixes are taken for every mlat_every-th fresh ADS-B point, 1 s earlier, with Gaussian noise
    (0.6 km: the median ADS-B vs MLAT distance on 2026-12-15).
    """
    rng = np.random.default_rng(seed)
    lat, lon, ts = _col(t, "lat"), _col(t, "lon"), _col(t, "ts")
    alt = np.array([math.nan if a is None else a for a in t.column("alt_baro").to_pylist()])
    adsb = np.array([s is not None and s.startswith("adsb") for s in t.column("source").to_pylist()])
    icao, gs = np.array(t.column("icao").to_pylist()), _col(t, "gs")
    new_lat, new_lon, hit = lat.copy(), lon.copy(), np.zeros(len(lat), dtype=bool)
    for s in spoofers:
        reach = Jammer(s.lat, s.lon, range_km=s.range_km, t_on=s.t_on, t_off=s.t_off)
        m = adsb & ~hit & (jam_probability(reach, lat, lon, alt, ts) > 0.5)
        b = np.radians(s.bearing_deg)
        if s.target:
            north, east = s.target[0] - lat[m], s.target[1] - lon[m]
            gs[m] = 0
        else:
            north = s.offset_km * np.cos(b) / KM_PER_DEG
            east = s.offset_km * np.sin(b) / (KM_PER_DEG * np.cos(np.radians(lat[m])))
        part = 1.0
        if s.drift_s:
            _, who = np.unique(icao[m], return_inverse=True)
            caught = np.full(who.max(initial=-1) + 1, np.inf)
            np.minimum.at(caught, who, ts[m])
            part = np.minimum(1, (ts[m] - caught[who]) / s.drift_s)
        new_lat[m] += part * north
        new_lon[m] += part * east
        hit |= m
    out = t.set_column(t.schema.get_field_index("lat"), "lat", pa.array(new_lat))
    out = out.set_column(out.schema.get_field_index("lon"), "lon", pa.array(new_lon))
    if any(s.target for s in spoofers):
        out = out.set_column(out.schema.get_field_index("gs"), "gs", pa.array(gs, t.schema.field("gs").type, from_pandas=True))
    k = np.nonzero(adsb)[0][::mlat_every]
    noise = rng.normal(0, mlat_noise_km / 1.1774, (2, len(k))) / KM_PER_DEG  # 2-D median of the error = mlat_noise_km
    mlat = pa.table({
        "icao": t.column("icao").take(pa.array(k)),
        "ts": pa.array(ts[k] - 1),
        "lat": pa.array(lat[k] + noise[0]),
        "lon": pa.array(lon[k] + noise[1] / np.cos(np.radians(lat[k]))),
        "flags": pa.array(np.zeros(len(k), dtype=np.int16)),
    })
    return out, hit, mlat
