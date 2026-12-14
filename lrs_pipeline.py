"""
Washington Highways by Milepost: linear referencing pipeline
------------------------------------------------------------
Locates WSDOT fish passage barriers in King and Pierce counties on WSDOT's
state route linear referencing system (LRS), runs QC on the results, and
overlays 2023 traffic volumes (AADT) by route and milepost.

Run in the ArcGIS Pro Python window or a Pro notebook (needs arcpy).
Every step creates what it uses, so the script is safe to rerun.

Author: Shae Limtiaco
"""
import os
import re

import arcpy
import pandas as pd

arcpy.env.overwriteOutput = True

PROJECT = r"C:\Users\Regression Room\wa-highway-lrs"
GDB = os.path.join(PROJECT, "lrs_data.gdb")
OUT = os.path.join(PROJECT, "outputs")
os.makedirs(OUT, exist_ok=True)

LRS_URL = "https://data.wsdot.wa.gov/arcgis/rest/services/Shared/LRSData/FeatureServer/0"
FISH_URL = "https://data.wsdot.wa.gov/arcgis/rest/services/Shared/FishPassageData/FeatureServer/4"
AADT_URL = "https://data.wsdot.wa.gov/arcgis/rest/services/Shared/TrafficData/FeatureServer/1"

SEARCH_RADIUS = "1000 Feet"   # wide search; the recorded route keeps it honest
TOL = 0.25                    # miles; offset change that counts as a real difference


def to_rid(road_name):
    """'SR 410 ' -> '410', 'I-90; EB' -> '090'. Route IDs are TEXT, never numbers."""
    m = re.search(r"(\d+)", road_name or "")
    return m.group(1).zfill(3) if m else None


# 1. Data ---------------------------------------------------------------------
if not arcpy.Exists(GDB):
    arcpy.management.CreateFileGDB(PROJECT, "lrs_data.gdb")

arcpy.conversion.ExportFeatures(LRS_URL, os.path.join(GDB, "sr_lrs"))
arcpy.management.MakeFeatureLayer(os.path.join(GDB, "sr_lrs"), "sr_mainline",
                                  "CHAR_LENGTH(RouteID) = 3")   # mainline IDs are 3 characters
print("Mainline routes:", arcpy.management.GetCount("sr_mainline")[0])

where = "Cnty_Name IN ('King', 'Pierce') AND Barrier_Status_Desc = 'Yes'"
arcpy.management.MakeFeatureLayer(FISH_URL, "fp_kp", where)
arcpy.conversion.ExportFeatures("fp_kp", os.path.join(GDB, "culverts"))
print("King + Pierce barriers:", arcpy.management.GetCount(os.path.join(GDB, "culverts"))[0])

# 2. Locate on the RECORDED route (attribute-constrained) ----------------------
arcpy.lr.LocateFeaturesAlongRoutes(
    in_features=os.path.join(GDB, "culverts"), in_routes="sr_mainline", route_id_field="RouteID",
    radius_or_tolerance=SEARCH_RADIUS, out_table=r"memory\ev_all",
    out_event_properties="RID POINT MEAS", route_locations="ALL",
    distance_field="DISTANCE", in_fields="FIELDS")

best = {}
for site, rn, mp, rid, meas, dist in arcpy.da.SearchCursor(
        r"memory\ev_all", ["Site_Num", "Road_Name", "MilePost_Meas", "RID", "MEAS", "DISTANCE"]):
    if to_rid(rn) != rid:
        continue
    if site not in best or abs(dist) < best[site]["distance_ft"]:
        best[site] = {"site_num": site, "road_name": (rn or "").strip(), "wsdot_srmp": round(mp, 2),
                      "rid": rid, "route_measure": round(meas, 2), "distance_ft": round(abs(dist), 1)}

all_sites = {s: rn for s, rn in arcpy.da.SearchCursor(os.path.join(GDB, "culverts"), ["Site_Num", "Road_Name"])}
not_located = pd.DataFrame([{"site_num": s, "road_name": rn} for s, rn in all_sites.items() if s not in best])
not_located.to_csv(os.path.join(OUT, "not_located.csv"), index=False)
print(f"Located on recorded route: {len(best)} of {len(all_sites)}")

df = pd.DataFrame(best.values())
df["srmp_minus_measure"] = (df.wsdot_srmp - df.route_measure).round(2)
df = df.sort_values(["rid", "route_measure"]).reset_index(drop=True)

# 3. QC: flag by the numbers, explain by the label -----------------------------
df["flag"], df["reason"] = "ok", ""
is_ramp = df.road_name.str.contains(r"ramp|Ext|ROW|Maint", case=False, na=False)

