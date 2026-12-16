# Changelog

Progress log for the project, newest first. One entry per working session or milestone step. Design decisions and their reasons live in `docs/design-log.md`; this file says what changed.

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
