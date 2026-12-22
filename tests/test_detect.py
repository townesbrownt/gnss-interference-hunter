import pyarrow as pa
import pyarrow.parquet as pq

from gnss_hunter.detect import events_and_points
from gnss_hunter.ingest import SCHEMA


def detect(*args, **kw):
    return events_and_points(*args, **kw)[0]


def point(icao, ts, lat, lon, nic=None, source="adsb_icao", gs=450.0, nac_p=None):
    row = dict.fromkeys(SCHEMA.names)
    row.update(icao=icao, ts=float(ts), lat=lat, lon=lon, alt_baro=35000, on_ground=False,
               gs=gs, source=source, nic=nic, nac_p=nac_p, flight=icao.upper())
    return row


def track(icao, n, nic_at=lambda i: 8, source_at=lambda i: "adsb_icao", lon_at=None):
    # 450 kt eastbound: 0.0363 deg lon per 10 s at lat 55 (MLAT speed checks need consistent gs)
    lon_at = lon_at or (lambda i: 20.0 + 0.0363 * i)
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
    ev = run(tmp_path, track("dddddd", 60, lon_at=lambda i: 20.0 + 0.0363 * i + (1.0 if 20 <= i < 30 else 0)))
    assert len(ev) == 1 and ev[0]["label"] == "spoofing"
    assert ev[0]["n_jump"] == 2  # jump out and jump back


def test_aircraft_that_never_reports_good_nic_is_ignored(tmp_path):
    assert run(tmp_path, track("eeeeee", 60, nic_at=lambda i: 0)) == []


def test_single_glitch_point_is_not_an_event(tmp_path):
    assert run(tmp_path, track("ffffff", 60, nic_at=lambda i: 0 if i == 30 else 8)) == []


def spoofed(icao, out_at, back_at=None):
    return track(icao, 60, lon_at=lambda i: 20.0 + 0.0363 * i + (1.0 if out_at <= i < (back_at or 99) else 0))


def mlat_truth(rows, tmp_path, outlier_at=()):
    """MLAT fixes 1 s before each point at the true (unspoofed) position, plus optional lone outliers."""
    m = [dict(icao=r["icao"], ts=r["ts"] - 1, lat=55.0, lon=20.0 + 0.0363 * i + (2.0 if i in outlier_at else 0), flags=0)
         for i, r in enumerate(rows)]
    f = tmp_path / "mlat.parquet"
    pq.write_table(pa.Table.from_pylist(m), f)
    return f


def test_unconfirmed_long_or_one_way_spoofs_are_unknown(tmp_path):
    ev = run(tmp_path, spoofed("gggggg", 10, 50) + spoofed("hhhhhh", 20))
    assert sorted((e["icao"], e["label"]) for e in ev) == [
        ("gggggg", "unknown"), ("gggggg", "unknown"), ("hhhhhh", "unknown")]


def test_mlat_confirms_long_and_one_way_spoofs(tmp_path):
    for icao, rows in (("gggggg", spoofed("gggggg", 10, 50)), ("hhhhhh", spoofed("hhhhhh", 20))):
        f = tmp_path / "day.parquet"
        pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), f)
        ev = detect(f, mlat_truth(rows, tmp_path)).to_pylist()
        assert len(ev) == 1 and ev[0]["label"] == "spoofing", icao
        assert ev[0]["n_mlat_mismatch"] == 40 and ev[0]["max_mlat_km"] > 50


def test_lone_mlat_outliers_are_ignored(tmp_path):
    rows = track("kkkkkk", 60)
    f = tmp_path / "day.parquet"
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), f)
    assert detect(f, mlat_truth(rows, tmp_path, outlier_at=(10, 30, 31))).num_rows == 0


def test_stale_positions_do_not_make_jumps(tmp_path):
    rows = track("llllll", 60)
    rows[30] = dict(rows[30], lon=rows[30]["lon"] + 1.0, flags=1)  # readsb marks it stale
    assert run(tmp_path, rows) == []


def test_duplicate_timestamps_do_not_multiply_points(tmp_path):
    rows = track("iiiiii", 60, nic_at=lambda i: 0 if 20 <= i < 40 else 8)
    ev = run(tmp_path, rows + [dict(r, lat=r["lat"] + 0.001) for r in rows[20:40]])
    assert len(ev) == 1 and ev[0]["n_points"] == 20


def test_dropout_can_be_switched_off(tmp_path):
    rows = track("jjjjjj", 60, source_at=lambda i: "mlat" if 30 <= i < 35 else "adsb_icao")
    f = tmp_path / "d.parquet"
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), f)
    assert detect(f, USE_DROPOUT=False).num_rows == 0


def test_low_integrity_mismatch_alone_is_unknown_not_jamming(tmp_path):
    rows = track("mmmmmm", 60, nic_at=lambda i: 6 if 15 <= i < 45 else 8,
                 lon_at=lambda i: 20.0 + 0.0363 * i + 0.03 * max(0, min(i - 15, 45 - i)))  # slow drag-off, no jump
    f = tmp_path / "day.parquet"
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), f)
    ev = detect(f, mlat_truth(rows, tmp_path)).to_pylist()
    assert [e["label"] for e in ev] == ["unknown"] and ev[0]["n_mlat_mismatch"] > 0


