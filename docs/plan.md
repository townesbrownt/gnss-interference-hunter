# Phased plan

Each phase is small enough to finish in one session and ends with a check-in with Townes. Milestones M1 to M5 are from `docs/BRIEF.md`.

| Phase | Milestone | Scope | Done when |
|---|---|---|---|
| 0 | setup | Git repo, changelog, this plan, environment check | Done 2026-12-16 |
| 1a | M1 | `pyproject.toml` (uv), package skeleton, pytest, `docs/data-access.md` | `uv run pytest` passes on an empty test |
| 1b | M1 | Downloader for one adsb.lol day, extract only one region's traces, convert to Parquet; `docs/schema.md` | One region/day in Parquet, queried with DuckDB, tests on a small committed fixture |
| 2a | M2 | Per-aircraft event detector (NIC/NACp drop, rc blow-up, position loss while heard), each event labelled jamming / spoofing / unknown | Detector and labels unit-tested on fixtures |
| 2b | M2 | Coverage-artifact filter, H3 hourly/daily aggregation | Reproduces a publicly reported interference area (source linked); artifact rate measured |
| 3a | M3 | Synthetic-jammer injection harness | Injected jammers produce events in real traffic |
| 3b | M3 | NLS and radio-horizon localization, covariance + bootstrap uncertainty | Error and calibration numbers from a re-runnable script |
| 4 | M4 | Rigorous spoofing tests (jumps, position/velocity mismatch, shared false position, MLAT check) | Worked examples with sources |
| 5a | M5 | Static map page (MapLibre) on GitHub Pages, scheduled refresh | Map live, ODbL credit shown |
| 5b | M5 | README with real results, clip, fresh-agent review, every number re-run | Review findings fixed |

## Publishing policy
Affected-area maps at H3 res 6, 1 day late; source estimates at H3 res 5, 7 days late (design log).

## Rules that apply to every phase
- Record design decisions in `docs/design-log.md`, changes in `CHANGELOG.md`.
- No README number without a script that produces it.
- Data sources: adsb.lol (primary) and ADS-B Exchange monthly samples; no OpenSky (see design log).
- Ask Townes before any download over 5 GB, any install of system software, and any push.
