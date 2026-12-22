# GNSS Interference Hunter

**In some parts of the world, aircraft lose GPS every day because someone is drowning out the signal or faking it. This project shows where that happens, and estimates where it is coming from.**

GPS is easy to take for granted. Planes, ships, phones and even clocks lean on it, yet its signal is so faint by the time it reaches us that a transmitter on the ground can drown it out. Some go further and send out a convincing fake, so a receiver believes it is somewhere it is not. From the outside, both are invisible: there is nothing to see, and rarely anyone to tell you it is happening.

Aircraft give it away. Airliners constantly broadcast where they are, and anyone can listen. When many of them lose GPS in the same patch of sky, that is a clue. GNSS Interference Hunter collects those clues from thousands of flights and turns them into a map anyone can read. Pick a region and a day, and you can see where GPS was in trouble and how badly. Around the Baltic Sea it goes a step further, working backwards from which planes were hit, and which were not, to where the source is likely to be.

It needs no special equipment and no secret data, and it updates itself every day. It is also open about what it does not know: every likely source comes with a circle showing how far off it could be, and the method is tested on made-up jammers whose true location is known. The aim is simple: to make an invisible problem visible, using information that was already in the air.

A daily atlas of where aircraft report degraded satellite navigation. The pipeline compares public ADS-B observations across aircraft and regions, looking for patterns consistent with interference.

**Current status** · The Baltic, Black Sea, Eastern Mediterranean and Middle East maps update on a delayed schedule. Colored cells describe aircraft reports. Source estimates are uncertain hypotheses and are published only for the Baltic. Blank areas can reflect insufficient coverage.

