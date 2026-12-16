# GNSS Interference Hunter

Open pipeline that detects GNSS jamming and spoofing from public ADS-B aircraft data, estimates where interference sources are with honest uncertainty, and publishes a regularly updated map. Work in progress: see `docs/plan.md` and `CHANGELOG.md`.

## Setup

```
uv sync
uv run pytest
```

## Data

Aircraft data from [adsb.lol](https://www.adsb.lol/), licensed under the [Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1.0/). See `docs/data-access.md`.

## Publishing policy

Affected-area maps are published at H3 resolution 6 (about 36 km² per cell), 1 day late. Estimated locations of interference sources are snapped to H3 resolution 5 (about 250 km² per cell) and published 7 days late. Reasons are in `docs/design-log.md`.

## License

Code: MIT (see `LICENSE`). Data: ODbL 1.0, from adsb.lol.
