# Project brief: GPS jammer hunter (written 2026-12-16)

## Pitch
Open pipeline that detects GNSS jamming and spoofing from public ADS-B aircraft data, estimates where interference sources are with honest uncertainty, and publishes a regularly updated public map. Chosen as the strongest software-only project because it runs on real public data, so its results are real, not synthetic.

## Why it matters
- GPS denial is now routine where forces operate (War on the Rocks, Feb 2026: https://warontherocks.com/cogs-of-war/when-gps-goes-dark-building-a-force-that-navigates-from-orbit-to-seabed/). The US Army contracted Pacific Defense for a next-gen Assured PNT card (Defense Post, Jul 2026: https://thedefensepost.com/2026/07/02/us-army-pacific-defense-contract/).
- Aircraft broadcast integrity and accuracy indicators (NIC, NACp, rc) in ADS-B; drops in them reveal interference.

## Prior art (differentiate, do not claim novelty)
- gpsjam.org: daily interference map (aggregation only).
- Schafer, Soeruer, Kippak, "Jammer on the Horizon" (SeRo Systems / Estonian Air Navigation Services): localizes jammers by reconstructing the jammer's radio horizon from ADS-B. https://disco.cs.rptu.de/downloads/publicationfiles/jammer_on_the_horizon.pdf
- Liu, Lo, Blanch, Chen, Walter (Stanford), "Locating GNSS interference sources using ADS-B with non-linear least squares", NAVIGATION 72(3), Sep 2025. https://navi.ion.org/content/72/3/navi.716 ; resources: https://rfi.stanford.edu/resources
- Darabseh et al., "Detecting GPS Jamming Incidents in OpenSky Data", OpenSky Workshop 2019.
- Jansen et al., poster on localizing GPS spoofers from ADS-B.

Differentiators: fully open source and reproducible; one pipeline for both jamming and spoofing; calibrated uncertainty (ellipses checked against injected synthetic jammers); multiple data sources; a regularly updated public map; clean engineering (tests, CI).

## Data sources (checked 2026-12-16)
- adsb.lol (primary, free, no account): daily dumps of all aircraft traces as GitHub releases in `adsblol/globe_history_YYYY` (for example `globe_history_2026`, ~652 GiB so far), ODbL license, readsb JSON format with `nic`, `rc`, `nac_p`, `sil`, `nic_baro`. Day files can be split tars (`cat ... .tar.aa .tar.ab | tar -xf -`). Process by region and time window, never whole days blindly. https://github.com/adsblol/globe_history_2026 , https://www.adsb.lol/docs/open-data/historical/
- ADS-B Exchange samples: free readsb-hist snapshots every 5 s, first day of each month only. https://www.adsbexchange.com/?p=1841
- OpenSky Trino: full history, free for research and non-commercial use, needs an account and an approved access application (Townes applies himself). https://openskynetwork.github.io/opensky-api/trino.html
- Optional later: Townes's own RTL-SDR ADS-B receiver (~$30-40) feeding adsb.lol.

## Method
1. Ingest: download a region/time slice, convert to Parquet, query with DuckDB.
2. Event detection: per aircraft, flag integrity collapse (NIC/NACp drop, rc blow-up) or loss of position while the transponder is still heard. Filter receiver-coverage artifacts (the Stanford team found most data losses are not interference).
3. Aggregation: H3 hex grid, hourly / daily fraction of affected aircraft (gpsjam-style baseline layer).
4. Localization: per event cluster, model the jammer as a ground emitter with radio-horizon / line-of-sight geometry and altitude dependence; estimate position with nonlinear least squares and with the horizon method; uncertainty from the covariance plus a bootstrap.
5. Spoofing detection: position jumps, position vs velocity inconsistency, many aircraft reporting the same false location, mismatch against MLAT positions where available.
6. Validation: inject synthetic jammers into real traffic (known truth) to measure localization error and uncertainty calibration; compare real detections against publicly reported interference events.
7. Publish: static web map on GitHub Pages (MapLibre / deck.gl), README plots, optional scheduled refresh via GitHub Actions within free-tier limits, and a 20-30 s screen-recording clip.

## Responsible publishing (decide with Townes before M1)
Precise, near-real-time coordinates of military jammers in active conflict zones could help someone target them. Default proposal: publish aggregated maps, and localization only at the resolution already shown in published research and news, with a delay. State the policy in the README.

## Milestones / definition of done
- M1: repo skeleton, `docs/data-access.md`, download and Parquet conversion for one region/day, schema doc, tests.
- M2: event detector and H3 aggregation reproducing a known interference area; artifact filtering measured.
- M3: synthetic-jammer injection harness; localization (NLS and horizon) with error and calibration numbers.
- M4: spoofing detector with worked examples.
- M5: public map page, README with real results, clip; independent review by a fresh agent; every README number re-run and checked.

## Planning home
Planning notes live in the claude.ai project "EE Project Updates" (doc `claude/project-e-gps-jammer-hunter.md`). If plans change there, Townes will update this file.