off = df.srmp_minus_measure
prev = df.groupby("rid")["srmp_minus_measure"].shift(1)
nxt = df.groupby("rid")["srmp_minus_measure"].shift(-1)
iso = ((off - prev).abs() > TOL) & (((off - nxt).abs() > TOL) | nxt.isna())
df.loc[iso, "flag"] = "review: isolated outlier"
df.loc[iso & is_ramp, "reason"] = "ramp/exit/ROW: milepost likely on a related roadway"
df.loc[iso & ~is_ramp, "reason"] = "small offset near cutoff: likely position noise"

# Walk each route using only clean records as the reference level
for rid, grp in df[df.flag == "ok"].groupby("rid"):
    idx = grp.index.tolist()
    ref, k = None, 0
    while k < len(idx):
        i = idx[k]
        o = df.at[i, "srmp_minus_measure"]
        if ref is None or abs(o - ref) <= TOL:
            ref = o if ref is None else ref
            k += 1
            continue
        run, returned = [i], False
        for m in idx[k + 1:k + 4]:
            if abs(df.at[m, "srmp_minus_measure"] - ref) <= TOL:
                returned = True
                break
            run.append(m)
        if returned:
            df.loc[run, ["flag", "reason"]] = ["review: outlier group",
                                               "offset dips and returns: check related roadway or position"]
            k += len(run)
        else:
            step = round(o - ref, 2)
            df.loc[i, ["flag", "reason"]] = ["milepost break starts here",
                                             "major break (1+ mi)" if abs(step) >= 1 else "minor break"]
            ref = o
            k += 1

df.to_csv(os.path.join(OUT, "culvert_events_flagged.csv"), index=False)
df[df.flag.str.startswith("review")].to_csv(os.path.join(OUT, "exceptions_for_review.csv"), index=False)
print(df.flag.value_counts().to_string())

# 4. Events table in the geodatabase, route ID as TEXT -------------------------
tbl = os.path.join(GDB, "culvert_events_tbl")
if arcpy.Exists(tbl):
    arcpy.management.Delete(tbl)
# Write straight from pandas with explicit TEXT types, so '005' never becomes 5
records = df.to_records(index=False, column_dtypes={
    "rid": "U3", "site_num": "U20", "road_name": "U60", "flag": "U40", "reason": "U80"})
arcpy.da.NumPyArrayToTable(records, tbl)

arcpy.lr.MakeRouteEventLayer("sr_mainline", "RouteID", tbl, "rid POINT route_measure", "culvert_ev_lyr")
arcpy.management.CopyFeatures("culvert_ev_lyr", os.path.join(GDB, "culverts_by_milepost"))
placed = sum(1 for (g,) in arcpy.da.SearchCursor(os.path.join(GDB, "culverts_by_milepost"), ["SHAPE@"])
             if g and g.firstPoint)
print(f"Placed on the map: {placed} of {len(df)}")

# 5. Traffic overlay (dynamic segmentation) ------------------------------------
arcpy.conversion.ExportTable(AADT_URL, os.path.join(GDB, "aadt_all"))
arcpy.management.MakeTableView(os.path.join(GDB, "aadt_all"), "aadt_main", "CHAR_LENGTH(RouteIdentifier) = 3")
arcpy.conversion.ExportTable("aadt_main", os.path.join(GDB, "aadt_sections"))

arcpy.lr.OverlayRouteEvents(
    tbl, "rid POINT route_measure",
    os.path.join(GDB, "aadt_sections"), "RouteIdentifier LINE BeginAccumulatedRouteMile EndAccumulatedRouteMile",
    "INTERSECT", os.path.join(GDB, "culvert_aadt"), "rid POINT meas")

arcpy.lr.MakeRouteEventLayer("sr_mainline", "RouteID", os.path.join(GDB, "aadt_sections"),
                             "RouteIdentifier LINE BeginAccumulatedRouteMile EndAccumulatedRouteMile", "aadt_lyr")
arcpy.management.CopyFeatures("aadt_lyr", os.path.join(GDB, "aadt_by_milepost"))

cols = ["site_num", "road_name", "rid", "meas", "AADT", "flag"]
res = pd.DataFrame(arcpy.da.TableToNumPyArray(os.path.join(GDB, "culvert_aadt"), cols, null_value=-1))
res = res.drop_duplicates("site_num")
res["traffic_class"] = pd.cut(res.AADT, bins=[0, 10_000, 40_000, 100_000, 10_000_000],
                              labels=["under 10k", "10k-40k", "40k-100k", "100k+"])
res.to_csv(os.path.join(OUT, "culvert_aadt.csv"), index=False)
print(res.traffic_class.value_counts().sort_index().to_string())
print("Done. Outputs in", OUT)
