import sys
from pathlib import Path

import numpy as np
import pyarrow as pa

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
from vanish_eval import minutes, reliable  # noqa: E402


def track(icao, ts, alt=35000):
    ts = np.asarray(ts, float)
    n = len(ts)
    return pa.table({"icao": [icao] * n, "ts": ts, "lat": np.full(n, 40.0), "lon": 30 + ts * 0.0026, "alt_baro": pa.array([alt] * n, pa.int32())})


def test_gap_is_filled_along_the_track_only_when_plausible():
    gap = np.r_[0:120:30, 420:540:30]  # nothing from 1:30 to 7:00
    ids, seen, (ac, ts, lat, lon, alt) = minutes(pa.concat_tables([
        track("cruise", gap), track("low", gap, alt=5000), track("away", np.r_[0:120:30, 4000:4100:30])]))
    assert {ids[a] for a in ac} == {"cruise"}
    assert ts.tolist() == [150, 210, 270, 330, 390]
    assert np.allclose(lon, 30 + ts * 0.0026)
    assert (seen[0] == list(ids).index("cruise")).sum() == 4


def test_cells_where_aircraft_vanish_are_not_reliable():
    steady = [track(f"a{i}", np.r_[0:180:30]) for i in range(5)]
    assert len(reliable(pa.concat_tables(steady))) == 1
    gappy = [track(f"b{i}", np.r_[0:30:30, 170:180:30]) for i in range(5)]
    assert reliable(pa.concat_tables(steady + gappy)) == set()


def test_an_hour_without_aircraft_counts_against_a_cell():
    steady = [track(f"a{i}", np.r_[1950:2130:30]) for i in range(5)]
    hour = [track(f"c{i}", np.r_[0:180:30, 3600:3630:30]) for i in range(5)]  # passes through the same cell unseen
    assert (80, 70, True) in reliable(pa.concat_tables(steady))
    assert (80, 70, True) not in reliable(pa.concat_tables(steady + hour))
