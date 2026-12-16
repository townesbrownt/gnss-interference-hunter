# Design log

One entry per decision: date, decision, why, alternatives rejected.

## 2026-12-16: Repository root is the `gnss-interference-hunter` folder
- Decision: the git repo lives in `B:\ClaudeFiles\gnss-interference-hunter-starter\gnss-interference-hunter`, the folder holding `CLAUDE.md`, so the brief, CLAUDE.md and code version together.
- Why: CLAUDE.md is written as the repo's root file; the outer starter folder holds nothing else.
- Rejected: repo at the outer folder (would add a needless nesting level to every path).

## 2026-12-16: Python tooling is uv with a `pyproject.toml` (proposed, applied in phase 1a)
- Decision: manage the environment and dependencies with uv (already installed, 0.10.8); core libraries duckdb, pyarrow, h3, numpy/scipy, pytest.
- Why: uv gives a locked, reproducible environment from one command, which the reproducibility claim depends on, and it installs into a project `.venv` instead of system Python.
- Rejected: plain pip + requirements.txt (no lock file, easy drift); conda (heavy, slower in CI).

## 2026-12-16: Raw data stays on B: inside the repo's `data/` folder
- Decision: raw downloads and Parquet outputs go in `data/` in the repo (B:\ClaudeFiles\...), which `.gitignore` already excludes. Raw day files are deleted once their Parquet is built, except for days under active work.
- Why: Townes wants everything contained in B:\ClaudeFiles. B: has 187 GB free; the estimate is about 15 GB with raw deleted after conversion, up to about 100 GB if 30 raw days are kept.
- Rejected: D: (more space, but outside ClaudeFiles); a configurable data path (not needed while there is one location).

## 2026-12-16: Responsible-publishing policy
- Decision (Townes, 2026-12-16):
  - Affected-area maps (fraction of aircraft affected): H3 resolution 6 (about 36 km² per cell), published 1 day late.
  - Jammer and spoofer source location estimates: snapped to H3 resolution 5 (about 250 km² per cell), published 7 days late.
  - State this policy in the README and on the map.
- Why: gpsjam.org and Flightradar24 already publish daily affected-area maps at about 250 km² or coarser, about 1 day late, so res 6 at 1 day adds detail without exposing anything a precise source estimate would. Pinpointing transmitters is the sensitive part, so source estimates get the coarser cell and the longer delay.
- Rejected: publishing raw NLS source estimates with their full precision (could help target emitters); a 7-day delay on affected-area maps too (more cautious than what is already public, and it would make the map stale).

## 2026-12-16: Jamming vs spoofing classification is a priority
- Decision: the detector labels every event as jamming, spoofing, or unknown from M2 on, instead of waiting for M4. M4 then makes the spoofing tests rigorous (worked examples, MLAT checks).
- Why: Townes ranks this as a key differentiator; most public maps lump the two together.
- Rejected: one generic "interference" event type until M4 (would need rework of every M2/M3 output).
## 2026-12-16: No OpenSky; adsb.lol primary, ADS-B Exchange samples as second source
- Decision: drop OpenSky Trino from the plan. Use adsb.lol daily dumps as the main source and the free ADS-B Exchange readsb-hist samples (first day of each month) as the independent second source for cross-checks.
- Why: Townes prefers to avoid the OpenSky account and access application. adsb.lol alone carries the integrity fields the method needs (`nic`, `rc`, `nac_p`, `sil`), so no milestone depends on OpenSky.
- Cost: no long-term second archive, so "multiple data sources" is limited to adsb.lol plus monthly ADS-B Exchange samples; cross-source checks only on the first day of each month. MLAT comparison for spoofing (M4) uses adsb.lol's own MLAT-flagged positions.
- Rejected: OpenSky Trino (account and approval needed).

## 2026-12-16: Ingest streams the split tar and keeps only one region box
- Decision: read the `.tar.aa`/`.tar.ab` parts as one stream (`ChainedReader` + `tarfile` stream mode), parse each gzip trace in memory, keep points inside a lat/lon box, write one zstd Parquet file per region-day.
- Why: avoids writing the 3.4 GB joined tar and the extracted tree to disk (peak extra disk is just the download); the region box is the brief's "one region and time window at a time". Measured: 240 s for one day, 12.2 MB output for the Baltic.
- Rejected: `cat | tar -xf` then convert (doubles disk use, leaves ~64k small files); DuckDB reading the JSON directly (traces are gzip files inside a tar, which DuckDB cannot read in one pass); a polygon instead of a box (not needed until a region needs an odd shape).

## 2026-12-16: Baltic region box is lat 52.5-60.0, lon 14.0-28.0
- Why: covers Kaliningrad, the Gulf of Finland and the Baltic states, where jamming is heavily reported, with margin so affected aircraft are seen on approach and after.
- Rejected: a tight box around Kaliningrad only (would miss the edge of the affected area that the localization needs).

## 2026-12-16: Integrity fields stored raw at ingest, no carry-forward
- Decision: `nic`, `rc`, `nac_p` etc. are null on points where readsb attached no aircraft object (75% of points), and stay null in Parquet.
- Why: carry-forward hides the time a value changed, which the detector needs; doing it in the detector keeps ingest a faithful copy of the source.
- Rejected: forward-fill at ingest.

## 2026-12-16: Use the plain `prod-0` release and verify downloaded sizes
- Decision: the downloader takes all assets of `vYYYY.MM.DD-planes-readsb-prod-0` from the GitHub API and fails if a file size differs from the API's.
- Rejected for now: automatic fallback to `staging-0` when prod is short (adsb.lol's advice); add it when a short day is hit.
