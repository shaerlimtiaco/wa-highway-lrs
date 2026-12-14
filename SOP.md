# SOP: Locating Point Features on the WSDOT State Route LRS and Overlaying Traffic

**Purpose:** place point features (here, fish passage barriers) on WSDOT state routes by route and milepost, review the results for data quality, and attach traffic volumes using dynamic segmentation.
**Software:** ArcGIS Pro 3.x (Basic license is sufficient), Python with ArcPy and pandas.
**Script:** `lrs_pipeline.py` runs steps 2 through 7 end to end.
**Author:** Shae Limtiaco · **Last updated:** December 2026

## 1. Set up the project
1. Create an ArcGIS Pro project from the **Map** template.
2. In Catalog, create a file geodatabase **in the project folder** (not in the `Index` system folder) and right-click it under *Databases* → **Make Default**.
3. Confirm the path in the layer's **Properties → Source** before building on any data.

## 2. Load the routes and confirm measures
1. Add the WSDOT State Route LRS service and export it to the project geodatabase.
2. Check **Properties → Source → Geometry → Coordinates have M values = Yes**. Without M values, build them first with **Create Routes**.
3. Filter to mainline routes: `CHAR_LENGTH(RouteID) = 3`. Do not filter on `RelRouteType` being empty, because mainline values contain a hidden character.

## 3. Load the point features
1. Inspect value spellings before filtering (for example, county names and barrier status codes).
2. Export the filtered features to the geodatabase and record the count and date. The source inventory changes over time.

## 4. Locate features along routes
1. Run **Locate Features Along Routes** with a 1,000 ft search radius and **route locations = ALL**, keeping the distance field.
2. Keep only matches where the located route equals the feature's recorded route (attribute-constrained locate). If more than one match remains, keep the closest.
3. List features that could not be placed on their recorded route, with a reason for each.

## 5. QC review
1. For each located feature, compute *recorded milepost minus located measure*.
2. Along each route, sorted by measure:
   - **Isolated outlier:** differs by more than 0.25 mi from both neighbors.
   - **Outlier group:** shifts and returns to the previous level within 3 records.
   - **Milepost break:** shifts and stays shifted. Use only clean records as the reference level.
3. Explain each flag using the descriptive road name (ramp, exit, right-of-way). Never flag on the label alone.
4. Save the review list for the data steward.

## 6. Build event layers
1. Store Route IDs as **text** (for example `'005'`, not `5`). Confirm the field type before building events.
2. Run **Make Route Event Layer** (point events) and copy it to a feature class.
3. **Verify:** count features with non-empty geometry. It must equal the number of events.

## 7. Overlay traffic
1. Export WSDOT Traffic Sections (AADT) as a table and filter to mainline routes.
2. Run **Overlay Route Events**: point events × line events (`BeginAccumulatedRouteMile`, `EndAccumulatedRouteMile`), overlay type **INTERSECT**.
3. Treat traffic figures for ramp and right-of-way records as an upper bound.

## Checks before publishing
- [ ] Counts recorded at each step (input, located, not located, placed)
- [ ] Route ID fields are text
- [ ] Geometry count equals event count
- [ ] Review list saved with reasons
- [ ] Measures identified as ARM or SRMP and stated in the write-up
