import pyarrow as pa
import pyarrow.parquet as pq

from gnss_hunter.detect import detect
from gnss_hunter.ingest import SCHEMA


def point(icao, ts, lat, lon, nic=None, source="adsb_icao", gs=450.0, nac_p=None):
    row = dict.fromkeys(SCHEMA.names)
    row.update(icao=icao, ts=float(ts), lat=lat, lon=lon, alt_baro=35000, on_ground=False,
               gs=gs, source=source, nic=nic, nac_p=nac_p, flight=icao.upper())
    return row


def track(icao, n, nic_at=lambda i: 8, source_at=lambda i: "adsb_icao", lon_at=None):
    # ~450 kt eastbound: 0.0115 deg lon per 10 s at lat 55
    lon_at = lon_at or (lambda i: 20.0 + 0.0115 * i)
    return [point(icao, i * 10, 55.0, lon_at(i), nic=nic_at(i), source=source_at(i)) for i in range(60)]


def run(tmp_path, rows):
    f = tmp_path / "day.parquet"
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), f)
    return detect(f).to_pylist()


def test_healthy_aircraft_has_no_events(tmp_path):
    assert run(tmp_path, track("aaaaaa", 60)) == []


def test_integrity_collapse_is_jamming(tmp_path):
    ev = run(tmp_path, track("bbbbbb", 60, nic_at=lambda i: 0 if 20 <= i < 40 else 8))
    assert len(ev) == 1 and ev[0]["label"] == "jamming"
    assert ev[0]["start_ts"] == 200 and ev[0]["end_ts"] == 390 and ev[0]["min_nic"] == 0


def test_mlat_while_heard_is_jamming(tmp_path):
    ev = run(tmp_path, track("cccccc", 60, source_at=lambda i: "mlat" if 30 <= i < 35 else "adsb_icao"))
    assert [e["label"] for e in ev] == ["jamming"] and ev[0]["n_dropout"] == 5


def test_jump_with_good_integrity_is_spoofing(tmp_path):
    # position teleports 1 deg (~64 km) east for 10 points while nic stays 8
    ev = run(tmp_path, track("dddddd", 60, lon_at=lambda i: 20.0 + 0.0115 * i + (1.0 if 20 <= i < 30 else 0)))
    assert len(ev) == 1 and ev[0]["label"] == "spoofing"
    assert ev[0]["n_jump"] == 2  # jump out and jump back


def test_aircraft_that_never_reports_good_nic_is_ignored(tmp_path):
    assert run(tmp_path, track("eeeeee", 60, nic_at=lambda i: 0)) == []


def test_single_glitch_point_is_not_an_event(tmp_path):
    assert run(tmp_path, track("ffffff", 60, nic_at=lambda i: 0 if i == 30 else 8)) == []


def test_long_and_one_way_spoofs_are_kept(tmp_path):
    long_spoof = track("gggggg", 60, lon_at=lambda i: 20.0 + 0.0115 * i + (1.0 if 10 <= i < 50 else 0))
    one_way = track("hhhhhh", 60, lon_at=lambda i: 20.0 + 0.0115 * i + (1.0 if i >= 20 else 0))
    ev = run(tmp_path, long_spoof + one_way)
    assert sorted((e["icao"], e["label"]) for e in ev) == [
        ("gggggg", "spoofing"), ("gggggg", "spoofing"), ("hhhhhh", "spoofing")]


def test_duplicate_timestamps_do_not_multiply_points(tmp_path):
    rows = track("iiiiii", 60, nic_at=lambda i: 0 if 20 <= i < 40 else 8)
    ev = run(tmp_path, rows + [dict(r, lat=r["lat"] + 0.001) for r in rows[20:40]])
    assert len(ev) == 1 and ev[0]["n_points"] == 20


def test_dropout_can_be_switched_off(tmp_path):
    from gnss_hunter.detect import detect
    rows = track("jjjjjj", 60, source_at=lambda i: "mlat" if 30 <= i < 35 else "adsb_icao")
    f = tmp_path / "d.parquet"
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), f)
    assert detect(f, USE_DROPOUT=False).num_rows == 0
