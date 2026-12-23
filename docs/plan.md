# Phased plan

Each phase is small enough to finish in one session and ends with a check-in with Townes. Milestones M1 to M5 are from `docs/BRIEF.md`.

| Phase | Milestone | Scope | Done when |
|---|---|---|---|
| 0 | setup | Git repo, changelog, this plan, environment check | Done 2026-12-16 |
| 1a | M1 | `pyproject.toml` (uv), package skeleton, pytest, `docs/data-access.md` | Done 2026-12-16 |
| 1b | M1 | Downloader for one adsb.lol day, extract only one region's traces, convert to Parquet; `docs/schema.md` | Done 2026-12-16 |
| 2a | M2 | Per-aircraft event detector (NIC/NACp drop, rc blow-up, position loss while heard), each event labelled jamming / spoofing / unknown | Done 2026-12-16 |
| 2b | M2 | Coverage-artifact filter, H3 hourly/daily aggregation | Done 2026-12-16 (`docs/validation.md`) |
| 3a | M3 | Synthetic-jammer injection harness | Done 2026-12-16 |
| 3b | M3 | NLS and radio-horizon localization, covariance + bootstrap uncertainty | Done 2026-12-16 (`docs/validation.md`) |
| 4 | M4 | Rigorous spoofing tests: stale-safe jumps, MLAT check, neighbour rule (shared false location and slow drag-off not yet tested) | Done 2026-12-17 (`docs/validation.md`) |
| 5a | M5 | Static map page (MapLibre) on GitHub Pages, scheduled refresh | Done 2026-12-17 |
| 5b | M5 | README with real results, clip, fresh-agent review, every number re-run | Done 2026-12-18 (review: 9 findings fixed; re-run table in `docs/validation.md`; clip is a 5-frame GIF, `docs/demo.gif`) |
| housekeeping | - | Faster ingest, four regions, jamming/spoofing layers, PC safeguards, storage cap | Done 2026-12-18 |

## Done after M5
- 2026-12-20 · Local atlas, matched-day comparison, sparse-coverage sensitivity check, bounded street map cache, shared event extraction and hourly visit aggregation. See [validation](validation.md). Publication remains a separate step.
- One atlas with two backgrounds, one path through detection, spoofing found from crowds on one spot, playback: 2026-12-22 (`docs/validation.md`).
- Tested and left out: fitting several days together, 2026-12-22 (`docs/validation.md`).
- Source-location layer, Baltic only: 2026-12-18 (`docs/validation.md`).

## Open after M5
- Source locations outside the Baltic. Tested again on 2026-12-22 and still unreliable. Aircraft that vanish mid-route were tested as evidence on 2026-12-23. They help only in the Eastern Mediterranean, and mostly with jammers that do not run every day (`docs/validation.md`). Needs a view of receiver coverage that does not depend on GPS.
- Spoofing by slow drag-off or a fixed offset is almost invisible without MLAT (recall 0.05 and 0.10). Needs another independent check, such as speed or heading against position.
- Thin out old map days in git within about 2 years (about 320 MB a year at four regions).

## Publishing policy
Daily areas require three aircraft, H3 resolution 6 and one full UTC day after the data day. Baltic source estimates require H3 resolution 5, seven full UTC days and uncertainty rounded up in 5 km increments. See the design log.

## Post-M5 · Atlas navigation

Completed December 20. Measure drag and wheel frame intervals, test zoom-out after a pause and check exact reset. Next field check is sustained movement across cache edges on a physical phone.

## Post-M5 · Predictive rendering

Completed December 20. Share one renderer between the synchronous path and a predictive worker. Measure time across cache edges and verify the fallback. Physical phones and memory pressure remain field checks.

## Rules that apply to every phase
- Record design decisions in `docs/design-log.md`, changes in `CHANGELOG.md`.
- No README number without a script that produces it.
- Data sources: adsb.lol (primary) and ADS-B Exchange monthly samples; no OpenSky (see design log).
- Ask Townes before any download over 5 GB, any install of system software, and any push.
