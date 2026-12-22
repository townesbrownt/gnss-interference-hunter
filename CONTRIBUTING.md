# GNSS Interference Hunter · developer guide

Start with the [atlas and scope](README.md). The [plan](docs/plan.md) separates finished work from open questions. Use the [validation record](docs/validation.md) when interpreting results.

## Where changes belong

| Area | Source of truth | Check |
| --- | --- | --- |
| Input data | [Ingestion](src/gnss_hunter/ingest.py), [data access](docs/data-access.md) and [schema](docs/schema.md) | [Ingest tests](tests/test_ingest.py) |
| Event and coverage counts | [Detection](src/gnss_hunter/detect.py) and [aggregation](src/gnss_hunter/aggregate.py) | [Event tests](tests/test_detect.py) and [grid tests](tests/test_aggregate.py) |
| Location hypotheses | [Source fitting](src/gnss_hunter/sources.py) | [Source tests](tests/test_sources.py) and [validation](docs/validation.md) |
| Publication | [Export gate](src/gnss_hunter/export.py) and [site workflow](.github/workflows/site.yml) | [Publication tests](tests/test_export.py) |
| Map interaction | [Overview](site/atlas.mjs), [renderer](site/render.mjs), [worker](site/predict.mjs) and [street view](site/detail.html) | [Coverage tests](tests/coverage.test.mjs) and [worker tests](tests/worker.test.mjs) |

## Verify a change

Use Python 3.11 or newer, uv and a recent Node.js. Run from the repository root. The regular tests use fixtures and do not need the daily archive.

```sh
uv sync --locked
uv run pytest -q -rs
node --test tests/coverage.test.mjs tests/worker.test.mjs
```

For map changes, [serve the bundled site](README.md#quick-start). Check dates, filters and comparison mode. [Pan and zoom](scripts/bench_pan.mjs) and [long drags](scripts/bench_travel.mjs) have separate benchmarks. Record the dataset and environment for new timings.

## Keep public data separate

Only [policy-compliant exports](README.md#publishing-policy) belong in [site/data](site/data/). Never commit raw archives, local hourly grids or precise source estimates. Keep all publication decisions in the export gate. Preserve the [ODbL attribution](README.md#license) and distinguish suspected events from verified observations.

The scheduled job can advance main during development. Fetch before publishing and review any new data commits. To see implementation history without daily grids, use `git log --oneline -- . ':(exclude)site/data/**'`. To inspect only data publication, use `git log --oneline -- site/data`.

## Keep the repository easy to navigate

- Update the [README](README.md) when a default, capability, limitation or entry point changes. Describe the current behavior once.
- Keep reviewable changes together. Use short commit subjects naming the component and the outcome. Separate generated data refreshes from software changes.
- Put a brief user-visible summary in the [changelog](CHANGELOG.md). Put the rationale, alternatives and tradeoffs in the [design log](docs/design-log.md). Link the existing explanation instead of repeating it.
- Keep local runs, private inputs and scratch files outside tracked paths. Before committing, inspect `git status --short`, `git diff --cached --stat` and `git diff --cached --check`. Check relative links from the file containing them.
