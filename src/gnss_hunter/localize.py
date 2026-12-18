"""Estimate a jammer's position from which aircraft were and were not affected, with uncertainty.

Model: a ground jammer at (x, y) with an assumed mast of JAMMER_H_M affects an aircraft at
ground distance d and altitude h when d < R(h) = min(radio horizon(JAMMER_H_M, h), Rp), where
Rp is the jammer's unknown power-limited range. Two estimators:

  fit_nls      nonlinear least squares on every (thinned) point: affected = 1 / 0 against a
               logistic of (R(h) - d) / s. Unknowns x, y, Rp, s. Uses affected and unaffected aircraft.
  fit_horizon  radio-horizon fit on boundary crossings: where an aircraft switches between
               affected and unaffected, it is at distance R(h) from the jammer. Unknowns x, y, Rp.
               This is the idea behind "Jammer on the Horizon" (Schafer et al.).

Uncertainty: `cov` from the least-squares Jacobian (assumes independent points), and
`bootstrap()` which refits on aircraft resampled with replacement (points of one aircraft are
correlated, so resampling whole aircraft is the honest unit). Positions are in km on a local
equirectangular projection around the affected points' centroid.
"""

import numpy as np
from scipy.optimize import least_squares

from gnss_hunter.inject import horizon_km

JAMMER_H_M = 10.0
MIN_S_KM = 2.0  # floor on the logistic edge width; a perfectly sharp fit makes residuals and covariance collapse to 0
MAX_GAP_S = 180  # consecutive points further apart in time than this are not a boundary crossing
EDGE_GUARD_S = 900  # crossings this close to the cluster's start/end are the jammer switching, not its reach
FT = 0.3048
KM_PER_DEG = 111.195


class Data:
    """Thinned points of one cluster, projected to km. affected is 0/1."""

    def __init__(self, lat, lon, alt_m, affected, aircraft, ts):
        self.lat0, self.lon0 = float(np.mean(lat[affected == 1])), float(np.mean(lon[affected == 1]))
        self.coslat = np.cos(np.radians(self.lat0))
        self.x = (lon - self.lon0) * KM_PER_DEG * self.coslat
        self.y = (lat - self.lat0) * KM_PER_DEG
        self.alt_m, self.affected, self.aircraft, self.ts = alt_m, affected.astype(float), aircraft, ts
        self.t0, self.t1 = None, None  # cluster time window, set by prepare()

    def to_latlon(self, x, y):
        return self.lat0 + y / KM_PER_DEG, self.lon0 + x / (KM_PER_DEG * self.coslat)

    def subset(self, idx):
        d = object.__new__(Data)
        d.__dict__ = {**self.__dict__, **{k: getattr(self, k)[idx] for k in ("x", "y", "alt_m", "affected", "aircraft", "ts")}}
        return d


