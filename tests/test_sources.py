import numpy as np

from gnss_hunter.inject import ground_km
from gnss_hunter.localize import Data
from gnss_hunter.sources import cells, find_sources, link, refine

BOX = (52.5, 60.0, 14.0, 28.0)


def traffic(jammers, n_aircraft=160, n_pts=40, seed=0):
    """Straight tracks at 10 km altitude; a point is affected inside any jammer's range (lat, lon, km)."""
    rng = np.random.default_rng(seed)
    a, b = (np.stack([rng.uniform(52.5, 60, n_aircraft), rng.uniform(14, 28, n_aircraft)], 1) for _ in range(2))
    f = np.linspace(0, 1, n_pts)[None, :, None]
    p = (a[:, None] * (1 - f) + b[:, None] * f).reshape(-1, 2)
    aff = np.zeros(len(p), dtype=int)
    for la, lo, r in jammers:
        aff |= ground_km(la, lo, p[:, 0], p[:, 1]) < r
    ac = np.repeat(np.arange(n_aircraft), n_pts)
    if not aff.any():  # isolated false alarms: one point on each of 8 aircraft
        aff[rng.choice(n_aircraft, 8, replace=False) * n_pts + n_pts // 2] = 1
    return Data(p[:, 0], p[:, 1], np.full(len(p), 10000.0), aff, ac, np.tile(np.arange(n_pts) * 60.0, n_aircraft))


def test_two_sources_are_separated():
    truth = [(54.5, 18.0, 130), (58.5, 25.0, 150)]
    found = find_sources(traffic(truth), BOX)
    for la, lo, _ in truth:
        assert min(ground_km(s["lat"], s["lon"], la, lo) for s in found) < 15
    assert len(found) == 2


def test_scattered_false_alarms_make_no_source():
    assert find_sources(traffic([]), BOX) == []


def est(lat, lon, r95=10.0):
    return dict(lat=lat, lon=lon, r95_km=r95, n_aircraft=30)


def test_link_needs_two_windows_and_widens_on_disagreement():
    out = link([[est(55.0, 20.0), est(58.0, 25.0)], [est(55.3, 20.0)], [], [est(53.0, 15.0), est(53.1, 15.0)]])
    assert len(out) == 1 and out[0]["windows"] == [0, 1]  # two estimates in one window do not confirm each other
    assert abs(out[0]["lat"] - 55.15) < 0.01 and 16 < out[0]["r95_km"] < 17.5  # 33 km apart, so 16.7 km each


def test_refine_allows_for_aircraft_that_vanish():
    """Jammed aircraft disappear east of the jammer, where there is no MLAT. Only refine knows that."""
    truth, data, windows = (56.0, 21.0), [], []
    for seed in (1, 2):
        d = traffic([(*truth, 150)], seed=seed)
        lat, lon = d.to_latlon(d.x, d.y)
        d = d.subset(~((lon > 21) & (d.affected == 1)))
        data.append(d)
        windows.append([dict(lat=56.0, lon=20.3, rp_km=110.0, strength=0.9, r95_km=10.0, n_aircraft=30)])
    everywhere = set(cells(*data[0].to_latlon(data[0].x, data[0].y))) | set(cells(*data[1].to_latlon(data[1].x, data[1].y)))
    west = {c for c in everywhere if c[1] < 42}  # 0.5-degree cells, so lon < 21
    found = link(windows)
    miss = lambda cover: ground_km(*truth, *(refine(found, windows, data, cover)[0][k] for k in ("lat", "lon")))
    assert miss(west) < 4 and miss(everywhere) > 8


def test_refine_of_nothing():
    assert refine([], [[]], [None], set()) == []
