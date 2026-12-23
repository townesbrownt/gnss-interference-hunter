# Design log

One entry per decision: date, decision, why, alternatives rejected.

## 2026-12-16: Repository root is the `gnss-interference-hunter` folder
- Decision: the git repo is the inner `gnss-interference-hunter` folder on B:, so the brief, working rules and code version together.
- Why: the working rules are written for the repo itself; the outer starter folder holds nothing else.
- Rejected: repo at the outer folder (would add a needless nesting level to every path).

## 2026-12-16: Python tooling is uv with a `pyproject.toml` (proposed, applied in phase 1a)
- Decision: manage the environment and dependencies with uv (already installed, 0.10.8); core libraries duckdb, pyarrow, h3, numpy/scipy, pytest.
- Why: uv gives a locked, reproducible environment from one command, which the reproducibility claim depends on, and it installs into a project `.venv` instead of system Python.
- Rejected: plain pip + requirements.txt (no lock file, easy drift); conda (heavy, slower in CI).

## 2026-12-16: Raw data stays on B: inside the repo's `data/` folder
- Decision: raw downloads and Parquet outputs go in `data/` in the repo (on B:), which `.gitignore` already excludes. Raw day files are deleted once their Parquet is built, except for days under active work.
- Why: Townes wants everything contained in one project folder on B:, which has 187 GB free; the estimate is about 15 GB with raw deleted after conversion, up to about 100 GB if 30 raw days are kept.
- Rejected: D: (more space, but outside that folder); a configurable data path (not needed while there is one location).

## 2026-12-16: Responsible-publishing policy
- Decision (Townes, 2026-12-16):
  - Affected-area maps (fraction of aircraft affected): H3 resolution 6 (about 36 km² per cell), published 1 day late.
  - Jammer and spoofer source location estimates: snapped to H3 resolution 5 (about 250 km² per cell), published 7 days late.
  - State this policy in the README and on the map.
- Why: gpsjam.org and Flightradar24 already publish daily affected-area maps at about 250 km² or coarser, about 1 day late, so res 6 at 1 day adds detail without exposing anything a precise source estimate would. Pinpointing transmitters is the sensitive part, so source estimates get the coarser cell and the longer delay.
- Rejected: publishing raw NLS source estimates with their full precision (could help target emitters); a 7-day delay on affected-area maps too (more cautious than what is already public, and it would make the map stale).

## 2026-12-16: Jamming vs spoofing classification is a priority
- Decision: the detector labels every event as jamming, spoofing, or unknown from M2 on, instead of waiting for M4. M4 then makes the spoofing tests rigorous (worked examples, MLAT checks).
- Why: Townes ranks this as a key differentiator; most public maps lump the two together.
- Rejected: one generic "interference" event type until M4 (would need rework of every M2/M3 output).
## 2026-12-16: No OpenSky; adsb.lol primary, ADS-B Exchange samples as second source
- Decision: drop OpenSky Trino from the plan. Use adsb.lol daily dumps as the main source and the free ADS-B Exchange readsb-hist samples (first day of each month) as the independent second source for cross-checks.
- Why: Townes prefers to avoid the OpenSky account and access application. adsb.lol alone carries the integrity fields the method needs (`nic`, `rc`, `nac_p`, `sil`), so no milestone depends on OpenSky.
- Cost: no long-term second archive, so "multiple data sources" is limited to adsb.lol plus monthly ADS-B Exchange samples; cross-source checks only on the first day of each month. MLAT comparison for spoofing (M4) uses adsb.lol's own MLAT-flagged positions.
- Rejected: OpenSky Trino (account and approval needed).

## 2026-12-16: Ingest streams the split tar and keeps only one region box
- Decision: read the `.tar.aa`/`.tar.ab` parts as one stream (`ChainedReader` + `tarfile` stream mode), parse each gzip trace in memory, keep points inside a lat/lon box, write one zstd Parquet file per region-day.
- Why: avoids writing the 3.4 GB joined tar and the extracted tree to disk (peak extra disk is just the download); the region box is the brief's "one region and time window at a time". Measured: 240 s for one day, 12.2 MB output for the Baltic.
- Rejected: `cat | tar -xf` then convert (doubles disk use, leaves ~64k small files); DuckDB reading the JSON directly (traces are gzip files inside a tar, which DuckDB cannot read in one pass); a polygon instead of a box (not needed until a region needs an odd shape).

## 2026-12-16: Baltic region box is lat 52.5-60.0, lon 14.0-28.0
- Why: covers Kaliningrad, the Gulf of Finland and the Baltic states, where jamming is heavily reported, with margin so affected aircraft are seen on approach and after.
- Rejected: a tight box around Kaliningrad only (would miss the edge of the affected area that the localization needs).

## 2026-12-16: Integrity fields stored raw at ingest, no carry-forward
- Decision: `nic`, `rc`, `nac_p` etc. are null on points where readsb attached no aircraft object (75% of points), and stay null in Parquet.
- Why: carry-forward hides the time a value changed, which the detector needs; doing it in the detector keeps ingest a faithful copy of the source.
- Rejected: forward-fill at ingest.

