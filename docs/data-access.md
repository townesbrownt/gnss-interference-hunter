# Data access

Sources were checked on 2026-12-16. Items marked **unverified** get checked in phase 1b, and this file is updated then.

## adsb.lol (primary)

- **Where:** one GitHub release per day in `adsblol/globe_history_YYYY` (e.g. https://github.com/adsblol/globe_history_2026/releases). Docs: https://www.adsb.lol/docs/open-data/historical/
- **License:** ODbL 1.0 (https://opendatacommons.org/licenses/odbl/1.0/). Derived databases must stay open; credit adsb.lol in the README and on the map.
- **Release names:** `vYYYY.MM.DD-planes-readsb-prod-0` (use this), `...-staging-0` (fallback if prod for that day is much smaller or missing). A `...-mlatonly-0` release also exists in the 2026 repo; it is not described in the docs (**unverified** contents).
- **Size:** about 3.1 GiB per prod day (Dec 2026 releases: `.tar.aa` 1.86 GiB + `.tar.ab` 1.2-1.3 GiB). No rate limits are stated.
- **Joining split parts:**
  ```
  cat vYYYY.MM.DD-planes-readsb-prod-0.tar.aa vYYYY.MM.DD-planes-readsb-prod-0.tar.ab | tar -xf - -C data/raw/YYYY.MM.DD
  ```
- **Layout inside:** `traces/` (one gzip-compressed JSON file per aircraft per day) and `heatmap/` (replay point cloud). Exact file naming, expected `traces/<last 2 hex>/trace_full_<icao>.json`, is **unverified**.

### Trace file format (readsb, https://github.com/wiedehopf/readsb/blob/dev/README-json.md)

Top level: `icao`, `timestamp` (Unix seconds, start of trace), `trace` (list of points), optional `r` (registration), `t` (type).

Each point is an array:

| Index | Field |
|---|---|
| 0 | seconds after `timestamp` |
| 1, 2 | lat, lon |
| 3 | altitude ft, or `"ground"`, or null |
| 4 | ground speed kt |
| 5 | track deg (true heading when on ground) |
| 6 | flags: 1 stale position, 2 new leg, 4 geometric vertical rate, 8 geometric altitude |
| 7 | vertical rate fpm |
| 8 | aircraft object or null: holds `nic`, `rc` (m), `nac_p`, `sil`, `nic_baro`, `nac_v`, `rssi`, `flight`, ... |
| 9 | position source: `adsb_icao`, `mlat`, `tisb_icao`, ... |
| 10-13 | geometric altitude, geometric vertical rate, indicated airspeed, roll |

The integrity fields the detector needs live in index 8, which is null on many points; the last non-null values carry forward.

### Working rules
- Download one day at a time into `data/raw/` (git-ignored, on B:). Extract only the traces needed, convert one region to Parquet in `data/parquet/`, then delete the raw day unless it is under active work.
- Ask Townes before any single download over 5 GB.

## ADS-B Exchange samples (second source)

- Free readsb-hist snapshots every 5 s, first day of each month only: https://www.adsbexchange.com/?p=1841
- Size of one sample day is **unverified**; check and ask before downloading.
- Used only for cross-source checks on those days.

## Not used
- OpenSky Trino: dropped on 2026-12-16 (see design log).
