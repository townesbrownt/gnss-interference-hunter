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

## 2026-12-16: Responsible-publishing policy (open, must be settled before M1)
- Brief's default: publish aggregated maps; publish localization only at the resolution already shown in published research and news, and with a delay; state the policy in the README.
- Open: Townes to accept, change, or set the resolution and delay values.

## 2026-12-16: No OpenSky; adsb.lol primary, ADS-B Exchange samples as second source
- Decision: drop OpenSky Trino from the plan. Use adsb.lol daily dumps as the main source and the free ADS-B Exchange readsb-hist samples (first day of each month) as the independent second source for cross-checks.
- Why: Townes prefers to avoid the OpenSky account and access application. adsb.lol alone carries the integrity fields the method needs (`nic`, `rc`, `nac_p`, `sil`), so no milestone depends on OpenSky.
- Cost: no long-term second archive, so "multiple data sources" is limited to adsb.lol plus monthly ADS-B Exchange samples; cross-source checks only on the first day of each month. MLAT comparison for spoofing (M4) uses adsb.lol's own MLAT-flagged positions.
- Rejected: OpenSky Trino (account and approval needed).
