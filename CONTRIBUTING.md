# GNSS Interference Hunter · developer guide

Start with the [atlas and scope](README.md). The [plan](docs/plan.md) separates finished work from open questions. Use the [validation record](docs/validation.md) when interpreting results.

## Where changes belong

| Area | Source of truth | Check |
| --- | --- | --- |
| Input data | [Ingestion](src/gnss_hunter/ingest.py), [data access](docs/data-access.md) and [schema](docs/schema.md) | [Ingest tests](tests/test_ingest.py) |
| Event and coverage counts | [Detection](src/gnss_hunter/detect.py) and [aggregation](src/gnss_hunter/aggregate.py) | [Event tests](tests/test_detect.py) and [grid tests](tests/test_aggregate.py) |
| Location hypotheses | [Source fitting](src/gnss_hunter/sources.py) | [Source tests](tests/test_sources.py) and [validation](docs/validation.md) |
| Paths of spoofed aircraft | [Unmasking](src/gnss_hunter/unmask.py) | [Unmask tests](tests/test_unmask.py) and [evaluation](scripts/unmask_eval.py) |
| Publication | [Export gate](src/gnss_hunter/export.py) and [site workflow](.github/workflows/site.yml) | [Publication tests](tests/test_export.py) |
| Page, controls and wording | [Atlas](site/atlas.mjs), [regions and place names](site/places.mjs) and [styles](site/atlas.css) | [Site tests](tests/site.test.mjs) and [browser checks](scripts/check_site.mjs) |
| Map drawing | [Outline](site/outline.mjs), [streets](site/streets.mjs) and the [scales and painter](site/render.mjs) | [Coverage tests](tests/coverage.test.mjs) and [browser checks](scripts/check_site.mjs) |

## Verify a change

Use Python 3.11 or newer, uv and a recent Node.js. Run from the repository root. The regular tests use fixtures and do not need the daily archive.

```sh
uv sync --locked
uv run pytest -q -rs
node --test tests/coverage.test.mjs tests/site.test.mjs
```

The same commands run on GitHub for every code change. With the site served and playwright-core installed in a folder, `node scripts/check_site.mjs http://127.0.0.1:8000/ FOLDER` clicks through every region-day and control with the network blocked. Add `--online` to cover the street view.

## Add a feature without adding a second way to do it

- **Detection and fitting.** Start from `aggregate.region_day`, which returns the events, the kept events and all points. Distances, horizons and units live in [geo.py](src/gnss_hunter/geo.py). Synthetic tests run through [trials.py](scripts/trials.py), so they use the same pipeline as real days.
- **Page controls.** `atlas.mjs` owns choices, loading and wording. A control changes `options()`, and both views draw from it. A feature that works over only one background is unfinished.
- **Map views.** Both implement the interface at the top of `atlas.mjs`. Neither loads data or writes text.
- **Colors.** Class limits and map colors are defined once in `render.mjs`. Green is for controls, yellow to dark red for affected aircraft, and purple only for likely jammers.
- **Published data.** `export.py` decides what is public. The page shows a source layer wherever the index lists one, with no region names in the page code.

For map changes, [serve the bundled site](README.md#quick-start). Check dates, filters and comparison mode. [Pan and zoom](scripts/bench_pan.mjs) and [long drags](scripts/bench_travel.mjs) have separate benchmarks. Record the dataset and environment for new timings.

## Keep public data separate

Only [policy-compliant exports](README.md#publishing-policy) belong in [site/data](site/data/). Never commit raw archives, local hourly grids or precise source estimates. Keep all publication decisions in the export gate. Preserve the [ODbL attribution](README.md#license) and distinguish suspected events from verified observations.

The scheduled job can advance main during development. Fetch before publishing and review any new data commits. To see implementation history without daily grids, use `git log --oneline -- . ':(exclude)site/data/**'`. To inspect only data publication, use `git log --oneline -- site/data`.

## Keep the repository easy to navigate

- Update the [README](README.md) when a default, capability, limitation or entry point changes. Describe the current behavior once.
- Keep reviewable changes together. Use short commit subjects naming the component and the outcome. Separate generated data refreshes from software changes.
- Put a brief user-visible summary in the [changelog](CHANGELOG.md). Put the rationale, alternatives and tradeoffs in the [design log](docs/design-log.md). Link the existing explanation instead of repeating it.
- Keep local runs, private inputs and scratch files outside tracked paths. Before committing, inspect `git status --short`, `git diff --cached --stat` and `git diff --cached --check`. Check relative links from the file containing them.
