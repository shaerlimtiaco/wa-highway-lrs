# Washington Highways by Milepost: Linear Referencing for Fish Passage and Traffic

Where are King and Pierce County's salmon-blocking culverts on Washington's state highway system, by route and milepost, and how much traffic runs over them? I located WSDOT's fish passage barriers on WSDOT's linear referencing system (LRS) in ArcGIS Pro, ran a QC review of the results, and overlaid 2023 traffic volumes using dynamic segmentation.

![Fish passage barriers by milepost over 2023 traffic volumes](outputs/culverts_traffic_map.png)

## Key findings

- **351 of 360 barriers (97.5%) located on their recorded state route.** Of the 9 that weren't: 5 have no route recorded in WSDOT's data, 2 are on access roads (not state highway mainline), and 2 sit more than 1,000 feet from their recorded route (SR 509 and SR 99).
- **75 barriers sit under highway segments carrying more than 100,000 vehicles a day.** All 10 of the busiest are on I-5, with the top site at 252,000 vehicles a day near Tacoma and clusters at Federal Way and the I-405 interchange in Tukwila.
- **The LRS measures are accumulated route mileage (ARM), not posted mileposts (SRMP).** I found this from a constant offset per route between WSDOT's recorded mileposts and the located measures (for example, SR 410 is offset by 8.87 miles at culverts 13 miles apart). WSDOT's traffic data independently confirms it: its fields are named `BeginAccumulatedRouteMile` and `EndAccumulatedRouteMile`.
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
5. **Route Event Layer** to draw the events by route and milepost, and **Overlay Route Events** to attach each barrier to its 2023 AADT traffic section.

## What I caught along the way

- **Route IDs stored as numbers.** Importing the events CSV turned `'005'` into `5`, so only 110 of 351 events drew on the map (routes numbered 100 and up still matched). The tool reported 351 events with no error. I caught it by checking geometry, then stored route IDs as text: 351 of 351 placed.
- **A blank that wasn't blank.** Mainline routes' `RelRouteType` holds an invisible byte-order-mark character, so filtering on an empty value would have missed them. Filtering on Route ID length avoids it.
- **My own QC rule over-flagged.** The first version compared each record to its neighbors, so one outlier created a fake "break" next to it. The second version used a flagged outlier as a reference and flagged 18 good records. The final version walks each route using only clean records as the reference.
- **Ramp records get mainline traffic.** 4 of the top 10 traffic results are ramp or right-of-way records (two I-5 off-ramps, a northbound right-of-way site and one at S 288th St). Their mileposts were consistent, so QC didn't flag them, but the mainline AADT overstates the traffic over a ramp. Traffic figures for ramp and right-of-way records should be read as an upper bound.

## Outputs

| File | What it holds |
|---|---|
| `outputs/culvert_events_flagged.csv` | All 351 located barriers with route, measure, recorded milepost, offset and QC flag |
| `outputs/exceptions_for_review.csv` | The 15 records for a data steward to review, each with a reason |
| `outputs/culvert_aadt.csv` | Each barrier with its 2023 AADT and traffic class |
| `outputs/culverts_traffic_map.png` | Map of barriers by milepost over traffic volumes |
| `SOP.md` | Step-by-step procedure for repeating the analysis |
| `lrs_pipeline.py` | The full pipeline, safe to rerun |

## Data sources

- [WSDOT State Route LRS](https://data.wsdot.wa.gov/arcgis/rest/services/Shared/LRSData/FeatureServer/0)
- [WSDOT Fish Passage Inventory Barrier Status](https://data.wsdot.wa.gov/arcgis/rest/services/Shared/FishPassageData/FeatureServer/4)
- [WSDOT Traffic Sections, 2023 AADT](https://data.wsdot.wa.gov/arcgis/rest/services/Shared/TrafficData/FeatureServer/1)

## Tools

ArcGIS Pro (Locate Features Along Routes, Make Route Event Layer, Overlay Route Events), ArcPy, pandas, Python

## Related work

This project connects my [fish passage analysis](https://github.com/shaerlimtiaco/fish-passage) to my [EV charging gap analysis](https://github.com/shaerlimtiaco/wa-ev-charging-gaps). Next, I'll use the same routes and mileposts to rank where Washington's next EV fast chargers should go.

Portfolio: [shaerlimtiaco.github.io](https://shaerlimtiaco.github.io)
