# Validation log

Each entry: what was checked, the command that re-creates the numbers, the result, and what it does and does not show.

## 2026-12-16: Baltic, 2026-12-15, against gpsjam.org (M2)

**Reference.** gpsjam.org publishes, per H3 res-4 hex (about 1,770 km²) and per day, counts of aircraft that reported good and bad navigation accuracy, from ADS-B Exchange receivers (https://gpsjam.org/faq/). It uses a different receiver network from adsb.lol and a different definition of "bad", so it is an independent check. Its file for the same day was downloaded from https://gpsjam.org/data/2026-12-15-h3_4.csv into `data/reference/` (not committed).

**Command.**
```
uv run python -m gnss_hunter.aggregate data/parquet/baltic/2026-12-15.parquet
uv run python scripts/compare_gpsjam.py data/parquet/baltic/2026-12-15.parquet data/reference/gpsjam-2026-12-15-h3_4.csv
uv run python scripts/profile_events.py data/events/baltic/2026-12-15.parquet
```

**Result.** 325 res-4 hexes inside the Baltic box where both sources saw at least 10 aircraft.

| Our "affected" definition | Pearson r | Spearman rho | Median share, ours / gpsjam | Hexes >10%: ours / gpsjam / both |
|---|---|---|---|---|
| Integrity collapse or MLAT dropout (the detector) | 0.753 | 0.673 | 0.278 / 0.028 | 252 / 59 / 59 |
| Integrity collapse only | 0.494 | 0.620 | 0.054 / 0.028 | 98 / 59 / 41 |

- **The hotspots match.** All 59 hexes gpsjam rates above 10% are also above 10% in our data. gpsjam's eight highest hexes are along the Kaliningrad–Lithuania–Poland border (53.6-55.3 N, 22.0-23.6 E), the sea west of Lithuania (55.8 N, 20.7 E), and Estonia near the Gulf of Riga (58.5 N, 25.4 E). This is the area that public reporting names as the Baltic's most persistent GNSS interference zone, centred on Kaliningrad (Spire, 2025: https://spire.com/blog/space-reconnaissance/gnss-interference-report-russia/; Defense News, 2025-07-02: https://www.defensenews.com/global/europe/2025/07/02/researchers-home-in-on-origins-of-russias-baltic-gps-jamming/).
- **MLAT dropout is needed with adsb.lol data.** In gpsjam's hottest hexes, few of our aircraft report low integrity (4-14%), but most lose their ADS-B position and are placed by MLAT instead. Dropping that sign lowers agreement (r 0.75 to 0.49).
- **Our shares are higher than gpsjam's, so the levels are not comparable.** Ours counts an aircraft as affected if any of its points in the hex are in an event, including dropout; gpsjam counts low reported accuracy and subtracts one bad aircraft per hex (per its FAQ). Ranking agreement is what this check supports; absolute percentages must not be compared with gpsjam's.

**Artifact filter.** Events need at least 2 other aircraft with events within 150 km and 15 min. It drops 43 of 897 events (4.8%): 17 of 259 dropout-only events (6.6%), 17 of 175 integrity-only (9.7%), 7 of 431 with both signs (1.6%), 2 of 3 jump-only. Kept: 854 events from 376 aircraft. Isolated events are rare on this day because jamming over the Baltic is widespread; the filter needs a quieter region to show its effect (open).

**Not shown.** That every event is jamming rather than a coverage gap (no ground truth for individual events); results for any other day or region; anything about spoofing (2 spoofing-labelled events, not checked).
