# Changelog

Progress log for the project, newest first. One entry per working session or milestone step. Design decisions and their reasons live in `docs/design-log.md`; this file says what changed.

## 2026-12-23 · Unmasking spoofed aircraft

- New `gnss_hunter.unmask` rebuilds where spoofed aircraft really flew from the airspeed and heading they keep broadcasting. `scripts/unmask_eval.py` measures the error on healthy flights and checks real ones (`docs/validation.md`). A trial: not on the map. A second day, December 10, confirms the gain over a smooth curve, but only 39 of its 221 spoofed stretches could be scored.
- Ingest keeps `ias`, `mach`, `tas`, `mag_heading` and `true_heading`. Older day files lack them and need ingesting again before they can be unmasked.

## 2026-12-23 · Vanished aircraft

- Tested aircraft that vanish and reappear mid-route as evidence for jammers outside the Baltic (`scripts/vanish_eval.py`). It finds more planted jammers in the Eastern Mediterranean, but nothing on the real days, so the map stays Baltic only (`docs/validation.md`).

## 2026-12-22 · False positions

- Detection now finds spoofing where four or more aircraft at different heights claim one spot at the same moment. It needs no MLAT, so it works in the Middle East. It labels 355 real events in the eight region-days kept locally, where the detector had found none.
- The atlas has a "False positions" list and lettered markers next to the likely jammers. Published days carry a `spots` list. Published days from December 10 on were processed again, which also filled the missing days of three regions.
- Fitting jammers to several days at once, and jammers outside the Baltic, were tested and left out (`docs/validation.md`).
- A Play button steps through a region's days.
- Fixed switching between outline and streets while a day or the map was loading, retrying a failed day, and inspecting a cell on streets from the keyboard.
- `spoofing_eval.py` also tests slow drift and one shared target, each with and without MLAT.
- `be_gentle` never lowered the priority on 64-bit Windows. It does now, and a test checks it.

## 2026-12-22 · One atlas

- The street map is now a background inside the atlas. Region, day, event type, comparison, sensitivity, minimum aircraft and likely jammers work the same over both. Old street map links redirect.
- Days are picked on a strip that shows how widespread the trouble was, which days have jammer estimates and which are missing. Links keep the region, day, event type and background. Two fingers zoom the outline.
- One path through detection for the daily job, the source fit and the synthetic tests, with identical results. Shared distance code in `geo.py`. The `detect` command and two retired benchmarks were removed.
- Tests run on GitHub for code changes. `scripts/check_site.mjs` checks the page in a browser.

## 2026-12-22: Plain-language introduction restored
- README opens again with the non-technical pitch from 2026-12-19, above the current status and links.

## 2026-12-21 · Repository guide

- Grouped current capabilities, setup and publication limits ahead of reference results. Added [developer guidance](CONTRIBUTING.md) for finding code changes separately from daily data refreshes.

## 2026-12-20 · Predictive rendering

- Prepare one overlapping view in a background worker during long drags. Added a long-distance pointer benchmark with direction reversals, comparison toggles and date changes.

## 2026-12-20 · Atlas navigation

- Pan a cached map and refine the geometry after zooming. Keep labels and hit testing tied to the current view. Scale wheel movement for trackpads and add a browser gesture benchmark.

## 2026-12-20 · Daily atlas and shared extraction

- Added a locally served overview with aircraft coverage controls, comparison on shared cells and a sensitivity check. The detailed MapLibre page remains available with its theme, source list and street layers.
- Aggregated integer H3 visits once per aircraft and hour. Added a comparison of both output tables against the previous per-period queries.
- Reused one DuckDB calculation for event and point extraction. A changing callsign now resolves to the earliest non-null value in each event. Publication gates, public data and scheduled refresh are unchanged.
- Added reproducible benchmarks and coverage, retry, cache and SQL tests. The street view clears old observations when switching dates and retains up to three grid blobs.

## 2026-12-19: Plain-language introduction
- README opens with a short, non-technical pitch; the technical summary follows it.

## 2026-12-19: Fixes from a second review
- `sources.locate`: joining two groups can no longer delete a correct jammer, and groups that share a window are joined when they land within 20 km. No published position changed.
- README: old-method rows removed, recall added. Clip replaced.

## 2026-12-19: More accurate jammer locations
- `sources.refine` fits one position per jammer to the whole day instead of averaging 6-hour windows, and allows for jammed aircraft that vanish where there is no MLAT. Typical error in unseen corner tests: 18.4 to 9.6 km and 12.9 to 9.1 km (`docs/validation.md`).
- New radius: smaller where the windows agree, wider where another window points elsewhere. 2026-12-10: Kaliningrad 80 and 85 km become 50 and 55 km, St Petersburg 75 km becomes 135 km.
- `scripts/sources_eval.py` is stricter (only part of the jammed aircraft stay visible under MLAT), compares with the old method, and counts duplicates.