def prepare(pts, kept, t0, t1, thin_s=60):
    """Build Data from detect.points() output and kept events, for times in [t0, t1].

    Keeps one point per aircraft per thin_s seconds; a point is affected if its event was kept.
    Returns None if no point is affected.
    """
    keep = {(a, e) for a, e in zip(kept.column("icao").to_pylist(), kept.column("event_no").to_pylist())}
    pts = pts.sort_by([("icao", "ascending"), ("ts", "ascending")])  # thinning keeps the first point per slot
    cols = {k: pts.column(k).to_pylist() for k in ("icao", "ts", "lat", "lon", "event_no", "alt_baro")}
    seen, rows = set(), []
    for a, t, la, lo, e, alt in zip(*cols.values()):
        if not (t0 <= t <= t1) or alt is None:
            continue
        slot = (a, int(t // thin_s))
        if slot in seen:
            continue
        seen.add(slot)
        rows.append((la, lo, alt * FT, (a, e) in keep, a, t))
    if not any(r[3] for r in rows):  # no affected points: nothing to locate
        return None
    la, lo, h, aff, ac, ts = map(np.array, zip(*rows))
    d = Data(la, lo, h, aff.astype(int), ac, ts.astype(float))
    d.t0, d.t1 = t0, t1
    return d


def _reach(rp, alt_m):
    return np.minimum(horizon_km(JAMMER_H_M, alt_m), rp)


def fit_nls(d, init=None):
    """Logistic boundary fit. Returns dict(x, y, rp_km, s_km, cov) or None if it cannot fit."""
    if d.affected.sum() < 5 or (1 - d.affected).sum() < 5:
        return None
    if init is None:
        r = np.hypot(d.x[d.affected == 1], d.y[d.affected == 1])
        init = (0.0, 0.0, float(np.percentile(r, 90)) + 10, 10.0)
    x0 = np.array([init[0], init[1], np.log(init[2]), np.log(max(init[3], MIN_S_KM * 1.01))])

    def res(p):
        dist = np.hypot(d.x - p[0], d.y - p[1])
        z = np.clip((_reach(np.exp(p[2]), d.alt_m) - dist) / np.exp(p[3]), -50, 50)
        return d.affected - 1 / (1 + np.exp(-z))

    sol = least_squares(res, x0, x_scale=[50, 50, 1, 1], bounds=([-np.inf] * 3 + [np.log(MIN_S_KM)], [np.inf] * 4))
    return _result(sol, {"rp_km": float(np.exp(sol.x[2])), "s_km": float(np.exp(sol.x[3]))})


def crossings(d):
    """Midpoints where an aircraft switches between affected and unaffected (consecutive points),
    except near the window edges, where the switch is in time rather than in space."""
    order = np.lexsort((d.ts, d.aircraft))
    a, aff = d.aircraft[order], d.affected[order]
    t = d.ts[order]
    i = np.nonzero((a[1:] == a[:-1]) & (aff[1:] != aff[:-1]) & (t[1:] - t[:-1] <= MAX_GAP_S))[0]
    j = order[i], order[i + 1]
    if d.t0 is not None:
        tm = (d.ts[j[0]] + d.ts[j[1]]) / 2
        ok = (tm > d.t0 + EDGE_GUARD_S) & (tm < d.t1 - EDGE_GUARD_S)
        j = j[0][ok], j[1][ok]
    return (d.x[j[0]] + d.x[j[1]]) / 2, (d.y[j[0]] + d.y[j[1]]) / 2, (d.alt_m[j[0]] + d.alt_m[j[1]]) / 2


def fit_horizon(d, init=None):
    """Circle fit of boundary crossings to R(h). Returns dict(x, y, rp_km, cov) or None."""
    cx, cy, ch = crossings(d)
    if len(cx) < 4:
        return None
    if init is None:
        init = (float(np.mean(cx)), float(np.mean(cy)), float(np.median(np.hypot(cx - cx.mean(), cy - cy.mean()))) + 10)
    x0 = np.array([init[0], init[1], np.log(init[2])])

    def res(p):
        return np.hypot(cx - p[0], cy - p[1]) - _reach(np.exp(p[2]), ch)

    sol = least_squares(res, x0, x_scale=[50, 50, 1], loss="soft_l1", f_scale=20)
    return _result(sol, {"rp_km": float(np.exp(sol.x[2])), "n_crossings": len(cx)})


def _result(sol, extra):
    n, p = len(sol.fun), len(sol.x)
    sigma2 = 2 * float(sol.cost) / max(n - p, 1)  # robust cost, consistent with the loss-weighted jac
    # pinv: Rp has zero effect when every reach is horizon-limited; that column separates from x, y
    cov = np.linalg.pinv(sol.jac.T @ sol.jac)[:2, :2] * sigma2
    return {"x": float(sol.x[0]), "y": float(sol.x[1]), "cov": cov, **extra}


def bootstrap(fit, d, est, n=30, seed=0):
    """Position covariance (km²) from refitting on aircraft resampled with replacement."""
    rng = np.random.default_rng(seed)
    ac = np.unique(d.aircraft)
    groups = {a: np.nonzero(d.aircraft == a)[0] for a in ac}
    init = (est["x"], est["y"], est["rp_km"]) + ((est["s_km"],) if "s_km" in est else ())
    xy = []
    for _ in range(n):
        draw = rng.choice(ac, len(ac))
        sub = d.subset(np.concatenate([groups[a] for a in draw]))
        sub.aircraft = np.concatenate([[f"{a}#{i}"] * len(groups[a]) for i, a in enumerate(draw)])  # copies are separate aircraft
        r = fit(sub, init=init)
        if r is not None:
            xy.append((r["x"], r["y"]))
    return np.cov(np.array(xy).T) if len(xy) >= 5 else np.full((2, 2), np.nan)


def mahalanobis2(dx, dy, cov):
    """Squared Mahalanobis distance of an error vector under cov; nan if cov is unusable."""
    try:
        e = np.array([dx, dy])
        return float(e @ np.linalg.solve(cov, e))
    except np.linalg.LinAlgError:
        return float("nan")


def ellipse(cov, p=0.95):
    """(semi-major km, semi-minor km, angle deg from east) of the p-probability ellipse."""
    k = -2 * np.log(1 - p)  # chi-square quantile with 2 degrees of freedom
    w, v = np.linalg.eigh(cov)
    return float(np.sqrt(k * w[1])), float(np.sqrt(k * w[0])), float(np.degrees(np.arctan2(v[1, 1], v[0, 1])))
