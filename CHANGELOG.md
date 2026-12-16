# Changelog

Progress log for the project, newest first. One entry per working session or milestone step. Design decisions and their reasons live in `docs/design-log.md`; this file says what changed.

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
