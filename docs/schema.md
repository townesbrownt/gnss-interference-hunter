# Parquet schema

One file per region per day: `data/parquet/<region>/<YYYY-MM-DD>.parquet`, written by `gnss_hunter.ingest`, zstd-compressed. One row per trace point inside the region box. Field meanings come from the readsb trace format (`docs/data-access.md`).

| Column | Type | Meaning |
|---|---|---|
| `icao` | string | 24-bit ICAO address, hex |
| `ts` | float64 | Unix seconds, UTC |
| `lat`, `lon` | float64 | reported position, degrees |
| `alt_baro` | int32 | barometric altitude, ft; null on ground or unknown |
| `on_ground` | bool | readsb reported altitude `"ground"` |
| `gs` | float32 | ground speed, kt |
| `track` | float32 | track, deg (true heading when on ground) |
| `flags` | int16 | 1 stale, 2 new leg, 4 geometric vertical rate, 8 geometric altitude |
| `baro_rate` | int32 | vertical rate, ft/min |
| `source` | string | how the position was obtained: `adsb_icao`, `adsb_icao_nt`, `mlat`, `tisb_icao`, ... |
| `alt_geom` | int32 | geometric (GNSS) altitude, ft |
| `nic` | int8 | Navigation Integrity Category, 0-11 (0 = unknown integrity) |
| `rc` | int32 | radius of containment, m |
| `nac_p` | int8 | Navigation Accuracy Category for position, 0-11 |
| `nac_v` | int8 | Navigation Accuracy Category for velocity |
| `sil` | int8 | Source Integrity Level |
| `nic_baro` | int8 | barometric altitude integrity |
| `rssi` | float32 | signal strength at the receiver, dBFS |
| `ias` | float32 | indicated airspeed, kt; on most points; column missing from files written before 2026-12-23 |
| `mach`, `tas` | float32 | Mach number; true airspeed, kt |
| `mag_heading`, `true_heading` | float32 | heading, deg; readsb works out the true one from the magnetic one and the reported position |
| `flight` | string | callsign, trimmed |

Integrity columns (`nic` through `flight`) are only filled on points where readsb attached its aircraft object; elsewhere they are null. Ingest stores them as-is. Whether to carry the last value forward is a detector decision (M2).

## Measured on the first file

From `uv run python scripts/profile_parquet.py data/parquet/baltic/2026-12-15.parquet` (2026-12-16):

- Input: adsb.lol `v2026.12.15-planes-readsb-prod-0`, 3.42 GB in two parts, 64,426 aircraft traces worldwide.
- Baltic box as it was on 2026-12-16 (lat 52.5-60.0, lon 14.0-28.0; now 52.5-63.0, 14.0-34.0): 956 aircraft, 553,729 points, 2026-12-15 00:00 to 23:59 UTC.
- Output: 12.2 MB Parquet. Conversion took 240 s on Townes's PC.
- Missing values: `nic` and `rc` null on 75% of points, `nac_p` on 80.5%.
- Sources: 367,024 `adsb_icao`, 121,126 `mlat`, 65,579 `adsb_icao_nt` points.
- 33,750 points have `nic` = 0, and 354 airborne ADS-B aircraft report `nic` <= 4 at least once. This is a raw count, not a jamming result: coverage artifacts and avionics that never report integrity are not filtered yet (M2).