## 2026-12-18: New look for the map page
- Three color palettes with a switch (Lagoon, Copper, Glacier). The accent color is used for jammers only.
- Days are marks on a ruler, with a dot on days that have jammer estimates; B612 type; a simpler basemap.
- A signal ring spreads from each jammer to its uncertainty circle (anime.js; off when reduced motion is set).
- Fixed: changing region and then day quickly left the map on the old region.

## 2026-12-18: Faster, clearer map page
- Speed: hexagons are built in a worker (`site/worker.js`) and read inside MapLibre's own worker (`site/map-worker.js`), so switching day or kind no longer freezes the page; drawing is capped at 2x pixel density.
- Readability: numbered jammer markers and a list to zoom to them, fainter hexagons under the place names, one English label per place, a button to the latest day with jammers, previous and next day buttons, and a bottom sheet on phones.
- README clip replaced.

## 2026-12-18: Wider Baltic box
- Baltic region widened to 52.5-63.0 N, 14.0-34.0 E, which brings a second likely source (near St Petersburg) inside.
- `scripts/sources_eval.py` can plant jammers in a chosen area and scores sources there on their own; planted ranges go up to 450 km.
- Uncertainty radius of every source widened (factor 1.5 to 2.6) after those tests.

## 2026-12-18: Likely sources on the map (Baltic)
- New `gnss_hunter.sources`: finds several jammers per day with a cross-validated multi-source fit, and reports one only if two 6-hour windows agree. `scripts/sources_eval.py` measures it on synthetic days.
- `export` publishes sources as res-5 cells with a radius rounded up to 5 km, at least 7 full days late, Baltic only; everything else is refused. The 1-day delay for area maps now also counts full days.
- Map: "Likely sources" layer with a toggle, uncertainty circle and explanation. Workflow: separate step for the older day, after the daily map is committed.
- Fix: a trace point at exactly midnight put a second date in the Black Sea grid of 2026-12-10, which `export` refused; `aggregate` now drops points of other dates. It would have stopped the daily job.
- Fix: the daily job failed once on GitHub's limit for anonymous API calls; on GitHub, `ingest` now sends the workflow's own short-lived token with that one lookup.
- Fresh review: 8 main findings, all fixed; the main one (synthetic test too kind where MLAT is missing) is why the layer is limited to the Baltic. 53 tests pass.

## 2026-12-18: Phase 5b review fixes and full re-run
- Fresh review of everything since M4: 9 findings, all fixed. Detection: MLAT speed check now one-sided (a spoofer faking a stationary aircraft is no longer hidden), and MLAT-confirmed spoofing must last 60 s. Pipeline: prune keeps the day just ingested, 60 s network timeouts, 1 GB disk margin on CI, bot rebases before pushing, export refuses hourly grids, workers return Arrow tables. Map: stale responses ignored. 47 tests pass.
- Every number in `docs/validation.md` re-run; old and new side by side there. Real spoofing events: still 0 in all four regions.

## 2026-12-18: Less local storage
- Parquet written with zstd level 9: the reference day's four regions shrink from 66 to 56 MB with identical contents.
- `ingest --keep-days N` (default 7) deletes local day files older than the newest N days after each run. Test added; 44 tests pass.

## 2026-12-18: PC safeguards
- `ingest` on a personal machine: half the cores by default (`--workers`), below-normal priority, stops before writing if the data drive would fall under 10 GB free; streaming means no raw release on disk. Test for the defaults and the disk check; 43 tests pass.

## 2026-12-18: Four regions
- `ingest` reads all regions in `REGIONS` (Baltic, Black Sea, Eastern Mediterranean, Middle East) in one pass by default; `convert` takes `{out_path: bbox}`. The daily workflow detects, grids and exports each region; the map has a region selector.
- `detect`: MLAT fixes count only when the MLAT track's own speed matches the reported ground speed within 50%. Removed 5 false spoofing labels from stuck MLAT near Tel Aviv. Test tracks now move at their stated 450 kt.
- `scripts/compare_gpsjam.py` works for any region. Results per region in `docs/validation.md`.

## 2026-12-17: Jamming and spoofing layers on the map
- `aggregate.grid` also counts jamming and spoofing aircraft per cell; `export` writes `[n_aircraft, n_affected, n_jamming, n_spoofing]` per cell.
- Map: a "Show" selector switches between all disruption, jamming and spoofing; the popup gives all three counts. 2026-12-15: 8,993 cells with affected aircraft, 8,860 with jamming, 0 with spoofing (as in M4).