def test_mlat_agreeing_with_a_glitch_overrules_the_jump_rule(tmp_path):
    rows = track("nnnnnn", 60, lon_at=lambda i: 20.0 + 0.0363 * i + (1.0 if i == 30 else 0))
    f = tmp_path / "day.parquet"
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), f)
    m = mlat_truth([dict(r) for r in rows], tmp_path)
    assert detect(f).to_pylist()[0]["label"] == "spoofing"  # no MLAT: jump out and back
    assert detect(f, m).to_pylist()[0]["label"] == "unknown"


def test_stuck_mlat_does_not_make_a_spoof(tmp_path):
    # MLAT that sits near one point 60 km away while the aircraft flies on (seen at Tel Aviv, 2026-12-15)
    rows = track("pppppp", 60)
    m = tmp_path / "mlat.parquet"
    pq.write_table(pa.Table.from_pylist([dict(icao="pppppp", ts=r["ts"] - 1, lat=55.5, lon=20.0 + 0.001 * i, flags=0)
                                         for i, r in enumerate(rows)]), m)
    f = tmp_path / "t.parquet"
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), f)
    assert [e["label"] for e in detect(f, m, MLAT_SPEED_TOL=99).to_pylist()] == ["spoofing"]  # without the check
    assert all(e["label"] != "spoofing" for e in detect(f, m).to_pylist())


def test_static_spoof_with_fake_low_speed_is_still_spoofing(tmp_path):
    # spoofer holds the reported position still (gs ~10 kt, good integrity); MLAT shows the aircraft flying
    rows = [point("ssssss", i * 10, 56.5, 20.0, nic=8, gs=10.0) for i in range(60)]
    m = tmp_path / "mlat.parquet"
    pq.write_table(pa.Table.from_pylist([dict(icao="ssssss", ts=i * 10 - 1, lat=55.0, lon=20.0 + 0.0363 * i, flags=0)
                                         for i in range(60)]), m)
    f = tmp_path / "t.parquet"
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), f)
    assert [e["label"] for e in detect(f, m).to_pylist()] == ["spoofing"]


def test_brief_mlat_disagreement_is_not_spoofing(tmp_path):
    rows = spoofed("bbbbbb", 20, 23)  # 3 false positions, 20 s apart end to end
    f = tmp_path / "t.parquet"
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), f)
    m = mlat_truth(rows, tmp_path)
    assert [e["label"] for e in detect(f, m, MIN_SPOOF_S=0).to_pylist()] == ["spoofing"]
    assert [e["label"] for e in detect(f, m).to_pylist()] == ["unknown"]


def test_shared_pass_keeps_healthy_and_short_hits(tmp_path):
    f, m = tmp_path / "day.parquet", tmp_path / "ref.parquet"
    rows = (track("clean", 60) + track("low", 60, lambda i: 0 if 5 < i < 15 else 8)
            + track("isolated", 60, lambda i: 0 if i == 3 else 8) + track("excluded", 60, lambda i: 1))
    rows += [rows[2].copy(), point("clean", 789, 55.0, 20.0, 8) | {"on_ground": True}]
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), f)
    pq.write_table(pa.Table.from_pylist(track("clean", 60, lon_at=lambda i: 21 + 0.0363*i), schema=SCHEMA), m)
    for ref in (None, m):
        for kw in ({}, {"MIN_POINTS": 1, "LOW_NIC": 3}):
            ev, pts = events_and_points(f, ref, **kw)
            assert len(pts) == 180  # healthy and isolated aircraft stay, the ineligible one does not
            tagged = {(r["icao"], r["ts"]) for r in pts.to_pylist() if r["event_no"] is not None}
            assert ("isolated", 30.0) in tagged  # too short for an event under MIN_POINTS=2, still numbered
            events = {e["icao"] for e in ev.to_pylist()}
            assert "low" in events and ("isolated" in events) == bool(kw) and ("clean" in events) == bool(ref)


def test_call_sign_is_earliest_non_null_in_event(tmp_path):
    rows = track("change", 60, lambda i: 8 if i < 5 else 0)
    for i, row in enumerate(rows):
        row["flight"] = None if i < 9 else ("FIRST" if i == 9 else "LATER")
    f = tmp_path / "day.parquet"
    pq.write_table(pa.Table.from_pylist(rows[::-1], schema=SCHEMA), f)
    assert detect(f).column("flight").to_pylist() == ["FIRST"]


def test_many_aircraft_on_one_spot_are_spoofed_without_mlat(tmp_path):
    def crowd(n, step_ft=2000, nic_at=lambda i: 8):  # not in step with each other
        return [{**r, "ts": r["ts"] + 2.3 * a, "alt_baro": 30000 + step_ft * a}
                for a in range(n) for r in track(f"c{a}", 60, nic_at, lon_at=lambda i: 36.0)]
    assert run(tmp_path, crowd(3)) == []  # three can cross one spot at different heights
    assert run(tmp_path, crowd(4, step_ft=100)) == []  # a formation
    found = run(tmp_path, crowd(4))
    assert [e["label"] for e in found] == ["spoofing"] * 4 and all(e["n_shared"] == 60 for e in found)
    # low integrity does not explain several aircraft in one place
    assert {e["label"] for e in run(tmp_path, crowd(4, nic_at=lambda i: 8 if i < 2 else 0))} == {"spoofing"}
