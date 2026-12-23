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

## 2026-12-16: Detector on synthetic jammers in real traffic (M3, phase 3a)

**Command.** `uv run python scripts/injection_eval.py data/parquet/baltic/2026-12-15.parquet 20 0`

**Setup.** The real 2026-12-15 Baltic traffic is cleaned (real interference removed, `gnss_hunter.inject.clean`), then one random jammer is planted per trial: position inside the box (1° lat / 2° lon margin), mast 5-30 m, power range 100-300 km, on for 2-6 h. Truth = aircraft with at least 2 jammed points; detected = aircraft with a kept (corroborated) event.

**Result.**
- No jammer: 0 aircraft flagged after cleaning.
- Pooled over 20 trials: recall 0.970, precision 0.981 (2,167 truth aircraft, 2,142 detected).
- The weakest trials had few affected aircraft: trial 9 detected 7 of 12, and trial 19 had 1 truth aircraft and detected none, since a lone victim cannot pass the corroboration filter.

**What this does not show.** The injected effects are the same signs the detector looks for (integrity collapse, MLAT dropout), so these numbers measure the detector's plumbing, event merging and corroboration filter on real traffic geometry and sampling, not whether real jamming looks like the model. The real-data check against gpsjam.org (above) covers that side.

## 2026-12-16: Jammer localization error and uncertainty calibration (M3, phase 3b)

