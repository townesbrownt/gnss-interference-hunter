import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from gnss_hunter.aggregate import region_day
from gnss_hunter.geo import horizon_km
from gnss_hunter.inject import Jammer, Spoofer, clean, inject, jam_probability, spoof
from gnss_hunter.ingest import SCHEMA


def flight(icao, n=200, lat=55.0, lon0=16.0, alt=35000, source="adsb_icao", nic=8):
    # eastbound at ~450 kt, one point per 10 s, nic sampled every 3rd point like readsb
    return [dict.fromkeys(SCHEMA.names) | dict(
        icao=icao, ts=float(i * 10), lat=lat, lon=lon0 + 0.0363 * i, alt_baro=alt, on_ground=False,
        gs=450.0, source=source, nic=nic if i % 3 == 0 else None) for i in range(n)]


def table(rows):
    return pa.Table.from_pylist(rows, schema=SCHEMA)


def test_horizon_matches_textbook_value():
    # 10 m mast to 10 km altitude: 4.12 * (3.16 + 100) = 425 km
    assert horizon_km(10, 10000) == pytest.approx(425.0, abs=1)


def test_low_aircraft_is_beyond_horizon_high_one_is_not():
    j = Jammer(lat=55.0, lon=20.0, height_m=10, range_km=1000)
    p = jam_probability(j, np.array([55.0, 55.0]), np.array([22.5, 22.5]), np.array([1000.0, 35000.0]), np.zeros(2))
    assert p.tolist() == [0.0, 1.0]  # ~160 km away: horizon 82 km at 1000 ft, 255 km at 35000 ft


def test_clean_restores_mlat_and_integrity_of_eligible_aircraft_only():
    rows = flight("a", 10, nic=0) + flight("b", 10)
    rows[0]["nic"] = 8  # a is eligible (reports good nic once)
    rows[1]["source"] = "mlat"
    t = clean(table(rows)).to_pylist()
    assert t[1]["source"] == "adsb_icao" and t[3]["nic"] == 8 and t[2]["nic"] is None


def test_injected_jammer_is_detected_inside_its_reach_only(tmp_path):
    rows = sum((flight(f"x{k}", lat=54.5 + 0.2 * k) for k in range(4)), [])
    j = Jammer(lat=55.0, lon=17.0, range_km=60)
    t, jammed = inject(clean(table(rows)), [j], seed=1)
    lat, lon = t.column("lat").to_numpy(), t.column("lon").to_numpy()
    d = 6371 * np.radians(1) * np.hypot(lat - 55.0, (lon - 17.0) * np.cos(np.radians(55)))
    assert jammed.any() and (d[jammed] < 61).all()
    f = tmp_path / "t.parquet"
    pq.write_table(t, f)
    ev = region_day(f)[0].to_pylist()
    assert {e["icao"] for e in ev} == {f"x{k}" for k in range(4)} and {e["label"] for e in ev} == {"jamming"}


def test_jammer_off_outside_its_time_window():
    rows = flight("a")
    _, jammed = inject(table(rows), [Jammer(lat=55.0, lon=17.0, range_km=500, t_on=500, t_off=1000)])
    ts = np.array([r["ts"] for r in rows])
    assert jammed[(ts >= 500) & (ts < 1000)].all() and not jammed[(ts < 500) | (ts >= 1000)].any()


def test_spoofer_shifts_positions_in_reach_and_mlat_keeps_truth(tmp_path):
    rows = sum((flight(f"s{k}", lat=54.8 + 0.1 * k) for k in range(4)), [])
    t, hit, mlat = spoof(table(rows), [Spoofer(lat=55.0, lon=17.0, range_km=80, offset_km=60, bearing_deg=0)])
    lat0 = np.array([r["lat"] for r in rows])
    assert hit.any() and np.allclose(t.column("lat").to_numpy()[hit] - lat0[hit], 60 / 111.195)
    assert np.abs(mlat.column("lat").to_numpy() - lat0[::3]).max() < 0.05  # truth, not the shifted position
    f, m = tmp_path / "t.parquet", tmp_path / "m.parquet"
    pq.write_table(t, f)
    pq.write_table(mlat, m)
    ev = region_day(f, m)[0].to_pylist()
    assert {e["icao"] for e in ev if e["label"] == "spoofing"} == {f"s{k}" for k in range(4)}


def test_spoofer_can_drift_or_send_everyone_to_one_spot():
    t = table(flight("a") + flight("b", lat=55.2))
    icao, lat, lon = np.array(t.column("icao").to_pylist()), t.column("lat").to_numpy(), t.column("lon").to_numpy()
    out, hit, _ = spoof(t, [Spoofer(lat=55.0, lon=17.0, range_km=80, target=(60.0, 20.0))])
    assert set(icao[hit]) == {"a", "b"}
    assert np.allclose(out.column("lat").to_numpy()[hit], 60) and np.allclose(out.column("lon").to_numpy()[hit], 20)
    out, hit, _ = spoof(t, [Spoofer(lat=55.0, lon=17.0, range_km=80, offset_km=60, bearing_deg=0, drift_s=300)])
    moved = (out.column("lat").to_numpy() - lat)[hit & (icao == "a")] * 111.195
    assert moved[0] == 0 and (np.diff(moved) >= -1e-9).all() and moved[-1] <= 60.001 and np.diff(moved).max() < 20