## 2026-12-16: Use the plain `prod-0` release and verify downloaded sizes
- Decision: the downloader takes all assets of `vYYYY.MM.DD-planes-readsb-prod-0` from the GitHub API and fails if a file size differs from the API's.
- Rejected for now: automatic fallback to `staging-0` when prod is short (adsb.lol's advice); add it when a short day is hit.

## 2026-12-16: Event detector: three per-point signs, merged into labelled events (phase 2a)
- Decision: in DuckDB SQL (`gnss_hunter.detect`), flag each airborne point as `degraded` (last nic <= 4 or nac_p <= 4, carried forward up to 120 s), `dropout` (an ADS-B aircraft placed by MLAT), or `jump` (consecutive ADS-B positions within 120 s more than 5 km apart, implying a speed above 2 x ground speed + 200 kt). Flagged points less than 300 s apart form one event; events of fewer than 2 points are dropped.
- Labels: `spoofing` when an event has only jumps and nic stayed >= 7 during them (the aircraft trusted a false position); `jamming` when it has only degraded/dropout points; `unknown` otherwise. Labelling from the start was Townes's priority (2026-12-16 entry).
- Eligibility: only aircraft reporting nic >= 7 at some point that day (837 of 956 on 2026-12-15). Avionics that never claim good integrity would otherwise look jammed all day.
- Why these numbers: on 2026-12-15 nic arrives every 27 s (median), 79 s (90th percentile), so a 120 s carry-forward covers normal gaps without bridging long silences. nic <= 4 means containment of 1 NM or worse; almost all low points are nic 0 with rc 0 (unknown containment), the typical jammed state. 2 x gs + 200 kt with a 5 km floor ignores position noise and normal turns.
- Why `dropout` counts: when GNSS is lost the transponder stops sending position but is still heard, so readsb falls back to MLAT. This is the brief's "loss of position while the transponder is still heard".
- Known weakness: `dropout` also fires at receiver-coverage edges, and 259 of 894 events are dropout-only. Phase 2b measures and filters this.
- Mixed jump + degraded events are `unknown`, not `spoofing`, because a spoofer usually jams first; M4 adds tests that can separate them.
- Rejected: Python loops per aircraft (slower, more code than window functions); one combined anomaly score (hides which sign fired, which the labels need); labelling any jump as spoofing (receivers' bad decodes also jump).

## 2026-12-16: Coverage-artifact filter by corroboration (phase 2b)
- Decision: keep an event only if at least 2 other aircraft have an event that overlaps it in time (with 15 min slack) and has an endpoint within 150 km of one of its endpoints.
- Why: a jammer affects every aircraft within radio range, so real interference shows up across several aircraft at once; a coverage gap or avionics glitch usually hits one. The Stanford team found most ADS-B data losses are not interference (brief), so isolated events are the suspects.
- Measured on 2026-12-15: drops 43 of 897 events (`docs/validation.md`).
- Limits: matches on endpoints only, so a long event can be corroborated by an aircraft elsewhere on its path; in a quiet region a single real victim would be dropped. Rejected: a per-receiver coverage model (needs receiver positions adsb.lol does not publish); a fixed list of known coverage holes (not reproducible).

## 2026-12-16: H3 res-6 grid counts distinct aircraft per cell per day and per hour
- Decision: per cell and period, `n_aircraft` = distinct eligible airborne aircraft seen, `n_affected` = those with a point in a kept event in that cell. Written to `data/grid/<region>/<day>-{daily,hourly}-res6.parquet`.
- Why: matches the publishing policy (res 6) and gpsjam's per-aircraft counting, so shares are robust to how often each aircraft reports. Counts are stored, not shares, so later steps can set minimum-sample rules.
- Rejected: per-point shares (biased toward aircraft that report more often or loiter).

## 2026-12-16: Validate against gpsjam.org's same-day file
- Decision: compare per-hex shares on gpsjam's res-4 grid with Pearson and Spearman correlation and hotspot overlap (`scripts/compare_gpsjam.py`), with and without the MLAT dropout sign.
- Why: independent receivers and definition, same day, public; this is the closest thing to ground truth for "known interference area".
- Finding: rankings agree (r 0.75), levels do not, so we never quote our share next to gpsjam's as if comparable.

## 2026-12-16: Fixes from the M2 review
- Jump events are exempt from the 2-point minimum. Only the jump-out and jump-back points get the `jump` flag, so a spoof longer than 5 min, or one that never jumps back, made single-point events that were dropped. The detector could not label spoofing at all. Flagging the whole displaced stretch is left to M4.
- `(icao, ts)` pairs repeat in 2% of rows with differing fields; the detector now keeps one row per pair (lowest source, lat, lon), so joins on `(icao, ts)` no longer multiply points.

## 2026-12-16: Synthetic-jammer harness: clean real traffic, then inject (phase 3a)
- Decision: `gnss_hunter.inject` first makes every eligible aircraft healthy (MLAT points back to ADS-B, sampled nic/rc/nac_p set to 8/186/9), then applies jammers. Points in reach are jammed: 90% lose their ADS-B position (become MLAT, integrity null), the rest keep position with nic/rc/nac_p 0. Only already-sampled integrity values are changed, so the ~27 s reporting cadence stays real.
- Reach model: jammed if ground distance < min(radio horizon, power range). Horizon uses the 4/3-earth formula 4.12 x (sqrt(h_jammer) + sqrt(h_aircraft)) km. Optional logistic soft edge and on/off times.
- Why: positions, timing, traffic density and sampling stay real, which is what the localization error depends on, while the truth is known exactly. Cleaning first stops the heavy real Baltic jamming from mixing with the synthetic truth, so no extra download is needed. 90% dropout comes from the real kept events on 2026-12-15 (89.8% of affected points were MLAT dropouts).
- Rejected: a quiet region without real jamming (extra download, and still not guaranteed clean); simulated flight tracks (geometry would not be real); free-space link budgets with J/S thresholds (adds unknown receiver parameters; a power range stands in for them and is what localization can estimate).
- Known limit: the detector is scored on the same signs the model injects, so detector numbers from this harness are an upper bound (`docs/validation.md`). The harness is mainly for M3 localization, where the truth position is what matters.

## 2026-12-16: Two localizers, NLS primary (phase 3b)
- Model: a ground jammer with an assumed 10 m mast affects an aircraft at altitude h within ground distance R(h) = min(radio horizon, Rp), Rp the unknown power range.
- NLS (`fit_nls`): least squares of each thinned point's affected 0/1 against a logistic of (R(h) - d) / s; unknowns x, y, log Rp, log s, with s >= 2 km.
- Horizon (`fit_horizon`): robust (soft-L1) circle fit of boundary crossings to R(h); unknowns x, y, log Rp. Crossings near the cluster's start or end (15 min) are dropped, since there the jammer switched on or off rather than the aircraft leaving its reach; consecutive points must be at most 180 s apart.
- Why both: the brief asks for both (Stanford NLS, "Jammer on the Horizon"). Measured, NLS is about 5x more accurate (`docs/validation.md`), so it is primary and the horizon fit is a cross-check.
- Why fix the mast at 10 m: mast height and power range trade off and cannot both be resolved from aircraft at cruise; a fixed mast keeps the fit identifiable. The eval plants 5-30 m masts so the mismatch is counted in the error.
- Points thinned to one per aircraft per 60 s, sorted first so the choice is deterministic.
- Rejected: fitting mast height (unidentifiable); centroid of affected aircraft (biased toward busy airways); maximum-likelihood with per-aircraft random effects (more complex; the bootstrap covers the correlation).

## 2026-12-16: Uncertainty from an aircraft bootstrap, scaled by a factor learned on injected jammers
- Decision: report the bootstrap covariance (30 refits on aircraft resampled with replacement; each copy is treated as a separate aircraft) multiplied by a scale learned on injected trials, tested on held-out trials. Currently 1.69 for NLS (from 19 trials).
- Why: the Jacobian covariance assumes independent points and covered the truth in 10% of trials at 95%; points of one aircraft are correlated, so the aircraft is the resampling unit. The bootstrap still misses model-mismatch error, so a scale learned against known truth is needed. That is the brief's "ellipses checked against injected synthetic jammers".
- Rejected: Jacobian covariance (overconfident); a fixed km error floor (heteroscedastic errors made it 0 on a small sample).
- Open: re-learn the scale on more trials and days before M5, and add a minimum-event rule after a 3-event fit failed by 110 km.

## 2026-12-16: Fixes from the M3 review
- Bootstrap copies of one aircraft shared an id, so the horizon fit saw their crossings once. Copies now get their own ids.
- NLS let the edge width s go to 0 on sharp boundaries, collapsing residuals and the covariance to near zero. s is now >= 2 km.
- The covariance used `inv`, which failed (NaN) when every reach was horizon-limited and Rp had no effect; it uses `pinv`, whose x, y block is still right.
- The robust horizon fit mixed loss-weighted Jacobians with raw residuals; sigma² now comes from the robust cost.
- Crossings could pair points hours apart; consecutive points must be at most 180 s apart.

## 2026-12-17: MLAT-only positions as the independent spoofing check (M4)
- Decision: download adsb.lol's `mlatonly` release for the day (`ingest --release mlatonly-0`, 1.06 GB, under the 5 GB ask limit) and compare every fresh airborne ADS-B position with the latest MLAT fix of the same aircraft (as-of join, at most 10 s old). A point is mismatched beyond 10 km when at least 3 of the 5 matched points around it are too.
- Why: MLAT comes from receiver timing, not the aircraft's GNSS, so it is the one public signal that can say the broadcast position is false while the aircraft still trusts it. ADS-B and MLAT agree to 0.58 km (median), 2.73 km (99th percentile) on 2026-12-15, so 10 km is far outside normal disagreement. Requiring 3 of 5 drops lone MLAT outliers.
- Rejected: position-vs-velocity consistency alone (a spoofer can send a self-consistent track); jumps alone (miss one-way and slow spoofing; also fired on stale positions).

## 2026-12-17: Stricter spoofing label
- Skip readsb stale positions (`flags & 1`) when looking for jumps: each false jump on 2026-12-15 started at one. readsb did not flag every false position, so the single-jump rule below is what keeps them from being labelled spoofing.
- `spoofing` needs a sustained MLAT mismatch at good integrity (nic >= 7), or, when no flagged point has an MLAT fix, a jump out and back (2+ jumps) at good integrity with nothing else firing. `jamming` needs no jumps and no mismatches. A single unconfirmed jump, or a mismatch at low integrity, is `unknown`. Why: low-integrity mismatches can be inertial drift after GNSS loss; single jumps are often decoding or stale-position errors.
- After corroboration, a `spoofing` label stands only if at least one other aircraft within 150 km and 15 min also has a spoofing event; otherwise it becomes `unknown`. Why: spoofers, like jammers, cover an area; all five single-aircraft MLAT mismatches on 2026-12-15 looked like MLAT errors near airports (`docs/validation.md`). Cost: a spoofer that only one aircraft flies through is missed.
- Rejected: labelling every sustained mismatch as spoofing (gave 26 "spoofing" events on 2026-12-15, mostly MLAT errors or low-integrity drift).

## 2026-12-17: Synthetic spoofer harness
- `inject.spoof()` shifts ADS-B positions of aircraft within a spoofer's reach (reach model shared with jammers) by a fixed offset and bearing, keeps integrity, and returns synthetic MLAT at the true positions (every 3rd fresh point, 1 s earlier, 0.6 km noise).
- Why: tests the full spoofing path, MLAT match, 3-of-5 rule, labels and neighbour rule, with known truth on real traffic geometry.
- Limit: fixed-offset spoofing only; cleaning cannot remove real false positions already in the data (2 baseline false labels).

## 2026-12-17: Public map: static page, counts only, hexagons drawn in the browser (phase 5a)
- Decision: `site/index.html` is one static page using MapLibre GL and h3-js from a CDN, with an OpenFreeMap basemap (no API key). `gnss_hunter.export` writes per day only `{h3 cell: [aircraft, affected]}` (about 320 KB for the Baltic on 2026-12-15) plus an index of days.
- Policy in code: `export` refuses any day newer than today minus 1 day and any cell not at resolution 6; cells with fewer than 3 aircraft are left out. The daily workflow processes the day before yesterday. Source-location estimates are not on the map yet; the earliest day they could be published for is 7 days after its data.
- Why: no server to run, free on GitHub Pages, and counts instead of polygons keep the daily commit small (about 120 MB per year of history at this size). The page states the method, the policy and the gpsjam caveat, and credits adsb.lol (ODbL) and OpenStreetMap.
- Daily refresh: one GitHub Actions workflow (`site.yml`) downloads the day (about 4.5 GB, under the runner's disk), runs ingest, aggregate and export, commits `site/data` as github-actions[bot], then deploys Pages in the same run (pushes made with the workflow token do not trigger other workflows).
- Rejected: storing GeoJSON (10x larger); a tile server or database (cost, upkeep); deck.gl (heavier than needed for one layer).

## 2026-12-17: Faster ingest (housekeeping before 5b)
- Measured the CI run first: of 6.5 min, parsing JSON took 5.2 min (82%), downloading about 1.1 min, detection and export 2 s. Only 956 of 64,426 trace files touch the Baltic box, so nearly all parsing was wasted.
- Options compared on a 1.9 GB sample (7,383 traces, old code 33 s): a faster JSON library (orjson, new dependency, about 3x on the 82% only); a regex on every `,lat,lon,` pair (5.4 s, kept 776 traces); the same regex anchored on point starts `[t,lat,lon,` (1.8 s, kept 185, all 129 real hits); then a process pool. Picked the anchored regex plus the pool: no new dependency, and the full day's output matches the old Parquet row for row (one row differs, an unknown-altitude point the old file still marked airborne, from before the M1 fix).
- The download now streams into the parser, so the two overlap and no raw copy is written. Rejected: HTTP range requests to skip tar members (the tar has no index, so it would take one request per member).
- Limit: the 4.4 GB download is now the floor. 50x end to end is not reachable for one region and one day; the gain grows with regions per pass, because every byte downloaded can serve them all.
- Shortcut: a dropped connection fails the run with no resume. The daily job can just run again; `--keep-raw` downloads with size checks.

## 2026-12-18: Four regions from one download
- Decision: read the Baltic, Black Sea, Eastern Mediterranean and Middle East boxes (`ingest.REGIONS`) in one pass over each day's release. Townes picked this over history and source locations.
- Why: after the ingest speed-up, the download is most of the run, and each extra region costs only the parsing of its own traces. These are the areas gpsjam.org and public reporting show as busiest for GNSS interference.
- How: one combined prefilter regex for all boxes; each trace is parsed once and split by box. The boxes must not overlap (tested). The daily workflow loops aggregate and export over regions. The map has a region selector and zooms to the region's hexagons.
- Not done: boxes for the Caucasus north of 40 N or Myanmar; Black Sea MLAT coverage is almost nil (6 aircraft), so spoofing there can only be seen as jumps.

## 2026-12-18: MLAT must move like an aircraft
- Problem: near Tel Aviv, MLAT positions stayed near one inland point while aircraft climbed out over the sea, which made 5 false spoofing labels (docs/validation.md).
- Decision: an MLAT fix counts only if the MLAT track's speed over 30-120 s is within 50% of the reported ground speed. (Revised the same day after review: one-sided, see below.)
- Rejected: requiring the ADS-B track to be implausible too (a careful spoofer produces a smooth false track, which is the case MLAT is for); excluding airports (spoofing near airports matters).
- Cost: synthetic recall 0.972 to 0.965, precision 0.998 to 0.990.

## 2026-12-18: Safeguards for runs on Townes's PC
- Rule from Townes: anything that runs on their PC needs health and longevity precautions.
- `ingest` (the only heavy step) now: uses half the cores off CI (all on GitHub's runner, detected by `CI`), with `--workers` to change it; runs at below-normal priority, which the parsing processes inherit; refuses to start if the data drive would drop under 10 GB free; and by default streams the release, so no 4.4 GB/day is written to disk (less SSD wear). Memory stays bounded: at most 2 batches per worker in flight.
- Not done: reading CPU temperature (Windows gives no portable way without extra software). Lower priority and half the cores keep sustained load down instead.

## 2026-12-18: Less local storage
- Townes asked for less storage on their PC. Measured: project folder 360 MB (290 MB `.venv`, 66 MB Parquet for one day and four regions, 1.5 MB events and grids), plus about 300 MB of this project's packages in uv's shared cache on C:. The shared cache is 2 GB, mostly CUDA libraries from another project. The daily pipeline runs on GitHub, so nothing grows on the PC unless Townes runs days by hand.
- Done: Parquet written with zstd level 9 (66 to 56 MB for the reference day, same contents); `ingest` keeps only the newest 7 days of local day files (`--keep-days`).
- Rejected: dropping unused columns (rssi, sil, nac_v and others; another 9%, but loses data a later check may want); a project `uv.toml` cache next to the repo so the `.venv` is hard-linked instead of copied (uv resolves the path from the current folder, so running from a subfolder made a second 290 MB cache).
- Open: moving uv's cache to B: for all projects (`UV_CACHE_DIR`, a user setting) and clearing the other project's CUDA libraries are Townes's call.

## 2026-12-18: Review fixes (phase 5b)
- MLAT speed check made one-sided (drop MLAT only when slower than half the reported speed): the reported speed comes from the receiver being spoofed, so a two-sided check discarded MLAT exactly when a spoofer faked a stationary aircraft.
- MLAT-confirmed spoofing needs at least 60 s of false positions. Rejected: an absolute MLAT speed cap (would also need tuning, and the duration rule removed every bad-MLAT case seen).
- `prune` never deletes the day just ingested; downloads time out after 60 s without data; the free-space margin is 1 GB on CI (a runner has about 14 GB); the bot pulls before pushing; `export` refuses hourly grids; parsing workers return Arrow tables (smaller than Python rows held until the end); the map ignores out-of-date responses.

## 2026-12-18: Source-location layer
- Goal from Townes: show likely jammer locations on the map at the agreed level (res 5, 7 days late, minimum event count).
- Decision: fit a sum of sources to each 6-hour window (`sources.py`) instead of clustering events first and fitting one jammer per cluster. Why: in the Baltic, events from different jammers overlap in space and time, so no clustering separates them, while aircraft that kept GPS between two sources do.
- How many sources: add one at a time, keep it only if it predicts held-out aircraft better (8-fold cross-validation over whole aircraft, gain at least 3 standard errors). Rejected: a fixed number; BIC on points (points of one aircraft are correlated, so it accepts too many).
- Position uncertainty: jackknife over the same 8 refits, which costs nothing extra (rejected here: the 30-refit bootstrap of `localize.py`, several times slower with many sources).
- Gates to report a source: at least 20 affected aircraft it explains best, strength at least 0.3, radius at most 50 km, inside the region, and found again within 50 km in a second 6-hour window. Radius multiplied by 1.5, learned on synthetic days.
- Baltic only (`export.SOURCE_REGIONS`): in the other regions MLAT is too sparse and realistic tests gave false or badly placed sources (docs/validation.md).
- Only jamming events count as affected; points of unknown and spoofing events are left out.
- Privacy of exact positions: they are written only under git-ignored `data/`, the module prints counts only (workflow logs are public), and `export` is the single gate: res-5 cell, radius rounded up to 5 km, refused until 7 full days after the day ended. The 1-day rule for area maps now also counts full days.
- Workflow: each run also goes back 8 days for the source estimate, which means a second 4.5 GB download on GitHub's runner. Rejected: storing estimates until they are old enough (a public repo or its artifacts would leak them early). The step runs after the daily map is committed, with its own 30-minute limit, so its failure cannot cost the map. A missed day is not retried on its own; run the workflow by hand with that day.
- Known limits: assumes fixed ground transmitters; close neighbours merge into one point; jammers on for less than two windows are missed on purpose.

## 2026-12-18: Baltic box widened to 52.5-63.0 N, 14.0-34.0 E
- Why: the source fit kept pointing just outside the old box's north-east corner, and the box cut off the Finnish and Estonian traffic that can locate it. Approved by Townes as the next step.
- Trade-off: the new eastern part has no MLAT and little traffic. Tests with jammers planted there show sources are usually real but less exact (docs/validation.md), so the uncertainty radius was widened.
- Decision: one radius factor for all sources (2.6, was 1.5), taken from the first corner test. Rejected: a special factor for the corner only (the general test was also under-covered once jammers with longer range were planted, and a rule by longitude is hard to defend).
- 2026-12-15 and 2026-12-16 are re-processed on GitHub's runner with the wider box, so all map days show the same area.

## 2026-12-18: Map page rebuilt for speed and readability
- Townes found the page laggy on PC and phone, and the jammers hard to see behind the hexagons.
- Cause, from profiles in Edge with a 4x slower CPU and a phone screen: turning 16,000 H3 cells into polygons and copying them between threads blocked the page for about 0.3 s on every change of day or kind. Full-resolution drawing on 3x screens and hexagon outlines added load while panning.
- Decision: build polygons in a worker and hand MapLibre a blob address. MapLibre fetches blob addresses on the main thread, so `site/map-worker.js` registers a small protocol inside its workers to avoid that. Changing the kind now only changes the colors.
- Rejected: pre-made vector tiles (fastest at large scale, but many files per day in git); shipping polygons instead of cell ids (several times larger downloads); merging cells into larger ones when zoomed out (hides the 36 km² resolution the method reports).
- Jammers: markers sit at the middle of the published res-5 cell, and the "About 40 km N of ..." text is computed in the browser from that same point, so nothing more precise than the policy is shown.

## 2026-12-18: Palettes and motion on the map page
- Decision: use Townes's saved palettes with one meaning per role on page and map: background = sea, surface = land and panel, primary = GPS trouble, accent = jammers. Lagoon is the default.
- B612 was designed for cockpit displays, which fits aircraft data. Motion is limited to one ring per jammer that grows to the real uncertainty circle.
- Rejected: affectUI components (they need React; this page is plain HTML), a separate legend color scale (it would break the role rule).

## 2026-12-19: Fitting jammer positions to the whole day
- Decision: windows still decide WHETHER a source exists (two must agree). `refine` then decides WHERE, with one position for all its windows. Range, strength, edge and background stay free per window.
- Decision: model the missing data. A jammed aircraft without MLAT disappears, so a cell with only healthy aircraft is weak evidence there. This helped most in the corner, where MLAT ends.
- Two groups that land within 50 km after the fit are joined (within 20 km if one window saw both, since those may be two real neighbours); a fit that moves over 50 km is dropped; a window that disagrees widens the radius. A fresh review found the first two cases and a projection error that let a distant source shift another.
- Rejected after testing: fitting the jammer's height (worse), one edge width per jammer (no gain), weighting points by variance (no gain).
- Not done: combining several days. It would add the most evidence, but needs more days kept on the PC or in the workflow.

## 2026-12-20 · One calculation for two outputs

Aggregation and source fitting both needed the event table and the full set of eligible points. Each command used to run the same rolling windows and time matches twice. We now keep a narrow temporary table inside one DuckDB connection. A left join retains unflagged traffic and short events that may fail the final event filter. Dropping those rows would change the denominator. An on-disk cache would need careful invalidation after any change to the MLAT file or a threshold. The temporary table dies with the connection, which caps DuckDB memory at 2 GB and uses the project's worker limit. Separate commands still work independently.

Join order can change which callsign is returned by an arbitrary-value aggregate. Pick the first non-null callsign by timestamp for both routes. This clarifies the metadata when a flight changes identity mid-event. It leaves the detection and corroboration rules intact.

## 2026-12-20 · Daily atlas and coverage

Sparse traffic makes fractions jump. One affected aircraft among three carries much more weight than one among a hundred. Keep the publication floor and let readers raise the minimum. Compare the preceding available day in the same region, name both dates, and show only cells that qualify twice. No previous observations means no comparison. Treating missing data as zero would manufacture changes.

The optional sensitivity check tries to erase the difference by changing one aircraft's classification on each date in opposite directions. With fixed counts n and b, a change must exceed 1/n + 1/b in magnitude to survive. The display still reports the observed change on inspection. A statistical confidence interval would require assumptions about independent aircraft and repeat flights that the published totals cannot support. Unknown events stay under All. Subtracting the two named categories could count an aircraft twice.

The overview draws published H3 boundaries from compact typed arrays in one worker and uses a local Natural Earth outline. It only needs the selected day and the earlier comparison file. A per-cutoff count table avoids rescanning every cell when reporting totals. Redrawing the chart still takes work. We kept detailed streets on a separate online page, with the same region and date, and limited retained GeoJSON blobs to three. This avoids requiring network tiles and WebGL for basic comparisons. The overview uses an approximate regional projection and city labels for orientation only. The published uncertainty is preserved. No source locations are refined.

The graphic system uses a ruled paper layout, an original orbit illustration, Archivo headings and IBM Plex Mono for measurements. The atlas uses green for its controls, keeping orange and red for the observations. The street page retains its theme choices.

## 2026-12-20 · Group visits before counting flights

The previous grid built a Python string per observation and joined the same events twice. Keep H3 identifiers as unsigned integers until the final groups, preserving the original coordinate precision. Collapse each aircraft's visits to one row per cell and UTC hour, retaining separate flags for any kept event, jamming and spoofing. Unknown events contribute only to the first flag. A daily count still needs distinct aircraft because the same plane can visit in several hours. Adding the hourly totals would double count it. A private temporary table trades bounded DuckDB workspace for one join. Both grids were compared with the former method on a full local day and on small cases spanning multiple hours and midnight.

## 2026-12-20 · Avoid redrawing the whole atlas during movement

The worker already unpacked the cells. Redrawing thousands of polygons for each pointer move still occupied the browser. Keep a padded overview and one close-up, each targeting at most four million pixels before rounding (about 16 MB of RGBA pixels each). Move the crop while placing labels and looking up cells against the current projection. Small batches of 64 cells limit the complexity of individual fills. A single close-up alone caused stalls when zooming out again after a pause.

A scaled map can look soft until 130 ms of wheel inactivity. Then rebuild at the current scale. Rebuild immediately when the crop would expose blank edges. Changes to data, display options or dimensions discard both views. A long drag can still pay for another paint. Keeping every zoom level would use more memory on phones. Removing cells or substituting coarser counts would change what the overview conveys. The publication gate and detailed street view are unchanged.

## 2026-12-20 · Prepare the next map before leaving the current one

A long drag can use up the margin around a cached map. After the view has moved through 22% of that margin and is moving outward, project the displacement to 130% of the margin. This gives the worker time to draw an overlapping view. These are heuristics. Keep the visible crop unchanged until the existing image runs out. Recheck the exact crop before using the prediction.

The worker uses the same renderer, coastline, selected public counts and filters. No new map data is fetched. One in-flight render and one prepared bitmap limit speculative work. The extra copy of the grid and raster memory buy time on the main thread. Discard stale results using a generation number and close unused bitmaps. A full tile pyramid would need more cache management. Sudden jumps, unsupported browsers and missed predictions can still use the existing synchronous draw. Zoom retains its separate refinement step. The street layer and publication controls are unchanged.

## 2026-12-21 · Repository navigation

Keep the current capabilities and limitations at the top of the README and link each component to its checks in the [developer guide](../CONTRIBUTING.md). Keeping the existing paths preserves the export destinations, map URLs and scheduled publishing job. Moving working files into new folders would have coupled a documentation change to deployment. The changelog records what changed. Readers can use the current guide without reconstructing the implementation from that history.

## 2026-12-22 · One atlas with two backgrounds
- Decision: the street map stops being its own page and becomes a background choice inside the atlas. `atlas.mjs` owns the controls, loading and wording. `outline.mjs` and `streets.mjs` only draw, and share one interface. `detail.html` redirects, so old links keep their region and day.
- Why: Townes found that features felt added on rather than part of one product. The two pages each had their own regions, dates, city list, data worker, color scale, control layout and names for the same thing ("estimated source areas" and "likely jammers"). Comparison existed only on one and the jammer list only on the other. Shared styles alone would have hidden that and left every new feature to be built twice.
- Look: the atlas style. It matches Townes's reference images, reads well in daylight and prints, and needs no network. Purple is reserved for likely jammers. The Lagoon, Copper and Glacier themes and the animated ring went with the old page, since each would have needed a second set of class colors that stay readable on both backgrounds.
- The day menu became a strip with one column per calendar day, so gaps in the data are visible. Its bars come from four counts per day that `export` now adds to the index, computed from the already public file.
- Class limits are data, read by both the canvas painter and the MapLibre style, so a cell cannot have different colors in the two views.
- MapLibre is loaded only when streets are chosen, with integrity hashes. Rejected: bundling it (about 800 KB for an optional view); one WebGL map for everything (the page would stop working offline).

## 2026-12-22 · One path through the pipeline
- Decision: `aggregate.region_day` is the only way to get events and points, for the daily job, the source fit and every synthetic test. The separate `detect` and `points` queries, the `detect` command and two benchmarks that kept old code alive are gone.
- Why: the old `detect` command wrote uncorroborated events over the corroborated file of the same name. The evaluation scripts each had their own copy of the pipeline and left temporary files behind.
- Distances and radio horizon moved to `geo.py`. The real source fit used to import them from the module that makes synthetic jammers.
- GitHub now runs the tests on code changes. Before, a broken change could reach the daily job untested.

## 2026-12-22 · Spoofing seen as a crowd on one spot
- Decision: a point is "shared" if at least 4 aircraft report the same 0.01 by 0.02 degree cell in the same 10 seconds and their pressure altitudes span more than 3,000 ft (highest minus lowest). An event with 3 or more shared points is spoofing, whatever the reported integrity, and needs no other corroboration.
- Why: the earlier rules needed MLAT, or a jump out and back within five minutes. Outside the Baltic there is almost no MLAT and real spoofing lasts longer, so it was missed. Most of these positions counted as healthy traffic. A receiver fed a false signal still reports good integrity, but pressure altitude does not come from GPS, so aircraft at 5,000 and 39,000 ft that claim one spot expose the signal.
- Why 4 and 3,000 ft: two aircraft share a cell many times a day and three do now and then, at normal flight level spacing. Four did not in any region-day without such crowds. One group of four at 3,700 to 3,900 ft and 269 kt looked like a formation, so a height spread is required.
- Tradeoffs: a crowd on a cell border can be split and missed. Fewer than four spoofed aircraft are missed. The label covers the whole event, so cells an aircraft crossed just before capture also count as spoofed (84 to 90% of the points in these events are shared).
- On the map: marks show where aircraft claimed to be. The page says that the aircraft, and possibly the transmitter, were elsewhere. No spoofer position is estimated.
- Publishing: a spot is a resolution 6 daily cell with a count of at least four aircraft, inside the existing policy for daily cells. Times stay local, as hourly grids do.
- Views draw "marks" without knowing what they mean, so the jammer and false position layers share one implementation in each view.

## 2026-12-22 · Not combining days, and still Baltic only
- Decision: keep one source fit per day, for the Baltic only. A working version that fits two days together was tested and removed (commit b1f7475, results in `docs/validation.md`).
- Why: the reason to combine was a closer position, and the trials did not show one. More days do not add directions to look from, since the same routes and the same blind spots repeat. It did find more of the jammers that stayed put, but the rings grew, a jammer that moved could be merged into one mark, and the daily job would have to keep files between runs. The strip and the Play button already show whether a source comes back.
- A trap worth remembering: the first version of the test compared the combined error with the mean error of the two days and "won" every time. The error of an average position can never exceed the average error, so that test could not fail. It now compares with the latest day alone.
- Other regions: the sources reported there are too often false. The next thing to try is new evidence: an aircraft that vanishes and reappears along its route may have been jammed in between. That needs a way to tell jamming from plain gaps in receiver coverage.

## 2026-12-23 · Vanished aircraft tested, not used
- Decision: the source layer stays Baltic only, and gaps in tracks are not used as evidence. The trial stays in `scripts/vanish_eval.py` because it changes nothing in the pipeline and a better baseline can be tried with it.
- Idea: an aircraft that vanishes and reappears on course may have been jammed in between. A gap alone proves nothing, since receivers lose aircraft too. The other day tells the two apart, and it cut false sources from 47 of 59 to 1 of 12.
- Why not publish: two of three regions still gave false sources. With the strict rule the Eastern Mediterranean gave none in 28, but its radius missed the mark set beforehand by one jammer, and moving the mark afterwards would make the test worthless. On the real days it found nothing new.
- The deeper limit: a jammer that runs every day looks exactly like missing receivers. Its area rarely counts as reliable on any day. More days help only if some of them are quiet.
- What could still work: a baseline that does not depend on GPS, such as knowing where receivers hear aircraft that send no position. The adsb.lol traces kept here hold only points with a position.

## 2026-12-23 · Why most spoofed flights could not be rebuilt
- Question: on December 10, 173 of 221 spoofed stretches in the Middle East could not be rebuilt. This was a one-off check with local scripts, not part of the pipeline.
- First finding, mostly overturned below: the edge of our own region box looked like a main cause. 103 of the 173 have a genuine position within 90 minutes on one side only. Flown on from that side with airspeed and heading, 50 of them are over the southern edge at 24° N, or would be within 10 minutes. For rebuilt flights the same test gives 4 of 96. The estimate is off by tens of km, so single cases are uncertain, but not a difference that large.
- Not explained: the rest of the one-sided flights, and 66 with no genuine position near either side. Poor reception is a guess. Most stretches listed as "too long" are separate flights hours apart, so raising the 90 minute limit would not help.
- Tried: joining the two neighbouring regions, which needs no new data. It rebuilds 26 instead of 23 of the 45 December 15 stretches in the Eastern Mediterranean and changes nothing in the Middle East. Not adopted for so little.
- Tested: December 10 read again with the box extended from 24° N to 12° N. It rebuilds 61 of 230 stretches instead of 48 of 221. Only 9 of the 103 one-sided flights were recovered, far below the 50 that crossed the edge. The other 4 new ones were sent to false spots south of the old edge.
- Why so few: adsb.lol hears almost nothing below 22° N there. The aircraft did cross the edge, into airspace with no receivers. Of the 214 missing sides that remain, 132 have no reception or less than a minute of it, 49 are heard but never with good integrity, and 33 have good integrity but fail the motion checks.
- Decision: keep the regions as they are. Coverage is mostly a limit of the data. Loosening the motion checks could reach the 33 at most, and they are what keeps false positions out.

## 2026-12-23 · Spoofed aircraft rebuilt from airspeed and heading
- Decision: between the last genuine position before spoofing and the first after it, add up airspeed and heading, and let a wind that changes steadily from one end to the other close the gap. A trial in `unmask.py`, not on the map.
- Why: outside the Baltic almost nothing tracks an aircraft without GPS. Airspeed comes from air pressure and heading from a compass or gyros, and spoofed aircraft keep sending both. They are also heard while spoofed, so this evidence does not depend on telling jamming from poor coverage, which stopped the vanished-aircraft trial.
- Prior work: Stanford estimates the true location by interpolating between the known positions before and after (https://web.stanford.edu/group/scpnt/gpslab/pubs/papers/Lo_ION_ITM_2026_Observations_of_Spoofing.pdf). The straight line and the smooth curve in the evaluation stand in for that. No earlier use of airspeed and heading on ADS-B data was found in a short search, which is not proof that there is none.
- Why Mach or indicated airspeed instead of the broadcast true airspeed: readsb rarely reports the latter for spoofed aircraft.
- Test design: healthy flights get the radio silences of the real spoofed ones. The first version did not do that and gave errors of about half a kilometre for 5 to 10 minutes, far too good.
- Where the spoofer stood: only an area is bounded, by which places one antenna could reach every caught aircraft from. It is large and rests on one fixed antenna per spot. The evaluation prints sizes only. Showing any such area would need a change to the publishing policy, which allows sources in the Baltic only.
- Left out: winds from neighbouring aircraft or weather models, turn rates to fill silences, and terrain.