**Command.** `uv run python scripts/localization_eval.py data/parquet/baltic/2026-12-15.parquet 40 0 30` (about 15 min on Townes's PC).

**Setup.** 40 random jammers planted in the cleaned real 2026-12-15 Baltic traffic, as in phase 3a, now with a random soft edge of 0-20 km. Each trial runs the detector and corroboration filter, takes the kept events' time span, and fits both localizers to which aircraft were and were not affected. The localizers assume a 10 m mast; the planted ones are 5-30 m. 30 aircraft-bootstrap refits per fit. Truth is used only for scoring.

**Result.**

| | Least squares (NLS) | Radio-horizon fit |
|---|---|---|
| Fits | 39 of 40 (1 trial had no kept events) | 38 of 40 (also 1 with too few crossings) |
| Position error, median / 90th percentile | 2.7 / 6.5 km | 12.4 / 77.1 km |
| Range error, median | 3.3 km | 13.9 km |
| 95% ellipse contains truth: Jacobian / bootstrap | 0.10 / 0.64 | 0.26 / 0.45 |
| Bootstrap scaled by a factor learned on odd trials, tested on even trials: 50% / 95% ellipse | x1.69: 0.65 / 0.90 (20 trials) | x1.96: 0.37 / 0.84 (19 trials) |

- **NLS is the primary localizer.** It uses every affected and unaffected aircraft, not only the few boundary crossings.
- **The horizon fit fails when the jammer's reach runs past the data.** Its worst trials (trial 14: 185 km, 17: 127 km, 3: 114 km) have long ranges near the box edge, so crossings sit on one side of the circle only. It underestimates range for the same reason.
- **Raw uncertainty is overconfident.** The Jacobian covariance treats thousands of points as independent; the 95% ellipse held the truth in only 10% of trials. Resampling whole aircraft is better (64%) but still too small, because part of the error is model mismatch (mast height, soft edge), not sampling noise.
- **A learned scale makes NLS ellipses roughly calibrated.** With the bootstrap ellipse enlarged 1.69x, the truth fell inside the 95% ellipse in 18 of 20 held-out trials, and inside the 50% ellipse in 13 of 20 (over-covers: errors are heavy-tailed, not Gaussian). 20 trials is a small sample; more trials and other days are needed before quoting a coverage number publicly.
- **One gross failure.** Trial 18 had only 3 kept events and gave a 110 km error with a small range. Fits from a handful of events should not be published; a minimum-event rule is needed before M5.

**Not shown.** Behaviour on real jammers (no ground truth); several simultaneous jammers; moving jammers; other days or regions.

## 2026-12-17: Spoofing detection (M4)

**Commands.**
```
uv run python -m gnss_hunter.ingest 2026-12-15 --region baltic --release mlatonly-0
uv run python scripts/spoofing_eval.py data/parquet/baltic/2026-12-15.parquet 10 0
```

**Independent position check.** adsb.lol publishes a daily `mlatonly` release: multilateration fixes computed from receiver timing, so they do not depend on the aircraft's GNSS. For 2026-12-15 it is 1.06 GB, and its Baltic box has 340,388 MLAT fixes for 846 aircraft. 202,811 fresh airborne ADS-B points (744 aircraft) have an MLAT fix of the same aircraft at most 10 s older. Their distance: median 0.58 km, 90th percentile 1.72 km, 99th percentile 2.73 km. The detector calls a point mismatched beyond 10 km when at least 3 of the 5 matched points around it are also beyond 10 km.

**Worked example 1: the two "spoofing" events from M2 were false first positions after jamming.** Both were single position jumps right after a jamming spell, while the aircraft was being placed by MLAT:
- BCS15N (440bcc) landing at Gdańsk: when ADS-B positions resumed, the first two put it at 53.43 N 16.42 E at 650 ft, about 150 km from its MLAT track. 15 s later it was correctly placed near Gdańsk airport.
- SAS1790 (4ca660): ADS-B resumed at 59.07 N 21.48 E, about 75 km from where the next good position put it.
- In both cases readsb flagged the first false position as stale but not the second, so skipping stale positions alone does not remove the jump. A third jump event (4caf16) started at a stale position and is gone.

Both remaining events have a single jump with no jump back and no MLAT confirmation, so they are now labelled unknown.

**Worked example 2: single-aircraft MLAT mismatches at good integrity were MLAT errors.** Five events had a sustained mismatch while the aircraft reported good integrity: FIN1172, BTI35G, BTI37D, KLM1307, SAS50B. All are single aircraft, 1-2 min long, and four are below 11,000 ft near an airport (Riga twice, Gdańsk, Stockholm), where fewer receivers see the aircraft and MLAT geometry is poor.
- In BTI37D's case the MLAT track starts nearly stationary (49 kt) and accelerates to 343 kt over 2 min while the ADS-B track is steady at 280-315 kt on 349°: the MLAT solution was converging, not the aircraft being spoofed.
- FIN1172's MLAT track (about 170 kt heading 345°, 115 km away) also disagrees with its steady ADS-B track (287 kt heading 49°). Which one is right cannot be settled from this data, so it stays unknown.

Because no second aircraft nearby had spoofing evidence, all five are now labelled unknown (rule below).

**Worked example 3: false positions at low integrity.** 21 events from 15 aircraft show sustained MLAT mismatches while integrity was low (nic 0). Seven of the 15 aircraft have Russian addresses; for example SDM6326 was up to 147 km from its MLAT track, and DLH895 up to 193 km. These broadcast positions are wrong, but with nic 0 the cause could be spoofing or inertial drift after GNSS loss, so they are labelled unknown, not spoofing. No public source has been checked for these flights, so no claim is made about them.

**Result on the real day.** With real MLAT: 863 jamming, 36 unknown, 0 spoofing events. Six events that mix jamming signs with low-integrity mismatches moved from jamming to unknown.

**Synthetic spoofers.** 10 trials in cleaned real traffic. Each shifts the positions of aircraft within 100-250 km of a random point by 20-150 km for 1-4 h, with integrity left good, and gives the detector synthetic MLAT at the true positions (0.6 km noise).
- Pooled: recall 0.972, precision 0.998 per aircraft (492 truth, 479 detected).
- Baseline with no spoofer: 0 aircraft labelled spoofing. Before the review fix, 2 were (SDM6662, SDM6329): cleaning resets their integrity to good but cannot fix their real false positions, which jump repeatedly. The jump rule now applies only where no MLAT fix covered the event, and here the synthetic MLAT (which copies the reported positions) agreed with them. So this baseline does not test those aircraft fairly.

**Not shown.** Spoofers that move positions slowly (drag-off) rather than in one step: the MLAT check would catch these, but the harness only injects fixed offsets. Many aircraft spoofed to one shared false location: not tested, and there was none on this day. Days or regions where MLAT coverage is thinner.

## 2026-12-18: Four regions, and an MLAT speed check (housekeeping)
Same day, 2026-12-15, now read for four regions in one pass (`ingest.REGIONS`). Counts are after the review fixes below.

| Region | Aircraft | Points | Events kept | Jamming | Unknown | Spoofing |
|---|---|---|---|---|---|---|
| Baltic | 956 | 553,729 | 855 | 825 | 30 | 0 |
| Black Sea | 1,639 | 545,117 | 1,129 | 1,088 | 41 | 0 |
| Eastern Mediterranean | 1,392 | 530,121 | 296 | 262 | 34 | 0 |
| Middle East | 1,878 | 1,039,590 | 984 | 940 | 44 | 0 |

MLAT-only positions in the box: Baltic 846 aircraft, Eastern Mediterranean 245, Middle East 51, Black Sea 6. So outside the Baltic the spoofing check rarely has MLAT to compare against, and most false positions there can only show up as jumps.

**Against gpsjam.org** (`scripts/compare_gpsjam.py`, res-4 hexes with at least 10 aircraft in both, all disruption):

| Region | Hexes | Pearson r | Spearman rho | Hexes over 10%: ours, gpsjam, both |
|---|---|---|---|---|
| Baltic | 325 | 0.753 | 0.673 | 252, 59, 59 |
| Black Sea | 129 | 0.665 | 0.659 | 81, 46, 41 |
| Eastern Mediterranean | 290 | 0.799 | 0.693 | 26, 22, 17 |
| Middle East | 234 | 0.834 | 0.639 | 11, 12, 7 |

The Baltic row is unchanged from M2. In the new regions, 65 of gpsjam's 80 hexes over 10% are also over 10% for us (Baltic: 59 of 59).

**Worked example: stuck MLAT near Tel Aviv.** The first Eastern Mediterranean run labelled 5 events spoofing, all on departures from Tel Aviv (BBG442, WMT5600, ELY325, ELY2367, ISR347), at good integrity, with the ADS-B position up to 121 km from MLAT. For BBG442 the ADS-B track is a steady westbound climb over the sea, from 32.05 N 34.54 E to 32.30 N 33.69 E. The MLAT track sits near 31.85 N 35.0 E, inland, and covers about 20 km in 6 minutes. For ELY325, MLAT stays at about 31.85-31.91 N 34.95-35.01 E while ADS-B moves 30 km west. An aircraft climbing at 20,000 ft does not hover, so the MLAT solution was wrong, not the GPS.
- Fix: an MLAT fix now counts only if the MLAT track's own speed, measured against its fix 30-120 s earlier, is within 50% of the reported ground speed (`MLAT_SPEED_TOL`, `MLAT_BASE_S` in `detect.py`). After the fix the 5 events are unknown or jamming, and no region has spoofing events on this day. Test: `test_stuck_mlat_does_not_make_a_spoof`.
- The test tracks used before claimed 450 kt but moved at 143 kt. They now move at 450 kt, so the speed check sees consistent data.

**Synthetic spoofers after the fix** (`scripts/spoofing_eval.py data/parquet/baltic/2026-12-15.parquet`, same 10 trials): recall 0.965, precision 0.990 (492 truth, 480 detected), down from 0.972 and 0.998. With no spoofer, 0 aircraft are labelled spoofing. On the real Baltic day the evaluation's event counts are 869 jamming and 29 unknown (before corroboration).

## 2026-12-18: Review fixes and a full re-run (phase 5b)
A fresh review of everything since M4 found that the MLAT speed check above was two-sided against the reported ground speed. A spoofer that holds the reported position still also reports a low speed, so the check threw away exactly the MLAT fixes that expose it. It is now one-sided: an MLAT fix is dropped only if its track is slower than half the reported speed (unknown speed keeps the fix). Test: `test_static_spoof_with_fake_low_speed_is_still_spoofing`.

That brought back two short Tel Aviv events (WMT5600, 5 s; BBG442, 7 s) where MLAT jumped around rather than stuck. MLAT-confirmed spoofing now also needs the false positions to span at least 60 s (`MIN_SPOOF_S`); both are unknown. Test: `test_brief_mlat_disagreement_is_not_spoofing`.

**Every number re-run** on 2026-12-18 with the commands above, after these fixes:

| Check | Before (where first recorded) | Now |
|---|---|---|
| gpsjam, Baltic, detector definition: r / rho / hexes over 10% | 0.753 / 0.673 / 252, 59, 59 | same |
| gpsjam, Baltic, integrity only: r | 0.494 | 0.495 |
| Artifact filter, Baltic | drops 43 of 897; keeps 854 from 376 aircraft | drops 43 of 898; keeps 855 from 377 aircraft (M4 de-duplication added an event) |
| Synthetic jammers (20 trials): recall / precision | 0.970 / 0.981 | 0.970 / 0.986 (2,167 truth, 2,131 detected) |
| Localization (40 trials), NLS: median / 90th pct error | 2.7 / 6.5 km | 2.7 / 6.6 km |
| Localization, NLS bootstrap x1.69 on held-out trials: 50% / 95% ellipse | 0.65 / 0.90 | 0.65 / 0.95 (20 trials) |
| Localization, horizon fit: median error; scaled ellipse 50% / 95% | 12.4 km; x1.96: 0.37 / 0.84 | 12.3 km; x2.04: 0.37 / 0.84 (19 trials) |
| Synthetic spoofers (10 trials): recall / precision | 0.972 / 0.998 (M4) | 0.949 / 0.994 (492 truth, 470 detected) |
| Synthetic spoofers, no spoofer | 0 labelled spoofing | 0 |
| Real Baltic events (before corroboration) | 863 jamming, 36 unknown (M4) | 866 jamming, 32 unknown |
| Real spoofing events, all four regions | 0 | 0 |

Spoofing recall fell because synthetic victims that cross the spoofer's reach for under 60 s are now unknown. That is the intended trade: on this day every short MLAT disagreement checked by hand was bad MLAT.

**Coverage limit found in the re-run.** In the Black Sea and Middle East the two gpsjam definitions give the same numbers, because adsb.lol has almost no MLAT there (6 and 51 aircraft). So jamming there is seen only through reported integrity, and spoofing only through jumps.

## 2026-12-18: Finding several jammers in one day (source-location layer)

**Commands.** (last arguments: trials, seed, region)
```
uv run python scripts/sources_eval.py 2026-12-15 40 1 baltic
uv run python scripts/sources_eval.py 2026-12-15 16 1 east_med      # also black_sea, middle_east
uv run python scripts/sources_eval.py 2026-12-10 40 2 baltic
uv run python -m gnss_hunter.sources data/parquet/baltic/2026-12-10.parquet
```

**Setup.** Each trial is one real day of cleaned traffic with 0-3 random jammers (on for 6-24 h, range 100-300 km, soft edge 10-40 km, some up to 1 degree outside the region). Injected dropouts are deleted where no MLAT was received that day, because there a jammed aircraft simply vanishes. Trials without a jammer get 5% of aircraft with faulty avionics instead. "Findable" = inside the region and on for two whole 6-hour windows with at least 20 aircraft in range. "False" = over 50 km from every jammer.

**Result.**

| Region, day | Trials | Findable jammers found | Sources reported | False | Median error | 90th pct | Jammer inside the radius |
|---|---|---|---|---|---|---|---|
| Baltic, 2026-12-15 | 40 | 0.94 of 17 | 30 | 0 | 4.5 km | 11.5 km | 1.00 |
| Baltic, 2026-12-10 | 40 | 0.89 of 28 | 37 | 0 | 3.6 km | 12.0 km | 1.00 |
| East Med, 2026-12-15 | 16 | 0.17 of 6 | 6 | 2 | 36.7 km | 42.3 km | 0.17 |
| Black Sea, 2026-12-15 | 16 | 0.00 of 4 | 1 | 1 | - | - | 0.00 |
| Middle East, 2026-12-15 | 16 | 0.33 of 3 | 1 | 0 | 24.8 km | 24.8 km | 0.00 |

- **The method works in the Baltic and fails elsewhere.** The reason is MLAT: on 2026-12-15 every 1-degree cell with traffic in the Baltic had some MLAT, against 4 of 70 in the Black Sea. Without it only the unaffected aircraft are seen near the jammer, which pushes the estimate away. So `export.SOURCE_REGIONS` allows the Baltic only.
- **The first test was wrong.** It let every jammed aircraft stay visible through MLAT, in every region, and reported 43 sources with none false. A fresh review caught it by deleting dropouts where MLAT does not exist.
- **The factor 1.5 on the radius** was learned in that first test (day 2026-12-15, seed 0, 18 sources). The table uses other seeds, so its last column is not the data the factor was fitted to.

**Real data.** 2026-12-10 gives one Baltic source and none in the other regions. It lies in or just off Kaliningrad, where a team from Gdynia Maritime University traced jamming and spoofing to two coastal sites with ground receivers (Defense News, 2025-07-02: https://www.defensenews.com/global/europe/2025/07/02/researchers-home-in-on-origins-of-russias-baltic-gps-jamming/). Its cell and radius are on the map; where 2026-12-15 points is left out here until its 7 days have passed. All four windows of 2026-12-10 also suggest a second source near or beyond the region's north-east corner. It is not reported, because it lies outside the region or its position is too uncertain.

**Not shown.** Agreement with a known transmitter position on the same day (none is public). Other reports disagree on whether the Kaliningrad interference comes from land or from ships (Spire argues for the sea: https://spire.com/blog/space-reconnaissance/gnss-interference-report-russia/), and this method cannot settle that: it assumes a fixed ground transmitter, and several close together come out as one point between them.

## 2026-12-18: Wider Baltic box and a source near its north-east corner

**Commands.**
```
uv run python scripts/sources_eval.py 2026-12-10 40 5 baltic                      # general
uv run python scripts/sources_eval.py 2026-12-10 40 4 baltic 59.3,61,28.5,32      # corner, used to learn the factor
uv run python scripts/sources_eval.py 2026-12-10 40 6 baltic 59.3,61,28.5,32      # corner, held out
```

**Why.** With the old box (52.5-60.0 N, 14.0-28.0 E) every window of 2026-12-10 suggested a second source outside the region. The box is now 52.5-63.0 N, 14.0-34.0 E. East of about 30 E there is no MLAT and little traffic, so a jammer there is seen from the west only. The corner test plants an all-day jammer in exactly that area, plus 0-2 random ones. Planted ranges now go up to 450 km (300 before), because some real fits reach 390-450 km. 450 km is also the fit's upper limit (about the radio horizon of a cruising airliner), and two real fits sit at it, so the true reach there is not resolved.

**Result.** Sources reported after two windows agree. "False" = over 50 km from every jammer.

| Test | Trials | Sources | False | Median error | 90th pct | Jammer inside the radius |
|---|---|---|---|---|---|---|
| General, seed 5 | 40 | 35 | 0 | 6.9 km | 21.7 km | 0.97 |
| Corner, seed 4 (sources in the corner) | 40 | 21 | 1 | 18.2 km | 36.7 km | 0.95 |
| Corner, seed 6 (sources in the corner) | 40 | 24 | 2 | 19.8 km | 29.5 km | 0.96 |

- **A source in the corner can be trusted roughly, not exactly.** Typical error is about 18 km, against about 7 km in the general test, and about 1 in 15 is false. Recall over all findable jammers drops to about 0.6 in the corner tests.
- **The old radius was too small.** With the factor 1.5, the jammer was inside the radius for 0.86 of sources in the general test, 0.67 and 0.33 in the corner tests. The factor is now 2.6 for every source: what the first corner test (seed 4) needs for 95%, rounded up. The other two rows use other jammers and did not set it, but all three use the same day's traffic (2026-12-10, also the day of the real result), and each row rests on 21-35 sources. Other days are untested at this factor.

**Real data.** 2026-12-10 now gives three sources: one near St Petersburg and two about 115 km apart (cell centres) in and around Kaliningrad. All four windows place a source in the St Petersburg area, but only two agree within 50 km; the other two lie roughly 50 and 100 km away from the published one, so the place is rough. This fits public reporting without confirming it: the Finnish Coast Guard said it believes Russia jams signals to protect its oil ports at the eastern end of the Gulf of Finland (Yle, 2024-10-31: https://yle.fi/a/74-20121555). The article does not name a transmitter site. The fit of the last 6-hour window needs both Kaliningrad sources at once, but their circles overlap, so they could also be one moving or badly resolved source.

**Entries above this one** used the old Baltic box and, for sources, the factor 1.5 and ranges up to 300 km. To re-create them, check out commit c605d04 and ingest the day again. Day files ingested before this change cover the old box only.

## 2026-12-19: One position per day (`sources.refine`)

**Commands.** (last arguments: trials, seed, region, corner)
```
uv run python scripts/sources_eval.py 2026-12-10 40 5 baltic                      # used for tuning
uv run python scripts/sources_eval.py 2026-12-10 40 4 baltic 59.3,61,28.5,32      # used for tuning
uv run python scripts/sources_eval.py 2026-12-10 40 11 baltic
uv run python scripts/sources_eval.py 2026-12-10 40 12 baltic 59.3,61,28.5,32
uv run python scripts/sources_eval.py 2026-12-10 40 22 baltic 59.3,61,28.5,32
uv run python scripts/sources_eval.py 2026-12-15 40 21 baltic                     # another day's traffic, old smaller box
```

**What changed.** One position is fitted to all windows of a source at once, and the model allows for jammed aircraft that vanish where there is no MLAT. The test is also stricter than before: in cells with MLAT only a random 30-100% of jammed aircraft stay visible, which the model does not know. So these rows are not comparable with the entries above; the "old" columns run the old method (mean of the windows, radius times 2.6) on the same trials.

| Test | Sources new / old | False new / old | Median error new / old | 90th pct new / old | Median radius new / old | Jammer inside new / old |
|---|---|---|---|---|---|---|
| General, seed 5 (tuning) | 32 / 33 | 0 / 1 | 6.1 / 9.1 km | 14.7 / 17.4 km | 27 / 32 km | 1.00 / 1.00 |
| Corner, seed 4 (tuning) | 19 / 19 | 0 / 1 | 9.3 / 14.1 km | 24.0 / 27.8 km | 40 / 54 km | 1.00 / 1.00 |
| General, seed 11 | 22 / 22 | 0 / 0 | 4.7 / 6.8 km | 10.0 / 17.9 km | 30 / 40 km | 0.95 / 0.95 |
| Corner, seed 12 | 17 / 17 | 1 / 0 | 9.1 / 12.9 km | 19.0 / 29.4 km | 37 / 50 km | 0.94 / 1.00 |
| Corner, seed 22 | 23 / 23 | 0 / 0 | 9.6 / 18.4 km | 18.5 / 23.5 km | 37 / 55 km | 1.00 / 1.00 |
| Other day, seed 21 | 22 / 22 | 0 / 0 | 6.2 / 7.4 km | 15.1 / 18.9 km | 29 / 35 km | 1.00 / 1.00 |

Corner rows count sources in the corner only. Errors are for sources within 50 km of a jammer. No jammer was reported twice in any test.

- **Recall did not change.** Findable jammers found, new / old, in table order: 0.85 / 0.85 of 26, 0.55 / 0.53 of 49, 0.86 / 0.86 of 14, 0.46 / 0.50 of 50, 0.63 / 0.61 of 49, 0.83 / 0.83 of 18. The new method places jammers better; it does not find more of them.
- **How independent the rows are.** The radius rule, 1.5 times the spread combined with a 20 km floor, was set on seeds 5 and 4 with a prototype. Seeds 11, 12 and 21 had been looked at by then; seed 22 had not. Each row rests on 17-32 sources.
- **When windows disagree, the small circle fails.** Before the last change, sources that another window placed 50-150 km away had the jammer inside the radius in 2 of 4 cases. The radius now reaches that other estimate. In the repeat it held 3 of the 4; the fourth was a false source. Four cases are too few to calibrate this. They came from seeds 4, 11 and 12, so the radius column of those rows is not held out for this rule.
- **Fixed after a second review, with no effect on any figure here.** Joining two groups could delete a correct source if one had started over 100 km off, and groups sharing a window were never joined. All six runs were repeated after the fix.
- **Still optimistic.** Planted jammers fit the model's shape (one fixed ground transmitter each). Moving or grouped transmitters are not tested.

**Real data.** 2026-12-10 gives the same three sources. The two around Kaliningrad now have published radii of 50 and 55 km (80 and 85 before). The one near St Petersburg is seen in two windows, and the other two windows point about 70 and 130 km away, so its radius grows from 75 to 135 km. 2026-12-11, estimated separately, also gives a source near Kaliningrad (40 km from one of the 2026-12-10 cells with the old method), and none near St Petersburg.

## 2026-12-20 · Extraction and interface checks

Run from the repo root with the existing local day and its MLAT counterpart. The first two scripts compared the new code with the code it replaced. Both were removed on December 22 with that old code; check out c898d87 to repeat them.

```sh
uv run python scripts/bench_pass.py data/parquet/baltic/2026-12-15.parquet
uv run python scripts/bench_grid.py data/parquet/baltic/2026-12-15.parquet
uv run pytest -q
node --test tests/coverage.test.mjs tests/site.test.mjs
node scripts/bench_coverage.mjs baltic 2026-12-17
```

- Three alternating paired runs compared sorted Arrow tables column by column, including healthy points. On this Windows PC the separate calls took a median 0.761 s and the combined call 0.399 s. All 898 events and 449,933 points matched. Both routes use the same thread and memory limits and earliest non-null callsign rule. This benchmark times event and point extraction only. It excludes downloading, H3 conversion, source fitting and publication.
- The wider grid benchmark reads that same local input, extracts points and events, applies corroboration and builds both grids in memory. Three paired runs compared all 17,373 daily rows and 96,531 hourly rows exactly. Grid time went from 0.457 to 0.306 seconds. The wider path including extraction went from 1.285 to 0.738 seconds. No download, disk output, fitting or export is included. The old path also runs under the worker and memory caps. These measurements overlap the extraction benchmark and cannot be added together.
- For 17,268 published cells the benchmark checked 882 queries against direct scans. It covers cutoffs 3 through 100, three event filters and three modes. On this run the scans took 16.04 ms per set and indexed counters took 0.0171 ms after a 1.27 ms build. Including that build gives about 12.4 times faster for the full set. These are timings for new counters on packed counts, excluding data transfer, geometry and rendering. They say nothing about total page speed.
- Small sample tests enumerate every pair of affected counts for 3 to 16 aircraft on each date and check possible single-aircraft relabelings. Check sensitivity is a deterministic stress test. The two dates can cover different fleets or routes and need not be consecutive. There is no causal attribution or calibration claim.
- A local Chrome test switched all 25 region-days through the December 18 public refresh without remote requests and exercised the 320, 390 and 1,280 pixel layouts. Separate checks rendered the online street layer, switched regions and verified the return to the atlas when tile access was blocked. Only policy-compliant public grid files were used for browser checks. The export gate, region restrictions and delays are unchanged.

## Atlas navigation · December 20

Serve `site/` over HTTP and run `node scripts/bench_pan.mjs BASE_URL TOOLKIT_DIRECTORY` with Chrome installed and playwright-core in that directory. Use the same script against fe0a078 and the revised site with the December 18 Baltic export. The script drives synthetic mouse and wheel events in headless Chrome, discards four warm-up frames and measures 60 animation-frame intervals per gesture. It also checks that dragging and zooming change the canvas and reset restores the original pixels.

| Viewport and pixel ratio | Median drag before / after (ms) | Median wheel before / after (ms) |
| --- | --- | --- |
| 1280 × 940 at 1 | 176 / 6.1 | 49 / 6.1 |
| 390 × 844 at 2 | 163.8 / 6.1 | 34.8 / 6.1 |

One run per layout on this PC. All four revised series had a 6.2 ms 95th percentile. The slower of the two revised nine-step zoom-outs after a pause peaked at 6.5 ms. The main gesture measurements exclude initial loading and the refinement after the gesture. They depend on display scheduling and do not measure physical touch latency, sustained travel beyond the padding, street tiles or speed on a phone.

## Long drags across cached borders · December 20

Run `node scripts/bench_travel.mjs BASE_URL TOOLKIT_DIRECTORY` against the served site with playwright-core and Chrome. At 1280 × 940 the script zooms five steps into the December 18 Baltic grid, captures a pointer and makes five 38-step movements with reversals. It alternates which path goes first over three pairs. Hiding OffscreenCanvas selects the synchronous fallback. The benchmark counts distinct predicted images drawn and checks sampled pixels against a redraw, reset, switching comparisons and jumping past the previous view after a date change.

In local headless Chrome the fallback exceeded the 60 Hz frame budget in 24 of 597 animation intervals. Prediction exceeded it in 3 of 574. Intervals over 25 ms went from 18 to zero. The worst intervals were 28.6 and 24.3 ms respectively. Each predictive run used nine prepared views. The 95th percentile stayed near 6.2 ms. The benefit was concentrated at the borders. Browser scheduling changes the number of animation intervals during identical pointer paths. This measures one computer and gesture pattern, excluding page load, physical input latency and the detailed street map.

## One page and shared code · December 22

- **Results unchanged by the Python cleanup.** Events, daily grids and hourly grids for all eight local region-days (four regions, December 10 and 15) were compared table by table before and after, as were the Baltic source fits for both days. No row, position or radius differed. Short runs of `injection_eval.py`, `spoofing_eval.py`, `localization_eval.py` and `sources_eval.py` with fixed seeds printed identical text.
- **Browser checks.** `scripts/check_site.mjs` loaded all 35 published region-days and compared each headline with the index. It also covers jammer selection, comparison, sensitivity, reset, keyboard day changes, fast day changes, pinch zoom, the redirect from the old street page and the offline fallback.
- **Panning.** `bench_pan.mjs` gave a 6.1 ms median interval for dragging and for wheel zoom at 1280 and 390 pixels, with none of the 240 measured intervals above 25 ms, in headless desktop Chrome. A physical phone has not been tested.

## Spoofing as a crowd on one spot · December 22

Commands: `uv run python scripts/shared_spots.py data/parquet/east_med/2026-12-15.parquet --near 31.7226,35.9932` (its times of day stay local, like the hourly grids), and the same script on the other local days.

How often airborne aircraft shared one cell of about 1 km within the same 10 seconds:

| Region | Day | 2 aircraft | 3 aircraft | 4 or more | Spoofing events | Aircraft |
| --- | --- | --- | --- | --- | --- | --- |
| Baltic | Dec 10 | 71 | 4 | 0 | 0 | 0 |
| Baltic | Dec 15 | 21 | 0 | 0 | 0 | 0 |
| Black Sea | Dec 10 | 359 | 2 | 0 | 0 | 0 |
| Black Sea | Dec 15 | 410 | 1 | 0 | 0 | 0 |
| Eastern Mediterranean | Dec 10 | 226 | 20 | 0 | 0 | 0 |
| Eastern Mediterranean | Dec 15 | 267 | 3 | 129 | 45 | 45 |
| Middle East | Dec 10 | 1,266 | 210 | 862 | 239 | 208 |
| Middle East | Dec 15 | 1,377 | 35 | 94 | 71 | 69 |

- **Eastern Mediterranean, December 15.** The crowds sit beside Queen Alia airport, Amman. They reach 16 aircraft at once, at 450 to 41,000 ft, with a median reported ground speed of 1 kt. OPSGROUP's 2024 working group report, built on pilot reports, says the usual false position in this area moved from Beirut to this airport in August 2024 (https://ops.group/dashboard/wp-content/uploads/2024/09/GPS-Spoofing-Technical-Guide-WG2024-OG2.pdf). That is independent support for the place, not for this day.
- **Middle East.** Several false spots around the Gulf, up to 22 aircraft at once. No public report for these two days was found.
- **Results that changed.** Aircraft counts per cell are identical to the published files for the seven days exported again. Affected, jamming or spoofing counts changed in 131, 247 and 36 cells on the three days with crowds and in none on the other four. Baltic December 15 was not exported again, because the local copy uses the older, smaller box.
- **Synthetic spoofers.** `uv run python scripts/spoofing_eval.py data/parquet/baltic/2026-12-15.parquet 10 0`, 10 random spoofers of each kind in cleaned Baltic traffic, scored per aircraft:

| Kind | With MLAT: recall / precision | Without MLAT: recall / precision | Spoofed aircraft |
| --- | --- | --- | --- |
| Sudden offset of 20-150 km | 0.917 / 0.997 | 0.095 / 0.600 | 315 |
| The same offset reached over 10-60 minutes | 0.698 / 0.996 | 0.045 / 0.548 | 374 |
| Every aircraft sent to one spot | 0.944 / 1.000 | 0.838 / 0.893 | 179 |

  - Of the 113 aircraft missed under slow drift (the script prints this), 80 never got 10 km from their true position, the distance the detector needs, and 19 were beyond it for less than the 60 seconds it needs.
  - Without MLAT, two aircraft are labelled spoofing even with no spoofer. They are most of the false labels in that column.
  - The first row replaces the earlier 0.949 / 0.994. The spoofer positions are drawn from the region box, which was widened on December 18, so the same seed now places them elsewhere. The Baltic day itself still uses the smaller box.
- **Days the rule was not tuned on.** The daily job ran again for December 11 to 20, so all 44 published region-days (four regions, 11 days) carry the check. The list is `spots` in `site/data/<region>/<day>.json`.
  - Eastern Mediterranean: the same resolution 6 cell beside Queen Alia airport on 5 of 11 days, claimed by 11 to 125 aircraft. No other cell in the region.
  - Middle East: 10 of 11 days, at changing places around the Gulf.
  - Black Sea: none on 11 days.
  - Baltic: one cell in the east of the St Petersburg area on 3 of 11 days, claimed by only 4 or 5 aircraft. The repetition suggests a real cause, but this is close to the threshold and has not been examined point by point.
- **Not shown.** Precision against a ground truth on real days, which does not exist here. The thresholds were chosen on these same eight region-days. See the next section for days they were not chosen on. The rule says nothing about where the spoofer is.

## Combining days, and jammers beyond the Baltic · December 22

Neither is on the map. The code is commit b1f7475. Check it out and run `uv run python scripts/days_eval.py TRIALS SEED REGION` with the local December 10 and 15 files. Each trial plants 0 to 3 jammers in both days. Half stay put, a quarter move 15 to 150 km between the days and a quarter are on for one day only. Hours, range and edge differ between days. "Combined" links the six-hour windows of both days, requires a source on both, and fits one position to all of them.

| Region (trials, seed) | Planted jammers that stayed put: found on an average single day / combined | Single-day sources: reported, false | Combined sources: reported, false |
| --- | --- | --- | --- |
| Baltic (60, 5) | 0.61 / 0.73 of 44 | 105, 2 | 40, 1 |
| Baltic (60, 6) | 0.54 / 0.68 of 47 | 95, 0 | 38, 0 |
| Eastern Mediterranean (24, 7) | 0.12 / 0.14 of 21 | 9, 2 | 3, 0 |
| Middle East (24, 7) | 0.05 / 0.05 of 21 | 7, 3 | 3, 2 |
| Black Sea (24, 7) | 0.02 / 0.00 of 21 | 2, 0 | 0 |

- **Combining finds more, but is no closer.** For the 18 Baltic jammers found both ways (seed 6), the median error was 5.2 km from the second day alone and 4.7 km combined. Combining was better in 9 of 18. The median 95% radius grew from 28.8 to 35.5 km.
- **A moved jammer can be merged.** Over both Baltic runs, 13 that moved were reported as one source, and 11 of those radii held both positions.
- **Storage** is not the obstacle. The thinned evidence of a Baltic day took 1.5 MB, against 3.4 GB for that day's raw release.
- **Outside the Baltic** few jammers are found, and 5 of the 18 single-day sources were false. Jammed aircraft disappear there, because almost nothing tracks them without GPS. Two days have the same gap. The region allowlist stays Baltic only.
- **Not shown.** Three or more days, days next to each other, or real transmitters. Only two days of traffic were available locally.

## Aircraft that vanish as evidence of jamming · December 23

Not on the map. Outside the Baltic a jammed aircraft usually disappears, so the published fit misses it. This trial fills each gap of up to 30 minutes in a track with a straight line and counts it as jammed. Receivers also lose aircraft, so a gap counts only where aircraft were followed reliably on another day (at most 10% of minutes missing, counting gaps of up to two hours). `uv run python scripts/vanish_eval.py TRIALS SEED ARMS REGIONS` plants 0 to 2 jammers per day, each with enough traffic in reach to be found. The two local days serve as each other's baseline.

**Tuning (`16 202 naive,new black_sea east_med middle_east`).** Counting every gap reported 59 sources and 47 were false. With the baseline, 12 were reported and 1 was false. An earlier version of the baseline ignored gaps over 30 minutes and had 3 false of 16, all seen in only two of the day's four windows. That suggested a stricter rule of three windows, fixed before the other seeds were run. A review then found the flaw in the baseline, and every run below was repeated with it corrected. The conclusions did not change.

**Other seeds (`24 203 now,new,daily` and `64 204 now,new,daily`).** Each cell gives jammers found, then sources reported / false. The published method needs two windows.

| Region (days, seed) | Planted | Published method | Vanished aircraft, two windows | Vanished aircraft, three windows | Three windows, jammer also on during the baseline day |
| --- | --- | --- | --- | --- | --- |
| Baltic (24, 203) | 24 | 20, 20 / 0 | 20, 20 / 0 | 13, 13 / 0 | 12, 12 / 0 |
| Black Sea (24, 203) | 24 | 3, 3 / 0 | 4, 6 / 2 | 2, 4 / 2 | 2, 3 / 1 |
| Middle East (24, 203) | 24 | 4, 4 / 0 | 4, 5 / 1 | 2, 3 / 1 | 2, 2 / 0 |
| Eastern Mediterranean (24, 203) | 24 | 7, 8 / 1 | 12, 12 / 0 | 9, 9 / 0 | 2, 2 / 0 |
| Eastern Mediterranean (64, 204) | 64 | 14, 17 / 3 | 28, 30 / 2 | 19, 19 / 0 | 8, 8 / 0 |

- **No use in the Baltic, Black Sea and Middle East.** It finds no more there, or one more at the price of two false sources.
- **A real gain in the Eastern Mediterranean, but it narrowly missed its pass mark.** The mark for seed 204, set before that run, was at most one false source and at least 90% of jammers inside the 95% radius, with three windows. None was false, but 17 of 19 (89.5%) were inside. The first version had 16 of 18.
- **The gain is for jammers that are new.** One that also runs on the baseline day makes its own area look like poor coverage. With three windows, the Eastern Mediterranean then drops from 19 found to 8.
- **Real days.** `uv run python scripts/vanish_eval.py real` on the eight local region-days, with two windows, finds the same four Baltic sources as the published method (each within 50 km) and none elsewhere. In the Eastern Mediterranean only 8% of the missing minutes fall in reliable cells. In the rest, constant jamming and poor coverage cannot be told apart.
- **Not shown.** Baselines from several days, or from a day known to be free of jamming. Real transmitters. The traffic comes from the same two days throughout, so new seeds are new jammers, not new traffic. Days with two jammers always use the 10-minute dropouts, so the effect of the dropout pattern was not separated from the number of jammers.

## Where spoofed aircraft really were · December 23

Not on the map. `uv run python scripts/unmask_eval.py 2026-12-15 60 1 east_med middle_east`, on day files that have the airspeed and heading columns. For each real spoofed stretch, up to 60 healthy flights of the same day and a similar height profile have their GPS hidden for as long, and their airspeed and heading silenced where the real flight was not heard. Seed 2 gave the same picture (typical point 1.4 km, 90th percentile 8.1).

| Rebuilt from | Typical point, median (90th percentile) | Worst point, median (90th percentile) |
| --- | --- | --- |
| Airspeed and heading | 1.4 km (7.8) | 3.3 km (16.1) |
| Smooth curve through both ends | 2.2 km (9.2) | 6.0 km (20.2) |
| Straight line between both ends | 6.2 km (20.0) | 11.2 km (34.2) |

- **Against the smooth curve the gain is real but modest.** It wins 63% of 3,848 trials, 70% in the Eastern Mediterranean and 60% in the Middle East.
- **Coverage.** 65 of 116 spoofed stretches. The rest mostly have no genuine position within 90 minutes, or none on one side.
- **On the real flights.** Before the return point is used, the path is a median 9.6 km off when GPS comes back, against 11.3 km for the look-alikes and 30.4 km for constant velocity. 5% of real flights do worse than 90% of their look-alikes, where 10% is expected. Eight are over 30 km off, the worst 123 km.
- **Against MLAT.** Only three real stretches have three or more MLAT fixes inside. Median distance for path, curve and line: 1.3, 1.6 and 3.2 km; 9.8, 18.0 and 19.6 km; 2.4, 1.2 and 6.9 km. Too few to conclude from.
- **Bounding the spoofer.** For the largest burst, 22 aircraft on one spot, one antenna up to 30 m above sea level fits in about 7,700 km2 of the region's 3.8 million (5,200 with seed 2), and one up to 1,000 m in about 100,000 km2. The other bursts give 27,000 km2 or more. This assumes one fixed antenna per false spot and no terrain. It has not been tested on planted spoofers.
- **Reviewed.** A separate review overwrote position, ground speed and track inside every hidden stretch and got identical paths, so nothing leaks from GPS. It also found that the first bound mixed two false spots and used error radii that were too small. Both are fixed.
- **Not shown.** The local December 15 files came from a trial version of ingest that kept a few more columns than the final one.

### A second day, December 10

Same command and settings, with nothing retuned. December 10 was read with the final ingest. It has no spoofed stretch in the Eastern Mediterranean and 221 in the Middle East.

| Rebuilt from | Typical point, median (90th percentile) | Worst point, median (90th percentile) |
| --- | --- | --- |
| Airspeed and heading | 2.8 km (11.1) | 6.5 km (25.2) |
| Smooth curve through both ends | 4.5 km (19.4) | 12.1 km (37.9) |
| Straight line between both ends | 12.2 km (32.3) | 21.9 km (51.0) |

- **The gain holds.** Airspeed and heading beat the smooth curve in 70% of 2,178 trials (72% with seed 2), against 63% on December 15.
- **Errors are twice as large mainly because GPS was hidden for longer**, a median 24 minutes against 15. In the Middle East, 10 to 20 minutes gives 1.2 km on both days. For 20 to 40 minutes the days differ: 3.5 km here (24 stretches) against 7.7 km on December 15 (6 stretches), where the method hardly beat the smooth curve (7.9 km).
- **Coverage is much worse.** 39 of 221 stretches are scored. 48 can be rebuilt. Of the rest, 113 have no genuine position on one or both sides, 58 have more than 90 minutes between them and 2 lack air data.
- **Real flights do worse than their look-alikes.** When GPS returns they are a median 28.2 km off, against 23.5 km. 15% are worse than 90% of their look-alikes, where 10% is expected. 19 of 39 are over 30 km off, the worst 130 km. The nine rebuilt stretches without enough look-alikes are not in these figures and include misses of over 200 km, so a path without look-alikes should not be shown.
- **A wider region helps a little.** With the box extended south to 12° N, 61 of 230 stretches are rebuilt and 55 scored, with the same typical error (2.8 km, 90th percentile 12.0). adsb.lol has almost no reception below 22° N, so most of the missing positions do not exist (`docs/design-log.md`).
- **No MLAT check.** No real stretch has three MLAT fixes inside.
- **Bounding the spoofer.** The best burst, 12 aircraft, leaves about 32,000 km2 for an antenna up to 30 m. Worse than December 15, and no use for locating anything.