[Interference atlas](https://townesbrownt.github.io/gnss-interference-hunter/) · [With streets](https://townesbrownt.github.io/gnss-interference-hunter/?view=streets) · [Latest refresh and deployment](https://github.com/townesbrownt/gnss-interference-hunter/actions/workflows/site.yml)

## Start here

| Goal | Where to start |
| --- | --- |
| Explore the map | Choose a region and a day on the strip, compare it with the previous available day, play through the days, or select a likely jammer or a false position. Every control works over the outline and over streets. |
| Run offline | [Quick start](#quick-start) uses the bundled atlas and published grids. No archive download is required. |
| Understand the implementation | [Pipeline](#pipeline) · [Python package](src/gnss_hunter/) · [Atlas](site/atlas.mjs) · [Public data format](docs/schema.md) |
| Check the evidence | [Results](#evidence) · [Validation and limitations](docs/validation.md) · [Verification guide](CONTRIBUTING.md) |
| Review data releases | [Publishing policy](#publishing-policy) · [Export gate](src/gnss_hunter/export.py) · [Data access](docs/data-access.md) |
| Find a design decision | [Design log](docs/design-log.md) · [Plan](docs/plan.md) · [Changelog](CHANGELOG.md) |

[![Baltic daily atlas showing the share of aircraft affected in each published cell](docs/atlas.png)](https://townesbrownt.github.io/gnss-interference-hunter/)

## Quick start

Run this command from the repository root, then open [the local atlas](http://127.0.0.1:8000/).

```sh
python -m http.server 8000 --bind 127.0.0.1 --directory site
```

The outline view works offline. The street view uses online tiles. The maps use [adsb.lol](https://www.adsb.lol/) aircraft data under the [Open Database License](https://opendatacommons.org/licenses/odbl/1.0/).

**Read a change in context.** Pick a region and date. Raise the minimum aircraft count to hide poorly sampled areas. Compare with the preceding available date to see changes in percentage points for cells that meet that minimum on both dates. Check sensitivity to see which changes keep their direction if one aircraft on each date was misclassified. Blank space means insufficient published coverage. Gray in the sensitivity view includes changes too small to pass the check.

## Pipeline

1. [Ingest](src/gnss_hunter/ingest.py) streams one observation day and keeps regional samples locally.
2. [Detection](src/gnss_hunter/detect.py) separates suspected jamming, suspected spoofing and unknown events. [Aggregation](src/gnss_hunter/aggregate.py) counts aircraft by cell.
3. [Source fitting](src/gnss_hunter/sources.py) evaluates possible origins and uncertainty. [Export](src/gnss_hunter/export.py) applies the publication rules.
4. The [atlas](site/atlas.mjs) displays only release files, over a [local outline](site/outline.mjs) or [online streets](site/streets.mjs).

## Publishing policy

Daily affected-area cells require at least three aircraft, H3 resolution 6 and at least one full UTC day following the observation day. Hourly grids stay local. Only Baltic source estimates can be published. They use H3 resolution 5 centers after at least seven full UTC days following the observation day. The uncertainty radius includes the displacement to the center and rounds upward to a 5 km step. See [the export gate](src/gnss_hunter/export.py) and [validation](docs/validation.md).

The [site workflow](.github/workflows/site.yml) publishes eligible updates. Commits named `Map data for …` and `Source estimates for …` refresh public data. The [changelog](CHANGELOG.md) covers software and methodology changes.

## Evidence

The evaluation below uses December 15, 2026 observations unless otherwise noted. Synthetic trials are labeled separately. New map dates do not change those results. See [validation](docs/validation.md) for the exact dates, sample sizes, scripts and bounds.

| Check | Result |
|---|---|
| Agreement with [gpsjam.org](https://gpsjam.org/) per res-4 hexagon (rank correlation) | Baltic 0.67, Black Sea 0.66, Eastern Mediterranean 0.69, Middle East 0.64 |
| gpsjam's hexagons over 10% affected that we also put over 10% | Baltic 59 of 59; other three regions 65 of 80 |
| Synthetic jammers planted in real traffic (20 trials) | recall 0.970, precision 0.986 |
| Synthetic spoofers, Baltic traffic with MLAT (10 trials each) | recall 0.92 for a sudden offset, 0.70 for a slow drift, 0.94 for many aircraft sent to one spot; precision 0.996 or better; 0 false spoofing labels without a spoofer |
| The same Baltic trials without MLAT, which the Middle East and Black Sea nearly lack | recall 0.84, precision 0.89 for one shared spot; recall only 0.10 and 0.05, precision 0.60 and 0.55, for a sudden offset and a slow drift; 2 false spoofing labels without a spoofer |
| Several jammers at once, as on the map (160 synthetic days, position fit not tuned on them) | median error 4.7 and 6.2 km across the Baltic, 9.1 and 9.6 km near St Petersburg, where aircraft are tracked from one side only; 1 of 84 reported sources false; 27 of 32 findable jammers found across the Baltic, about half in the St Petersburg runs |
| Jammer position from aircraft (40 synthetic trials) | median error 2.7 km, 90th percentile 6.6 km; 95% ellipse held the truth in 19 of 20 held-out trials |
| Real events kept on the day | 3,035 jamming, 126 unknown, 116 spoofing (45 in the Eastern Mediterranean, 71 in the Middle East, none in the Black Sea or the smaller Baltic box) |
| Real spoofing seen as crowds on one spot | 45 aircraft, from under 1,000 to 41,000 ft, claimed one spot beside Amman's Queen Alia airport. The same cell came up on five of the eleven days from December 10 to 20. [OPSGROUP's pilot reports](https://ops.group/dashboard/wp-content/uploads/2024/09/GPS-Spoofing-Technical-Guide-WG2024-OG2.pdf) name the same airport as the usual false position since August 2024 |

The Baltic figures for 2026-12-15 use the smaller box in place before 2026-12-18 (see [validation](docs/validation.md)).

What these do not show: synthetic tests reuse the signs the detector looks for, so they test the pipeline, not whether real jamming looks like the model; the gpsjam comparison covers one day; there is almost no MLAT over the Black Sea and Middle East, so spoofing there is seen only as position jumps or as several aircraft claiming one spot at once. The highest-interference hexagons in the Baltic sit along the Kaliningrad border, the area public reporting names as the region's most persistent interference zone ([Defense News, 2025-07-02](https://www.defensenews.com/global/europe/2025/07/02/researchers-home-in-on-origins-of-russias-baltic-gps-jamming/)).

<details>
<summary>Software performance and reproduction commands</summary>

**Measured software costs.** Counting cells for the atlas uses a small index instead of a scan. `node scripts/bench_coverage.mjs baltic 2026-12-17` checks the index against direct scans and times both. Earlier pipeline timings, and the commit that can repeat them, are in [validation](docs/validation.md).

</details>

<a id="setup"></a>

## Reproduce the analysis

See [dependencies and tests](CONTRIBUTING.md) before downloading data. The example export commands write into the public site tree. Review any resulting changes before committing. The [data access guide](docs/data-access.md) explains the input releases and storage requirements.

<details>
<summary>Example data-processing commands</summary>

```
uv run python -m gnss_hunter.ingest 2026-12-15                       # adsb.lol day -> Parquet, all regions in one pass
uv run python -m gnss_hunter.ingest 2026-12-15 --release mlatonly-0  # independent MLAT positions
uv run python -m gnss_hunter.aggregate data/parquet/baltic/2026-12-15.parquet       # events + H3 grid
uv run python -m gnss_hunter.export data/grid/baltic/2026-12-15-daily-res6.parquet  # map data in site/
uv run python -m gnss_hunter.sources data/parquet/baltic/2026-12-15.parquet  # likely jammer positions (local only)
uv run python -m gnss_hunter.export data/sources/baltic/2026-12-15.json      # coarse cells for the map, after 7 days
```

The `site` workflow in `.github/workflows/site.yml` runs these daily for the day before yesterday (source estimates: for the day 8 days ago) and deploys `site/` to GitHub Pages.

On a personal machine `ingest` uses half the CPU cores at below-normal priority, stops if the data drive would fall under 10 GB free, saves nothing of the raw release, and keeps only the newest 7 days of local files (`--keep-days`).

</details>

## Data

Aircraft data from [adsb.lol](https://www.adsb.lol/), licensed under the [Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1.0/). See [data access](docs/data-access.md).

## License

Code is MIT licensed (see [LICENSE](LICENSE)). Aircraft data is ODbL 1.0 from adsb.lol. The atlas uses Natural Earth boundaries via world-atlas. Bundled h3-js and font notices are in `site/vendor/`. The street view credits OpenFreeMap, OpenMapTiles and OpenStreetMap contributors.
