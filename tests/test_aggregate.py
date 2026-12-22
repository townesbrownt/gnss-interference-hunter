import pyarrow as pa

from gnss_hunter.aggregate import corroborate, grid


def event(icao, start, lat, lon, n=0, label="jamming", shared=0):
    return dict(icao=icao, event_no=n, start_ts=float(start), end_ts=float(start + 600),
                start_lat=lat, start_lon=lon, end_lat=lat, end_lon=lon + 0.5, label=label, n_shared=shared)


def test_isolated_event_is_dropped_and_clustered_events_kept():
    ev = pa.Table.from_pylist([
        event("a", 0, 55.0, 20.0), event("b", 300, 55.5, 20.5), event("c", 900, 54.8, 21.0),  # cluster
        event("d", 0, 59.5, 27.5),  # same time, ~500 km away
        event("e", 20000, 55.0, 20.0),  # same place, hours later
    ])
    kept = {r["icao"]: r["kept"] for r in corroborate(ev).to_pylist()}
    assert kept == {"a": True, "b": True, "c": True, "d": False, "e": False}


def test_grid_counts_distinct_aircraft_and_affected():
    pts = pa.Table.from_pylist([
        dict(icao="a", ts=0.0, lat=55.0, lon=20.0, event_no=1, shared=False),
        dict(icao="a", ts=10.0, lat=55.0, lon=20.0, event_no=1, shared=False),
        dict(icao="b", ts=0.0, lat=55.0, lon=20.0, event_no=None, shared=False),
        dict(icao="c", ts=0.0, lat=55.0, lon=20.0, event_no=2, shared=False),  # its event was not kept
        dict(icao="d", ts=0.0, lat=55.0, lon=20.0, event_no=1, shared=True),
    ])
    kept = pa.Table.from_pylist([dict(icao="a", event_no=1, label="jamming"), dict(icao="d", event_no=1, label="spoofing")])
    daily, hourly = grid(pts, kept)
    row = daily.to_pylist()[0]
    assert daily.num_rows == 1 and (row["n_aircraft"], row["n_affected"], row["n_jamming"], row["n_spoofing"]) == (4, 2, 1, 1)
    assert hourly.num_rows == 1 and row["n_shared"] == 1


def test_lone_spoofing_label_becomes_unknown():
    ev = pa.Table.from_pylist([
        event("a", 0, 55.0, 20.0, label="spoofing"), event("b", 300, 55.5, 20.5),
        event("c", 900, 54.8, 21.0), event("d", 0, 55.2, 20.2, label="spoofing"),
        event("s", 0, 30.0, 30.0, label="spoofing", shared=9),  # a crowd on one spot is its own corroboration
        event("e", 0, 58.0, 26.0, label="spoofing"), event("f", 0, 58.1, 26.1), event("g", 0, 58.2, 26.2),
    ])
    out = {r["icao"]: r for r in corroborate(ev).to_pylist()}
    labels = {k: r["label"] for k, r in out.items()}
    assert labels["s"] == "spoofing" and out["s"]["kept"]
    assert labels["a"] == labels["d"] == "spoofing" and labels["e"] == "unknown"


def test_grid_drops_points_of_other_dates():
    pts = pa.Table.from_pylist([dict(icao="a", ts=t, lat=55.0, lon=20.0, event_no=None, shared=False) for t in (86399.0, 86400.0)])
    kept = pa.Table.from_pylist([dict(icao="z", event_no=1, label="jamming")])
    daily, _ = grid(pts, kept, day="1970-01-01")
    assert [str(p) for p in daily.column("period").to_pylist()] == ["1970-01-01"]


def test_hourly_visits_carry_all_labels_and_deduplicate_each_day():
    import h3

    pts = pa.Table.from_pylist([
        dict(icao=name, ts=float(t), lat=55.0, lon=20.0, event_no=event, shared=False)
        for name, t, event in [("a", 1, 1), ("a", 100, 2), ("a", 3600, 1),
                               ("b", 40, 3), ("c", 64, None), ("a", 86400, 2)]
    ])
    kept = pa.table({"icao": ["a", "a", "b"], "event_no": [1, 2, 3],
                     "label": ["jamming", "spoofing", "unknown"]})
    daily, hourly = grid(pts, kept, res=4)
    assert daily["cell"].to_pylist() == [h3.latlng_to_cell(55, 20, 4)] * 2

    def counts(t):
        return list(zip(*(t[name].to_pylist() for name in ("n_aircraft", "n_affected", "n_jamming", "n_spoofing"))))

    assert counts(daily) == [(3, 2, 1, 1), (1, 1, 0, 1)]
    assert counts(hourly) == [(3, 2, 1, 1), (1, 1, 1, 0), (1, 1, 0, 1)]
    empty = grid(pts, kept, day="1970-01-03")
    assert all(len(t) == 0 and t.schema.field("cell").type == pa.string() for t in empty)