## 2026-12-17: Faster ingest
- `ingest` streams the release into the parser (no raw copy on disk), skips trace files with no point in the region using a byte regex before JSON parsing, and parses in a process pool. On a 1.9 GB sample: 33 s before, 7.2 s on one core, 4.1 s on 4. Full 2026-12-15 output matches the old file (one row now correctly has unknown ground state).
- Test: the prefilter never misses a point inside the box (random points, two boxes, compact and spaced JSON). 40 tests pass.

## 2026-12-17: Phase 5a, public map on GitHub Pages
- `gnss_hunter.export`: daily grid to `site/data/<region>/<day>.json` (counts per H3 res-6 cell) and `site/data/index.json`; refuses days inside the 1-day delay and cells finer than res 6; drops cells with fewer than 3 aircraft. 3 tests; 39 tests pass.
- `site/index.html`: MapLibre map with day selector, legend, hover counts, method and policy notes, adsb.lol ODbL and OpenStreetMap credits. Checked in a local browser with the 2026-12-15 data (13,180 hexagons).
- `.github/workflows/site.yml`: daily refresh (day before yesterday) and Pages deploy. README links the map and lists the pipeline commands.
- First Actions test run of the refresh (2026-12-15) found two setup bugs: no `setup-uv@v10` tag (pinned v10.4.2) and `aggregate` not creating `data/events/<region>`. Run 50141459106 then passed: refresh 6m33s (ingest, detect, export), deploy 16s. The output matched the committed JSON, so no data commit.

## 2026-12-17: Phase 4, rigorous spoofing detection (M4)
- `ingest --release mlatonly-0` fetches adsb.lol's MLAT-only day; `detect(path, mlat_path)` adds a sustained ADS-B-vs-MLAT mismatch flag (`detect.mlat_file()` finds the file automatically in `detect`/`aggregate`).
- Jumps skip readsb stale positions; the spoofing label needs MLAT-confirmed false positions at good integrity or a jump out and back; a lone aircraft's spoofing label becomes unknown after corroboration.
- `inject.spoof()` and `scripts/spoofing_eval.py`: 10 synthetic spoofers, recall 0.972, precision 0.998 per aircraft; no false spoofing labels without a spoofer.
- Real 2026-12-15: 0 spoofing events (863 jamming, 36 unknown). Three worked examples in `docs/validation.md`: the M2 "spoofing" events were false first positions after jamming; good-integrity MLAT mismatches were MLAT errors near airports; low-integrity false positions (up to 193 km off) stay unknown.
- Fresh-agent review found 2 labelling bugs, fixed with tests: low-integrity mismatches without jumps were labelled jamming, and the jump rule ignored MLAT that agreed with the position. Also fixed: `mlat_file` on a bare filename, the eval's report loop, synthetic MLAT noise scale. Numbers above are after the fixes.
- New event columns: `n_mlat_mismatch`, `n_mlat_mismatch_good_nic`, `max_mlat_km`; corroborate adds `spoof_neighbors`. 36 tests pass.

## 2026-12-16: Phase 3b, jammer localization with calibrated uncertainty (M3 complete)
- `gnss_hunter.localize`: `prepare()` turns detector points and kept events into a thinned km-frame dataset; `fit_nls` (logistic boundary least squares) and `fit_horizon` (radio-horizon circle fit on boundary crossings); Jacobian and aircraft-bootstrap covariances; ellipse and Mahalanobis helpers.
- `scripts/localization_eval.py`: 40 injected jammers. NLS median error 2.7 km (90th pct 6.5 km); horizon fit 12.4 km (77.1 km). Raw ellipses are overconfident; bootstrap scaled 1.69x held the truth in 18 of 20 held-out trials at 95% (`docs/validation.md`).
- Fresh-agent review found 4 bugs in the uncertainty code, all fixed with tests (bootstrap copies, collapsing edge width, singular covariance, robust-loss scaling), plus a crossing time-gap limit and deterministic thinning. Numbers above are from after the fixes.
- `detect.points()` now includes `alt_baro`. scipy added. Soft jammer edges no longer overflow.
- Repaired mixed text encodings in `docs/design-log.md` (some ² signs were not UTF-8 on GitHub).
- 29 tests pass.

## 2026-12-16: Phase 3a, synthetic-jammer injection harness
- `gnss_hunter.inject`: `Jammer` (position, mast height, power range, on/off times, soft edge, dropout share), `clean()` removes real interference from eligible aircraft, `inject()` applies jammers with a radio-horizon reach model and returns the truth mask.
- `scripts/injection_eval.py`: 20 random jammers in cleaned real Baltic traffic. No false alarms without a jammer; pooled recall 0.970, precision 0.981 per aircraft. This is an upper bound, since the injected signs are the detector's own (`docs/validation.md`).
- 5 new tests (horizon value, horizon vs altitude, clean, detection only inside reach, time window); 21 tests pass. numpy added.

