# GNSS Interference Hunter

Open pipeline that detects GNSS jamming and spoofing from public ADS-B aircraft data, estimates where interference sources are with honest uncertainty, and publishes a regularly updated map. Work in progress: see `docs/plan.md` and `CHANGELOG.md`.

**Map:** https://townesbrownt.github.io/gnss-interference-hunter/ (Baltic, Black Sea, Eastern Mediterranean, Middle East; updated daily, at least 1 day late).

## Setup

```
uv sync
uv run pytest
```

## Pipeline

```
uv run python -m gnss_hunter.ingest 2026-12-15                       # adsb.lol day -> Parquet, all regions in one pass
uv run python -m gnss_hunter.ingest 2026-12-15 --release mlatonly-0  # independent MLAT positions
uv run python -m gnss_hunter.aggregate data/parquet/baltic/2026-12-15.parquet       # events + H3 grid
uv run python -m gnss_hunter.export data/grid/baltic/2026-12-15-daily-res6.parquet  # map data in site/
```

The `site` workflow in `.github/workflows/site.yml` runs these daily for the day before yesterday and deploys `site/` to GitHub Pages.

## Data

Aircraft data from [adsb.lol](https://www.adsb.lol/), licensed under the [Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1.0/). See `docs/data-access.md`.

## Publishing policy

Affected-area maps are published at H3 resolution 6 (about 36 km² per cell), 1 day late. Estimated locations of interference sources are snapped to H3 resolution 5 (about 250 km² per cell) and published 7 days late. Reasons are in `docs/design-log.md`.

## License

Code: MIT (see `LICENSE`). Data: ODbL 1.0, from adsb.lol.
