import numpy as np

from gnss_hunter.geo import KM_PER_DEG, ground_km
from gnss_hunter.unmask import KT, mach_from_ias, mast_needed_m, rebuild, tas_kt


def flight(false_from=60, false_to=540):
    """10 min at FL350, turning right through 90 degrees, in a 40 kt west wind. GPS says it is parked in between."""
    t = np.arange(0, 601, 5.0)
    hdg = np.clip((t - 200) / 200, 0, 1) * 90  # true heading, north to east
    tas = 460.0
    v = np.c_[tas * np.sin(np.radians(hdg)) + 40, tas * np.cos(np.radians(hdg))]
    pos = np.r_[[[0, 0]], np.cumsum((v[1:] + v[:-1]) / 2 * 5 * KT, 0)]
    lat = 30 + pos[:, 1] / KM_PER_DEG
    lon = 45 + pos[:, 0] / (KM_PER_DEG * np.cos(np.radians(30 + pos[-1, 1] / KM_PER_DEG / 2)))
    fake = (t > false_from) & (t < false_to)
    a = dict(ts=t, alt=np.full(len(t), 35000.0), mag=hdg - 4.0, ias=np.full(len(t), np.nan), mach=np.full(len(t), tas / tas_kt(1, 35000)),
             lat=np.where(fake, 31.7, lat), lon=np.where(fake, 36.0, lon), gs=np.where(fake, 0.7, np.hypot(*v.T)),
             track=np.where(fake, 0, np.degrees(np.arctan2(v[:, 0], v[:, 1]))))
    return a, pos, np.flatnonzero(t == false_from)[0], np.flatnonzero(t == false_to)[0]


CAL = np.array([4.0, 0, 0]), 0.0


def test_turn_during_spoofing_is_recovered():
    a, pos, i, j = flight()
    r = rebuild(a, i, j, CAL)
    truth = pos[i:j + 1] - pos[i]
    err = lambda k: np.hypot(*(np.c_[[np.interp(a["ts"][i:j + 1], r["ts"], r[k][:, c]) for c in (0, 1)]].T - truth).T).max()
    assert err("path") < 0.5 and r["miss"] < 0.5
    assert err("line") > 10 and err("spline") > 3


def test_false_positions_in_between_do_not_matter():
    a, _, i, j = flight()
    b = {k: v.copy() for k, v in a.items()}
    for k in ("lat", "lon", "gs", "track"):
        b[k][i + 1:j] = 12.3
    np.testing.assert_array_equal(rebuild(a, i, j, CAL)["path"], rebuild(b, i, j, CAL)["path"])


def test_no_heading_no_path():
    a, _, i, j = flight()
    assert rebuild(dict(a, mag=np.full(len(a["ts"]), np.nan)), i, j, CAL) is None


def test_mach_from_ias():
    assert abs(mach_from_ias(661.47, 0) - 1) < 1e-6
    assert abs(mach_from_ias(272, 35000) - 0.80) < 0.01  # standard conversion tables


def test_mast_needed():
    # an aircraft at 0 ft 41.2 km away needs a 100 m mast; one overhead needs none
    lat = 30 + 41.2 / KM_PER_DEG
    assert abs(mast_needed_m(30.0, 45.0, [(lat, 45.0, 0, 0)]) - 100) < 0.5
    assert mast_needed_m(30.0, 45.0, [(30.0, 45.0, 1000, 0)]) == 0
    assert ground_km(30.0, 45.0, lat, 45.0) > 41
