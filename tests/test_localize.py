import numpy as np
import pytest

from gnss_hunter.inject import Jammer, jam_probability
from gnss_hunter.localize import Data, bootstrap, crossings, ellipse, fit_horizon, fit_nls, mahalanobis2


def synthetic(jlat=56.0, jlon=20.0, rng_km=150, n_tracks=24, seed=0):
    """Straight tracks in random directions through a 6x10 degree box, 60 s spacing."""
    r = np.random.default_rng(seed)
    lat, lon, alt, ac, ts = [], [], [], [], []
    for k in range(n_tracks):
        la0, lo0, hdg = r.uniform(53, 59), r.uniform(15, 25), r.uniform(0, 2 * np.pi)
        h = r.uniform(3000, 11000)
        for i in range(120):  # ~800 km at 450 kt
            lat.append(la0 + 0.06 * i * np.cos(hdg))
            lon.append(lo0 + 0.06 * i * np.sin(hdg) / np.cos(np.radians(56)))
            alt.append(h), ac.append(f"a{k}"), ts.append(60.0 * i)
    lat, lon, alt, ts = map(np.array, (lat, lon, alt, ts))
    p = jam_probability(Jammer(jlat, jlon, range_km=rng_km), lat, lon, alt / 0.3048, ts)
    return Data(lat, lon, alt, (p > 0.5).astype(int), np.array(ac), ts)


def err_km(d, est, jlat=56.0, jlon=20.0):
    la, lo = d.to_latlon(est["x"], est["y"])
    return np.hypot((la - jlat) * 111.2, (lo - jlon) * 111.2 * np.cos(np.radians(56)))


def test_nls_recovers_jammer_and_range():
    d = synthetic()
    est = fit_nls(d)
    assert err_km(d, est) < 10 and est["rp_km"] == pytest.approx(150, rel=0.1)


def test_horizon_fit_recovers_jammer():
    d = synthetic()
    assert len(crossings(d)[0]) >= 4
    assert err_km(d, fit_horizon(d)) < 15


def test_no_unaffected_points_gives_no_fit():
    d = synthetic()
    d.affected[:] = 1
    assert fit_nls(d) is None


def test_bootstrap_covariance_is_finite_and_positive():
    d = synthetic()
    cov = bootstrap(fit_nls, d, fit_nls(d), n=10)
    assert np.all(np.isfinite(cov)) and np.all(np.linalg.eigvalsh(cov) > 0)


def test_ellipse_and_mahalanobis():
    cov = np.diag([4.0, 1.0])
    a, b, ang = ellipse(cov, 0.95)
    assert a == pytest.approx(2 * np.sqrt(5.991), rel=1e-3) and b == pytest.approx(np.sqrt(5.991), rel=1e-3)
    assert abs(ang) % 180 == pytest.approx(0, abs=1e-6)
    assert mahalanobis2(2.0, 1.0, cov) == pytest.approx(2.0)


def test_bootstrap_copies_keep_their_own_crossings():
    from gnss_hunter.localize import bootstrap as _b  # noqa: F401
    d = synthetic()
    n = len(crossings(d)[0])
    idx = np.r_[np.arange(len(d.x)), np.arange(len(d.x))]
    sub = d.subset(idx)
    sub.aircraft = np.r_[d.aircraft, np.char.add(d.aircraft.astype(str), "#2")]
    assert len(crossings(sub)[0]) == 2 * n


def test_sharp_boundary_does_not_collapse_covariance():
    est = fit_nls(synthetic())
    assert est["s_km"] >= 2.0 - 1e-9 and np.sqrt(np.trace(est["cov"])) > 0.05


def test_crossing_needs_consecutive_points_close_in_time():
    d = synthetic()
    d.ts = d.ts * 10  # 600 s spacing: no pair is close enough
    assert len(crossings(d)[0]) == 0
