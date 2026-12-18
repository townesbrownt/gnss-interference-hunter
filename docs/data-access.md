# Data access

Sources were checked on 2026-12-16; layout confirmed against the 2026-12-15 release. Items still marked **unverified** have not been checked.

## adsb.lol (primary)

- **Where:** one GitHub release per day in `adsblol/globe_history_YYYY` (e.g. https://github.com/adsblol/globe_history_2026/releases). Docs: https://www.adsb.lol/docs/open-data/historical/
- **License:** ODbL 1.0 (https://opendatacommons.org/licenses/odbl/1.0/). Derived databases must stay open; credit adsb.lol in the README and on the map.
- **Release names:** `vYYYY.MM.DD-planes-readsb-prod-0` (use this), `...-staging-0` (fallback if prod for that day is much smaller or missing). A `...-mlatonly-0` release also exists in the 2026 repo; it is not described in the docs (**unverified** contents).
- **Size:** about 3.1 GiB per prod day (Dec 2026 releases: `.tar.aa` 1.86 GiB + `.tar.ab` 1.2-1.3 GiB). No rate limits are stated.
- **Joining split parts:**
  ```
  cat vYYYY.MM.DD-planes-readsb-prod-0.tar.aa vYYYY.MM.DD-planes-readsb-prod-0.tar.ab | tar -xf - -C data/raw/YYYY.MM.DD
  ```
- **Layout inside** (checked on 2026-12-15): `./traces/<last 2 hex>/trace_full_<icao>.json` (gzip-compressed despite the `.json` name, one per aircraft per day), `./heatmap/` (replay point cloud), `./acas/` (`acas.csv.gz`, `acas.json.gz`).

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

The integrity fields the detector needs live in index 8, which is null on most points (75% in the first Baltic day, see `docs/schema.md`).

### Working rules
- `uv run python -m gnss_hunter.ingest YYYY-MM-DD --region baltic` streams the day's tar parts straight from the release (nothing saved to disk) and writes `data/parquet/<region>/<day>.parquet`. A byte-level regex skips trace files with no point in the region before JSON parsing, and a process pool decompresses and parses in parallel. `--keep-raw` saves the parts under `data/raw/` and keeps them, for re-runs without downloading again. After each run it deletes local day files (`data/parquet`, `data/events`, `data/grid`) beyond the newest 7 days (`--keep-days`, 0 keeps all); they can all be rebuilt from the release.
- Ask Townes before any single download over 5 GB.

## ADS-B Exchange samples (second source)

- Free readsb-hist snapshots every 5 s, first day of each month only: https://www.adsbexchange.com/?p=1841
- Size of one sample day is **unverified**; check and ask before downloading.
- Used only for cross-source checks on those days.

## Not used
- OpenSky Trino: dropped on 2026-12-16 (see design log).
