# Washington Highways by Milepost: Linear Referencing for Fish Passage and Traffic

[![tests](https://github.com/shaerlimtiaco/wa-highway-lrs/actions/workflows/tests.yml/badge.svg)](https://github.com/shaerlimtiaco/wa-highway-lrs/actions/workflows/tests.yml)

Where are King and Pierce County's salmon-blocking culverts on Washington's state highway system, by route and milepost, and how much traffic runs over them? I located WSDOT's fish passage barriers on WSDOT's linear referencing system (LRS) in ArcGIS Pro, ran a QC review of the results, and overlaid 2023 traffic volumes using dynamic segmentation.

![Fish passage barriers by milepost over 2023 traffic volumes](outputs/culverts_traffic_map.png)

## Key findings

- **351 of 360 barriers (97.5%) located on their recorded state route.** Of the 9 that weren't: 5 have no route recorded in WSDOT's data, 2 are on access roads (not state highway mainline), and 2 sit more than 1,000 feet from their recorded route (SR 509 and SR 99).
- **75 barriers sit under highway segments carrying more than 100,000 vehicles a day.** All 10 of the busiest are on I-5, with the top site at 252,000 vehicles a day near Tacoma and clusters at Federal Way and the I-405 interchange in Tukwila.
- **The LRS measures are accumulated route mileage (ARM), not posted mileposts (SRMP).** I found this from a constant offset per route between WSDOT's recorded mileposts and the located measures (for example, SR 410 is offset by 8.87 miles at culverts 13 miles apart). WSDOT's traffic data independently confirms it: its fields are named `BeginAccumulatedRouteMile` and `EndAccumulatedRouteMile`.
- **Converting to posted mileposts (SRMP) matched WSDOT's recorded milepost for 309 of 351 barriers (88%).** I found 65 milepost equations (places where the sign numbers jump, like +7.06 miles on US 2 at ARM 120.97) using WSDOT's state route points, and converted each barrier's ARM through them. All 7 milepost breaks my QC rules flagged turned out to be real milepost equations, and all 7 match after conversion.
- **A data steward report sorts the 42 remaining mismatches by cause.** 6 records store the accumulated route mileage (ARM) where the milepost (SRMP) belongs, for example I-90 Exit 27, recorded at 25.37 where the sign milepost is 27.29. 3 carry the milepost of a ramp rather than the mainline, 1 sits beside a milepost equation, and 32 differ by 0.5 mile or less. My original QC rules flagged all 9 of the clear errors.
- **Overlaying speed limits and traffic volumes (dynamic segmentation) produced 1,622 combined segments on 1,586 miles of the 31 routes.** 76 barriers sit under highways carrying 100,000+ vehicles a day at 60 mph or more, where a culvert replacement means closing lanes on the region's busiest roads. 173 miles of 60 mph highway carry 100,000+ vehicles a day, while 70 mph applies mostly to rural highways under 40,000.
- **Both layers have the same 3 gaps (13.5 miles), so the gaps are in the route network, not the data.** US 2 (ARM 275.14 to 278.73) and SR 161 (25.83 to 29.87) likely share pavement with I-90 and SR 512, where WSDOT records the roadway on the other route, and SR 509 (17.48 to 23.37) has a break in the route. Neither layer has overlaps.
- **10 of the 31 routes changed length between WSDOT's 2010 LRS and today, so 32 barriers have a different ARM now than in 2010.** Matching points along the 2010 route lines to today's routes showed where: SR 99 lost a 1.6-mile stretch near downtown Seattle and shifted by -0.15 mile, consistent with the viaduct's replacement by the tunnel; SR 900 lost a 1.5-mile stretch and shifted by -2.51 miles; SR 16 changed at its start in Tacoma (+0.15 mile), and I-5 shifted -0.10 mile near Tacoma. A location recorded by ARM is only correct for the LRS version it was recorded in.
- **Migrating 356 legacy events from the 2010 LRS to today's accounted for every one.** I built a legacy event table by locating each barrier on the 2010 route lines, then migrated it using only route + 2010 milepost, two ways: measure translation through a calibration table (27,090 calibration points on all 31 routes) and geometry. The reconciliation ledger puts every event in exactly one group: 277 unchanged, 62 shifted and migrated correctly, 8 where only one method matched, 5 where both methods agree with each other but not with today's milepost (pointing to the legacy record, not the migration), and 4 not migrated because they're more than 150 m from any 2010 route. None were lost.
- **QC review flagged 15 records and 7 milepost breaks.** The review list includes 9 ramp, exit and right-of-way records whose mileposts likely belong to a related roadway. The 5 major breaks (SR 18, SR 99, SR 167 and SR 509 twice) are consistent with realignments or route gaps.

| Barriers by daily traffic (2023 AADT) | Count |
|---|---|
| Under 10,000 | 94 |
| 10,000 to 40,000 | 95 |
| 40,000 to 100,000 | 87 |
| 100,000+ | 75 |

## Method

1. **Routes:** WSDOT's State Route LRS (756 route features, with measures stored as M values). Filtered to the 188 mainline routes, whose Route IDs are exactly 3 characters. Ramps, couplets and frontage roads have longer IDs.
2. **Barriers:** WSDOT Fish Passage Inventory, King and Pierce counties, `Barrier_Status_Desc = 'Yes'`: 360 barriers in December 2026 (363 in my earlier fish passage analysis; the inventory is updated regularly).
3. **Locate Features Along Routes** with a search-radius test:

| Search radius | Located | On the correct route |
|---|---|---|
| 100 ft | 210 | 99.0% |
| 300 ft | 315 | 98.4% |
| 1,000 ft | 359 | 96.4% |

   A wider radius finds more culverts but snaps more of them to the wrong highway at interchanges. I solved this with an **attribute-constrained locate**: search 1,000 feet, keep all nearby routes, then keep only the match on each barrier's recorded route.
4. **QC rules** (`lrs_pipeline.py`), comparing WSDOT's recorded milepost with the located measure along each route:
   - *Isolated outlier:* offset differs by more than 0.25 mi from both neighbors.
   - *Outlier group:* the offset dips and returns to its previous level within 3 records.
   - *Milepost break:* the offset shifts and stays shifted. Only clean records are used as the reference level.
   - Records are flagged by the numbers, then explained by the label in `Road_Name` (for example, "NB on-ramp").
5. **ARM to SRMP conversion** (`arm_to_srmp.py`): download WSDOT's All State Route Points (each point carries ARM and SRMP), find milepost equations where SRMP changes by a different amount than ARM between neighboring points, then convert each barrier from the last route point at or before it. Checked against the milepost WSDOT recorded for each barrier, within 0.05 mile.
6. **Data steward report** (`steward_report.py`): sort every mismatch into one cause, in order: recorded ARM instead of SRMP (only where the two differ by at least 0.25 mile, so they can be told apart), ramp or related-roadway milepost (only for differences over 0.5 mile), next to a milepost equation, small difference, or unexplained. Each record gets a reason and a suggested fix.
7. **Line event overlay** (`line_overlay.py`): download WSDOT's legal speed limits (increasing direction, route IDs like `005i`) and 2025 traffic sections, check each layer for gaps and overlaps, then cut each route wherever either layer changes so every segment carries one speed limit and one AADT. Each barrier takes the values of the segment it sits on.
8. **LRS versions over time** (`lrs_versions.py`, `change_points.py`): compare each route's length in WSDOT's 2010, 2022 and current LRS, then for the routes that changed, sample the measured 2010 route lines about every 0.02 mile, match each sample to the nearest point on today's route (within 30 m) and compute the shift, today's ARM minus 2010's. Off-route samples (3 or more in a row) mark stretches rebuilt elsewhere or removed. Shifts are smoothed over 7 points and count only above 0.05 mile, so small re-measurement differences don't read as realignments. Each barrier gets the shift at its location.
9. **LRS migration** (`legacy_inventory.py`, `legacy_events.py`, `migrate_events.py`):
   - WSDOT publishes only current traffic data (2025, on the current LRS), so there's no real legacy event table to download. I built one the way legacy records were made: each barrier located on the measured 2010 route lines from its GPS position, reading the 2010 measure by interpolating between vertices. Check: on routes that didn't change, 96.4% of 2010 measures fall within 0.03 mile of today's (median difference 0.003 mile).
   - Migration uses only route + 2010 measure. Method A interpolates the shift from a calibration table: every 2010 vertex within 30 m of today's route, matched to today's ARM and smoothed over 7 points. It requires a calibration point within 0.5 mile on each side. Method B finds the spot at that measure on the 2010 line and reads today's ARM at the nearest route point.
   - Reconciliation compares both with each barrier's ARM on today's LRS (within 0.03 mile) and assigns exactly one group, with a ledger that must total the number of legacy events. The two methods share the same source lines and route points, so they aren't fully independent. They differ in how they use them: interpolating a table vs. locating the exact spot.
10. **Route Event Layer** to draw the events by route and milepost, and **Overlay Route Events** to attach each barrier to its 2023 AADT traffic section.

## What I caught along the way

- **Route IDs stored as numbers.** Importing the events CSV turned `'005'` into `5`, so only 110 of 351 events drew on the map (routes numbered 100 and up still matched). The tool reported 351 events with no error. I caught it by checking geometry, then stored route IDs as text: 351 of 351 placed.
- **A blank that wasn't blank.** Mainline routes' `RelRouteType` holds an invisible byte-order-mark character, so filtering on an empty value would have missed them. Filtering on Route ID length avoids it.
- **My own QC rule over-flagged.** The first version compared each record to its neighbors, so one outlier created a fake "break" next to it. The second version used a flagged outlier as a reference and flagged 18 good records. The final version walks each route using only clean records as the reference.
- **My first category rules were too loose.** Reading examples from each category showed a record "recorded as ARM" where ARM and SRMP were only 0.08 mile apart, and a "ramp milepost" only 0.11 mile off. Neither explanation held up, so I required a clear gap before assigning those causes. The clear-error categories dropped from 19 records to 9, all of which my original QC had flagged.
- **Route IDs differ between WSDOT datasets.** Speed limits add a direction letter (`005i`, `005d`), traffic sections don't (`005`), so the first download matched nothing. Printing sample records showed the format, and the speed limit layer also turned out to carry WSDOT's own SRMP with ahead/back indicators, the milepost equations from step 5 written into the data.
- **Tiny "gaps" were rounding.** The first QA run reported 10 gaps; 7 were 0.01 mile, at the same spots in both layers, from two-decimal measures. Raising the tolerance to 0.015 mile left the 3 real ones.
- **My first change-point run was mostly noise.** It reported 25 tiny shifts on I-5 that went up and down (-0.04, 0.00, -0.10, -0.15, -0.11) and one "missing stretch" from ARM 83 to 136 that was really 41 scattered points. A realignment shifts everything after it once and the shift stays; wobbling shifts of a few hundred feet come from WSDOT redrawing the line over 12 years. Requiring 3 off-route points in a row, smoothing the shift and counting only shifts over 0.05 mile cut the barriers flagged as shifted from 62 to 32.
- **There was no legacy data to migrate.** WSDOT's traffic layers hold only 2025. Building legacy measures by subtracting the shift from today's measures would have made the migration test circular (it would always "pass"), so I located each barrier on the 2010 lines from its GPS position instead.
- **"Not on a 2010 route" was mostly not about roads moving.** At a 60 m limit, 63 barriers failed. But 37 were also more than 60 m from *today's* route: culvert GPS points sit at inlets and outlets, off the centerline, and the 2010 lines are 1:24,000 data. Raising the limit to 150 m and flagging only barriers much farther from the 2010 line than from today's line (50 m or more) left 16 flags and 4 off-route.
- **The flagged I-90 barriers hadn't moved in milepost terms.** Twelve flags clustered near I-90 ARM 26 to 28, on a route whose length didn't change. After migration, most came out unchanged. The 2010 and current lines trace different roadways of the divided highway there, so the culverts look far away sideways but their mileposts hold.
- **A route's length can stay the same while measures inside it shift.** My first translation table covered only the 10 routes that changed length, so SR 202 (about -0.05 mile) and US 2 (about -0.07) were assumed unchanged. Offsetting changes canceled out in the total length. The geometry method caught them; building calibration points for every route fixed the translation.
- **Straight highways have few vertices.** The first version required a table entry within 0.1 mile and missed events on long straight stretches. Interpolating between the calibration points on either side, as LRS measure translation does, fixed most of them.
- **When both methods agree and still miss, look at the source.** Five barriers migrated to the same measure by both methods but differ from today's ARM by 0.03 to 0.06 mile. One sits on an overflow side channel 38 m off the 2010 line, and others are on the divided I-90 stretch. That points to where the legacy events were recorded, not to the migration, so they get their own group.
- **Ramp records get mainline traffic.** 4 of the top 10 traffic results are ramp or right-of-way records (two I-5 off-ramps, a northbound right-of-way site and one at S 288th St). Their mileposts were consistent, so QC didn't flag them, but the mainline AADT overstates the traffic over a ramp. Traffic figures for ramp and right-of-way records should be read as an upper bound.

## Tests

The milepost, overlay and change-point logic lives in `lrs_tools.py`, and the scripts import it. `tests/test_lrs_tools.py` runs it on small made-up highways where the right answer is known in advance (14 tests, no downloads), and GitHub Actions runs them on every push. `tests/test_migration.py` adds 17 tests for the migration: locating on a measured line, both directions of measure, calibration (including each route's last vertex and stretches that no longer exist), interpolation without guessing across big gaps, and every reconciliation group. That makes 31 tests in all. One test found that calibration was skipping each route's last vertex, and one rule (the 30 m calibration limit) wasn't covered until I broke it on purpose. Several tests lock in the mistakes caught above: a 0.01-mile rounding wobble is not a milepost equation or a gap, a ramp label alone doesn't make a ramp milepost, and wobbling shifts are not a realignment. I checked that each of those tests fails when its rule is removed from the code.

Run them with `pip install pandas numpy requests pytest`, then `pytest`.

## Outputs

| File | What it holds |
|---|---|
| `outputs/culvert_events_flagged.csv` | All 351 located barriers with route, measure, recorded milepost, offset and QC flag |
| `outputs/exceptions_for_review.csv` | The 15 records for a data steward to review, each with a reason |
| `outputs/culvert_aadt.csv` | Each barrier with its 2023 AADT and traffic class |
| `outputs/milepost_equations.csv` | The 65 milepost equations on the 31 routes, with back and ahead values |
| `outputs/culvert_events_srmp.csv` | Each barrier with its converted SRMP and the difference from WSDOT's recorded milepost |
| `outputs/steward_report.csv` | The 42 mismatches, each with a cause, reason and suggested fix |
| `outputs/speed_traffic_segments.csv` | The 1,622 combined segments with speed limit and AADT |
| `outputs/culverts_speed_traffic.csv` | Each barrier with its segment's speed limit and AADT |
| `outputs/line_event_qa.csv` | Gaps and overlaps found in each line event layer |
| `outputs/route_length_by_version.csv` | Each route's length in the 2010, 2022 and current LRS |
| `outputs/route_change_points.csv` | Where each changed route shifted, and stretches no longer on the route |
| `outputs/culverts_arm_2010_vs_now.csv` | Each barrier on a changed route with its 2010 ARM, current ARM and shift |
| `outputs/legacy_culvert_events_2010.csv` | The legacy event table: each barrier's 2010 measure and status |
| `outputs/calibration_2010_to_now.csv` | 27,090 calibration points (2010 measure to today's shift) on all 31 routes |
| `outputs/migrated_culvert_events.csv` | Each legacy event with both migrated measures, today's ARM and its reconciliation group |
| `outputs/culverts_traffic_map.png` | Map of barriers by milepost over traffic volumes |
| `SOP.md` | Step-by-step procedure for repeating the analysis |
| `lrs_pipeline.py` | The ArcGIS Pro pipeline, safe to rerun |
| `lrs_inventory.py` | Lists the layers and fields in WSDOT's LRS and traffic services |
| `arm_to_srmp.py` | Finds milepost equations and converts ARM to SRMP (pandas, no ArcGIS needed) |
| `steward_report.py` | Sorts the mismatches into a data steward report |
| `line_overlay.py` | Overlays speed limits and traffic sections and checks both for gaps and overlaps |
| `lrs_versions.py` | Compares route lengths across LRS versions |
| `change_points.py` | Finds where each route changed and which barriers' measures shifted |
| `legacy_inventory.py` | Checks which years of WSDOT traffic data exist and which LRS version they use |
| `legacy_events.py` | Builds the legacy event table on the 2010 route system |
| `migrate_events.py` | Migrates the legacy events two ways and writes the reconciliation ledger |
| `lrs_tools.py` | Shared functions for milepost equations, steward categories, line event overlay and change points |
| `tests/test_lrs_tools.py`, `tests/test_migration.py` | 31 tests on made-up highways, run automatically by GitHub Actions |

## Data sources

- [WSDOT State Route LRS](https://data.wsdot.wa.gov/arcgis/rest/services/Shared/LRSData/FeatureServer/0)
- [WSDOT Fish Passage Inventory Barrier Status](https://data.wsdot.wa.gov/arcgis/rest/services/Shared/FishPassageData/FeatureServer/4)
- [WSDOT All State Route Points (ARM and SRMP)](https://data.wsdot.wa.gov/arcgis/rest/services/Shared/AllStateRoutePoints/FeatureServer/0)
- [WSDOT historic LRS snapshots (2010, 2022)](https://services.arcgis.com/IYrj3otxNjPsrTRD/ArcGIS/rest/services/WSDOTHistoricStateRouteData24K_2010/FeatureServer)
- [WSDOT Legal Speed Limits](https://data.wsdot.wa.gov/arcgis/rest/services/Shared/RoadwayCharacteristicData/FeatureServer/4)
- [My fish passage barriers with GPS locations](https://github.com/shaerlimtiaco/fish-passage) (used as the migration's events)
- [WSDOT Traffic Sections, 2023 AADT](https://data.wsdot.wa.gov/arcgis/rest/services/Shared/TrafficData/FeatureServer/1)

## Tools

ArcGIS Pro (Locate Features Along Routes, Make Route Event Layer, Overlay Route Events), ArcPy, pandas, Python

## Related work

This project connects my [fish passage analysis](https://github.com/shaerlimtiaco/fish-passage) to my [EV charging gap analysis](https://github.com/shaerlimtiaco/wa-ev-charging-gaps). Next, I'll use the same routes and mileposts to rank where Washington's next EV fast chargers should go.

Portfolio: [shaerlimtiaco.github.io](https://shaerlimtiaco.github.io)