## 2026-12-16: Phase 2b, artifact filter, H3 grid, gpsjam check (M2 complete)
- `gnss_hunter.aggregate`: corroboration filter (an event needs 2 other aircraft nearby in time and space), then distinct affected/total aircraft per H3 res-6 cell per day and per hour.
- `scripts/compare_gpsjam.py`: compares our daily shares with gpsjam.org's same-day res-4 file. Rankings agree (Pearson 0.75, Spearman 0.67), and all 59 of gpsjam's >10% hexes are also >10% for us; our levels are higher, so they are not comparable. Details in new `docs/validation.md`.
- Artifact filter drops 43 of 897 events (4.8%).
- Fresh-agent review found two bugs, both fixed with tests: spoofs longer than 5 min or one-way were silently dropped (now 2 spoofing events on 2026-12-15, unchecked), and duplicate timestamps multiplied rows.
- `detect` gains `USE_DROPOUT` (for the comparison) and `points()`; 16 tests pass. `h3` added.

## 2026-12-16: Phase 2a, event detector with labels
- `gnss_hunter.detect`: per-point degraded / dropout / jump flags, merged into per-aircraft events labelled jamming, spoofing or unknown. Writes `data/events/<region>/<day>.parquet`.
- `scripts/profile_events.py` re-creates the numbers below.
- First run, Baltic 2026-12-15: 894 events from 384 of 837 eligible aircraft; 865 jamming, 29 unknown, 0 spoofing. 259 events are MLAT-dropout only and may be coverage artifacts (phase 2b). Degraded events start most often near the Gulf of Finland and east of Kaliningrad; not yet checked against public reports (phase 2b).
- 6 detector tests on synthetic tracks (healthy, integrity collapse, MLAT dropout, spoof jump, never-good avionics, single glitch); 11 tests in total.

## 2026-12-16: Phase 1b, first real data (M1 complete)
- MIT licence added for the code; data stays ODbL.
- `gnss_hunter.ingest`: downloads one adsb.lol day, streams the split tar, keeps one region box, writes zstd Parquet, deletes raw parts. Download sizes checked against the GitHub API.
- First run: 2026-12-15, Baltic box, 956 aircraft, 553,729 points, 12.2 MB Parquet, 240 s. Raw 3.4 GB deleted after conversion.
- `docs/schema.md` (columns plus measured numbers) and `scripts/profile_parquet.py` (re-creates those numbers).
- `docs/data-access.md`: tar layout confirmed (traces are gzip; an `acas/` folder also exists).
- Fresh-agent review found no data-loss bugs. Fixed two edge cases it found: unknown altitude was stored as `on_ground = False` (now null), and points shorter than 8 fields would abort a run. The 2026-12-15 file was made before the first fix; the reviewer counted 1 affected point, which changes none of the quoted numbers.
- Tests: 5 passing.
- Repo published at https://github.com/townesbrownt/gnss-interference-hunter (public). History rewritten once to drop co-author trailers, at Townes's request.

## 2026-12-16: Phase 1a, project skeleton
- Publishing policy settled and recorded: affected-area maps at H3 res 6, 1 day late; source estimates at H3 res 5, 7 days late. Stated in README.
- Jamming vs spoofing labelling moved up to M2 (plan and design log).
- Added `pyproject.toml` (uv, hatchling), `src/gnss_hunter/` package, `tests/test_smoke.py`, `uv.lock`; `uv run pytest` passes (1 test).
- Added `README.md` with setup, ODbL credit and publishing policy.
- Added `docs/data-access.md`: adsb.lol release naming, sizes, trace point format, working rules.

## 2026-12-16: Data location
- Data lives in the repo's git-ignored `data/` on B:, per Townes; raw days deleted after conversion (design log).

## 2026-12-16: Drop OpenSky
- Removed OpenSky from the plan at Townes's request; adsb.lol plus ADS-B Exchange monthly samples cover all milestones (design log entry).
- GitHub CLI now installed on Townes's PC.

## 2026-12-16: Phase 0, project setup
- Initialized the git repository (`main`), repo-local author set to Townes Brown-Tomas.
- Added `.gitattributes` so line endings stay LF across Windows and CI.
- Added `docs/plan.md`: phased plan mapping milestones M1 to M5 into small, check-in-sized steps.
- Recorded the setup decisions (repo root, Python tooling, data drive proposal) in `docs/design-log.md`.
- Checked the local environment: Python 3.13, uv 0.10, git 2.56 installed; duckdb, pyarrow and h3 not yet installed; GitHub CLI not installed; free space B: 187 GB, D: 410 GB.
- Open before M1: the responsible-publishing policy and the data drive (see `docs/plan.md`).
