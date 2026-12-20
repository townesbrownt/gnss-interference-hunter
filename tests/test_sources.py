import numpy as np

from gnss_hunter.inject import ground_km
from gnss_hunter.localize import Data
from gnss_hunter.sources import cells, find_sources, link, locate, refine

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


def guess(lat, lon):
    return dict(est(lat, lon), rp_km=140.0, strength=0.9)


def test_one_jammer_split_by_link_is_reported_once():
    truth = (56.0, 21.0)
    data = [traffic([(*truth, 150)], seed=s) for s in range(4)]
    windows = [[guess(56.0, 20.55)], [guess(56.0, 20.55)], [guess(56.0, 21.5)], [guess(56.0, 21.5)]]
    assert len(link(windows)) == 2
    out = locate(windows, data, BOX, set())
    assert len(out) == 1 and out[0]["windows"] == [0, 1, 2, 3]
    assert ground_km(*truth, out[0]["lat"], out[0]["lon"]) < 4 and out[0]["r95_km"] > 45  # the disagreement still widens it


def test_a_distant_source_does_not_shift_another():
    truth = [(54.0, 18.0, 130), (59.0, 25.0, 130)]
    data = [traffic(truth, seed=s) for s in (1, 2)] + [None]
    windows = [[guess(la + 0.1, lo + 0.2) for la, lo, _ in truth]] * 2 + [[]]
    for (la, lo, _), s in zip(truth, sorted(refine(link(windows), windows, data, set()), key=lambda s: s["lat"])):
        assert ground_km(la, lo, s["lat"], s["lon"]) < 4


def test_a_window_that_disagrees_widens_the_radius():
    truth = (56.0, 21.0)
    data = [traffic([(*truth, 150)], seed=s) for s in (1, 2, 3)]
    windows = [[guess(*truth)], [guess(*truth)], [guess(56.0, 22.6)]]  # 100 km east
    out = locate(windows, data, BOX, set())
    assert len(out) == 1 and 95 < out[0]["r95_km"] < 105


def test_a_second_group_that_started_far_off_does_not_delete_the_jammer():
    data = [traffic([(56.0, 21.0, 150)], seed=s) for s in range(4)]
    windows = [[guess(56.0, 21.0)]] * 2 + [[guess(56.0, 22.93)]] * 2  # 120 km east
    out = locate(windows, data, BOX, set())
    assert len(out) == 1 and ground_km(56.0, 21.0, out[0]["lat"], out[0]["lon"]) < 4


def test_groups_that_share_a_window():
    """One jammer is reported once; two real ones 45 km apart stay two."""
    west, east = guess(56.0, 20.6), guess(56.0, 21.56)
    one = locate([[west], [west, east], [east]], [traffic([(56.0, 21.0, 150)], seed=s) for s in range(3)], BOX, set())
    assert len(one) == 1 and one[0]["windows"] == [0, 1, 2]
    two = [(56.0, 20.6, 130), (56.0, 21.325, 130)]
    both = [guess(la, lo) for la, lo, _ in two]
    assert len(locate([both] * 3, [traffic(two, seed=s) for s in range(3)], BOX, set())) == 2
