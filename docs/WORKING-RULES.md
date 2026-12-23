# Working rules: gnss-interference-hunter

Open pipeline that detects GNSS jamming and spoofing from public ADS-B aircraft data, estimates where interference sources are with honest uncertainty, and publishes a regularly updated public map. Portfolio project for Townes Brown-Tomas (EE, Texas State, Dec 2026; GitHub `townesbrownt`), aimed at defense jobs.

The full project brief (prior art, data sources, method, milestones) is in [BRIEF.md](BRIEF.md). Read it before starting work.

## How to work in this repo
- Start each session by checking `docs/design-log.md` and the milestone list in the brief, then say which milestone you are on.
- Before M1 work, settle the responsible-publishing question in the brief with Townes and record the answer in the design log.
- Record every design decision and tradeoff in `docs/design-log.md` (what, why, alternatives rejected). Townes must be able to defend each one in an interview.
- Never invent numbers for the README. Every figure comes from a script in the repo that can be re-run, and every claim about a real interference event links to a public source.
- Before calling a milestone done, run the tests and have a fresh subagent review the diff for bugs.

## Data handling
- The adsb.lol archives are huge (hundreds of GiB per year). Check free disk space first and ask Townes before any download over 5 GB. Work one region and time window at a time.
- Keep raw downloads and Parquet outputs out of git (`data/` in `.gitignore`). Commit only small sample fixtures for tests.
- Respect source licenses: adsb.lol data is ODbL, so credit it in the README and on the map. OpenSky data needs Townes's own approved account; never put credentials in the repo.

## Local environment (Townes's Windows PC)
- Check what is installed before assuming (python, pip, duckdb, git). Ask before installing system software.
- Townes's PC has extra drives (B:, D:); ask which drive to use for `data/` before large downloads.

## Git
- Commit as Townes: `git config user.name "Townes Brown-Tomas"` and `git config user.email "townes.brownt@gmail.com"` (repo-local) before the first commit.
- Small, descriptive commits. Ask before pushing, force-pushing, or creating releases.
- When the project is done, add it to the profile README table in `townesbrownt/townesbrownt`.
