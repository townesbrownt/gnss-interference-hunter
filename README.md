# GNSS Interference Hunter

**In some parts of the world, aircraft lose GPS every day because someone is drowning out the signal or faking it. This project shows where that happens, and estimates where it is coming from.**

GPS is easy to take for granted. Planes, ships, phones and even clocks lean on it, yet its signal is so faint by the time it reaches us that a transmitter on the ground can drown it out. Some go further and send out a convincing fake, so a receiver believes it is somewhere it is not. From the outside, both are invisible: there is nothing to see, and rarely anyone to tell you it is happening.

Aircraft give it away. Airliners constantly broadcast where they are, and anyone can listen. When many of them lose GPS in the same patch of sky, that is a clue. GNSS Interference Hunter collects those clues from thousands of flights and turns them into a map anyone can read. Pick a region and a day, and you can see where GPS was in trouble and how badly. Around the Baltic Sea it goes a step further, working backwards from which planes were hit, and which were not, to where the source is likely to be.

It needs no special equipment and no secret data, and it updates itself every day. It is also open about what it does not know: every likely source comes with a circle showing how far off it could be, and the method is tested on made-up jammers whose true location is known. The aim is simple: to make an invisible problem visible, using information that was already in the air.

[![Baltic daily atlas showing the share of aircraft affected in each published cell](docs/atlas.png)](https://townesbrownt.github.io/gnss-interference-hunter/)

[Daily atlas](https://townesbrownt.github.io/gnss-interference-hunter/) · [Street map](https://townesbrownt.github.io/gnss-interference-hunter/detail.html) · [Earlier map recording](docs/demo.gif)

**Read a change in context.** Pick a region and date. Raise the minimum aircraft count to hide poorly sampled areas. Compare with the preceding available date to see changes in percentage points for cells that meet that minimum on both dates. Check sensitivity to see which changes keep their direction if one aircraft on each date was misclassified. Blank space means insufficient published coverage. Gray in the sensitivity view includes changes too small to pass the check.

The default atlas runs from local files, including its basemap. From the repository root run `python -m http.server 8000 --bind 127.0.0.1 --directory site` and open [the local atlas](http://127.0.0.1:8000/). The optional street map requires internet access. To reproduce the image with Chrome and playwright-core, run `node scripts/capture_preview.mjs` while the server is running.

## In technical terms

Open pipeline that detects GNSS jamming and spoofing from public ADS-B aircraft data, estimates where interference sources are with honest uncertainty, and publishes a daily map. Plan and status: `docs/plan.md`; changes: `CHANGELOG.md`; decisions and reasons: `docs/design-log.md`.

**Map:** https://townesbrownt.github.io/gnss-interference-hunter/ (Baltic, Black Sea, Eastern Mediterranean, Middle East; updated daily, at least 1 day late).

**Measured software costs.** On a Baltic day with independent MLAT data, extracting both events and eligible points fell from 0.761 to 0.399 seconds on one Windows PC. This excludes ingestion, source fitting and publishing. Run `uv run python scripts/bench_pass.py data/parquet/baltic/2026-12-15.parquet` with both input files present. For a wider comparison, `uv run python scripts/bench_grid.py data/parquet/baltic/2026-12-15.parquet` reads local Parquet, corroborates events and builds both grids in memory. Median time fell from 1.285 to 0.738 seconds, including extraction. For the atlas counters, `node scripts/bench_coverage.mjs baltic 2026-12-17` compares the index with direct cell scans. See [validation](docs/validation.md) for the timing limits.

## What it does

1. **Ingest:** streams one day of [adsb.lol](https://www.adsb.lol/) aircraft traces (about 4.4 GB), keeps the points inside four regions, and writes Parquet. A byte-level prefilter skips the 90%+ of traces that never enter a region, so the whole daily run takes about 1.5 minutes on GitHub's runner.
2. **Detect:** per aircraft, finds collapsed GPS integrity, lost GPS positions while the aircraft is still heard (placed by multilateration instead), position jumps, and reported positions that disagree with independent multilateration (MLAT). Each event is labelled jamming, spoofing or unknown, and kept only if at least 2 other aircraft nearby have events too.
3. **Map:** counts affected aircraft per H3 hexagon (about 36 km²) and publishes a daily map with separate jamming and spoofing layers.
4. **Locate (Baltic):** fits one or more jammer positions to where aircraft lose GPS, with an uncertainty radius calibrated on synthetic jammers, and shows them on the map as coarse cells at least 7 days late.

## Results so far (2026-12-15 unless stated, every figure from a script in `scripts/`, details in [docs/validation.md](docs/validation.md))

| Check | Result |
|---|---|
| Agreement with [gpsjam.org](https://gpsjam.org/) per res-4 hexagon (rank correlation) | Baltic 0.67, Black Sea 0.66, Eastern Mediterranean 0.69, Middle East 0.64 |
| gpsjam's hexagons over 10% affected that we also put over 10% | Baltic 59 of 59; other three regions 65 of 80 |
| Synthetic jammers planted in real traffic (20 trials) | recall 0.970, precision 0.986 |
| Synthetic spoofers with MLAT (10 trials) | recall 0.949, precision 0.994; 0 false spoofing labels without a spoofer |
| Several jammers at once, as on the map (160 synthetic days, position fit not tuned on them) | median error 4.7 and 6.2 km across the Baltic, 9.1 and 9.6 km near St Petersburg, where aircraft are tracked from one side only; 1 of 84 reported sources false; 27 of 32 findable jammers found across the Baltic, about half in the St Petersburg runs |
| Jammer position from aircraft (40 synthetic trials) | median error 2.7 km, 90th percentile 6.6 km; 95% ellipse held the truth in 19 of 20 held-out trials |
| Real events kept on the day | 3,115 jamming, 149 unknown, 0 spoofing across the four regions |

The Baltic figures for 2026-12-15 use the smaller box in place before 2026-12-18 (see `docs/validation.md`).

What these do not show: synthetic tests reuse the signs the detector looks for, so they test the pipeline, not whether real jamming looks like the model; the gpsjam comparison covers one day; there is almost no MLAT over the Black Sea and Middle East, so spoofing there is seen only as position jumps. The highest-interference hexagons in the Baltic sit along the Kaliningrad border, the area public reporting names as the region's most persistent interference zone ([Defense News, 2025-07-02](https://www.defensenews.com/global/europe/2025/07/02/researchers-home-in-on-origins-of-russias-baltic-gps-jamming/)).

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
uv run python -m gnss_hunter.sources data/parquet/baltic/2026-12-10.parquet  # likely jammer positions (local only)
uv run python -m gnss_hunter.export data/sources/baltic/2026-12-10.json      # coarse cells for the map, after 7 days
```

The `site` workflow in `.github/workflows/site.yml` runs these daily for the day before yesterday (source estimates: for the day 8 days ago) and deploys `site/` to GitHub Pages.

On a personal machine `ingest` uses half the CPU cores at below-normal priority, stops if the data drive would fall under 10 GB free, saves nothing of the raw release, and keeps only the newest 7 days of local files (`--keep-days`).

## Data

Aircraft data from [adsb.lol](https://www.adsb.lol/), licensed under the [Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1.0/). See `docs/data-access.md`.

## Publishing policy

Daily affected-area cells require at least three aircraft, H3 resolution 6 and at least one full UTC day following the observation day. Hourly grids stay local. Only Baltic source estimates can be published. They use H3 resolution 5 centers after at least seven full UTC days following the observation day. The uncertainty radius includes the displacement to the center and rounds upward to a 5 km step. See [the export gate](src/gnss_hunter/export.py) and [validation](docs/validation.md).

## License

Code is MIT licensed (see `LICENSE`). Aircraft data is ODbL 1.0 from adsb.lol. The atlas uses Natural Earth boundaries via world-atlas. Bundled h3-js and font notices are in `site/vendor/`. The detailed view credits OpenFreeMap, OpenMapTiles and OpenStreetMap contributors.
