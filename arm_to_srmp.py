"""Lesson 2: convert true distance (ARM) to sign mileposts (SRMP).

1. Downloads WSDOT's "All State Route Points" for the routes in your culvert
   results. Each point carries both numbers: ARM and SRMP.
2. Finds the milepost equations: places where the sign numbers jump.
3. Converts every culvert's ARM to SRMP.
4. Checks the conversion against the milepost WSDOT recorded for each culvert.

Run it in your wa-highway-lrs folder. Needs pandas (already in base).
"""
import json
import urllib.parse
import urllib.request

import pandas as pd

POINTS_URL = "https://data.wsdot.wa.gov/arcgis/rest/services/Shared/AllStateRoutePoints/FeatureServer/0/query"
JUMP = 0.015   # miles; bigger than 2-decimal rounding noise (0.01), smaller than real jumps
MATCH = 0.05   # miles; converted SRMP within this of WSDOT's counts as a match


def query(where, offset=0):
    params = {"where": where, "outFields": "RouteID,ARM,SRMP,Direction", "returnGeometry": "false",
              "orderByFields": "ARM", "resultOffset": offset, "resultRecordCount": 2000, "f": "json"}
    with urllib.request.urlopen(POINTS_URL + "?" + urllib.parse.urlencode(params), timeout=120) as r:
        data = json.load(r)
    if "error" in data:
        raise RuntimeError(data["error"])
    return [f["attributes"] for f in data["features"]], data.get("exceededTransferLimit", False)


def download(route):
    rows, offset = [], 0
    while True:
        batch, more = query(f"RouteID = '{route}'", offset)
        rows += batch
        offset += len(batch)
        if not more or not batch:
            return rows


# Route IDs must stay TEXT ('005', not 5) - the bug you caught in the first version
culverts = pd.read_csv("outputs/culvert_events_flagged.csv", dtype={"route_id": str})
culverts = culverts.rename(columns={"route_id": "rid"})
routes = sorted(culverts["rid"].unique())
print(f"{len(culverts)} culverts on {len(routes)} routes: {', '.join(routes)}\n")

points = pd.DataFrame([row for r in routes for row in download(r)])
if points.empty:
    sample, _ = query("1=1")
    print("No points matched. Example RouteID values in the service:", sorted({s["RouteID"] for s in sample[:200]}))
    raise SystemExit
print("Directions found:", points["Direction"].value_counts().to_dict())
inc = points["Direction"].str.lower().str.startswith("i")
if inc.any():
    points = points[inc]   # increasing direction: the one the measures count up
points = points.sort_values(["RouteID", "ARM"]).drop_duplicates(["RouteID", "ARM"]).reset_index(drop=True)
print(f"Downloaded {len(points):,} route points\n")

# Milepost equations: SRMP moves differently from ARM between two neighboring points
jumps = []
for rid, g in points.groupby("RouteID"):
    g = g.reset_index(drop=True)
    for i in range(1, len(g)):
        d_arm = g.ARM[i] - g.ARM[i - 1]
        d_srmp = g.SRMP[i] - g.SRMP[i - 1]
        if abs(d_srmp - d_arm) > JUMP:
            jumps.append({"route": rid, "arm": round(g.ARM[i], 2), "srmp_back": round(g.SRMP[i - 1] + d_arm, 2),
                          "srmp_ahead": round(g.SRMP[i], 2), "jump_mi": round(d_srmp - d_arm, 2)})
jumps = pd.DataFrame(jumps)
jumps.to_csv("outputs/milepost_equations.csv", index=False)
print(f"Milepost equations found: {len(jumps)} (saved to outputs/milepost_equations.csv)")
print(jumps.head(10).to_string(index=False), "\n")


def to_srmp(rid, arm):
    """SRMP at a given ARM: start from the last route point at or before it, add the extra distance."""
    g = points[(points.RouteID == rid) & (points.ARM <= arm)]
    if g.empty:
        return None
    last = g.iloc[-1]
    return round(last.SRMP + (arm - last.ARM), 2)


culverts["converted_srmp"] = [to_srmp(r, m) for r, m in zip(culverts.rid, culverts.route_measure)]
culverts["srmp_error_mi"] = (culverts.converted_srmp - culverts.wsdot_srmp).round(2)
culverts.to_csv("outputs/culvert_events_srmp.csv", index=False)

ok = culverts.srmp_error_mi.abs() <= MATCH
print(f"Converted SRMP matches WSDOT's recorded milepost (within {MATCH} mi): {ok.sum()} of {len(culverts)} ({ok.mean():.1%})")
print("\nMatch rate by QC flag from your first analysis:")
print(culverts.assign(match=ok).groupby("flag")["match"].agg(["sum", "count"]).to_string())
print("\nLargest differences:")
cols = ["rid", "road_name", "route_measure", "converted_srmp", "wsdot_srmp", "srmp_error_mi", "flag"]
print(culverts.loc[~ok, cols].reindex(culverts.loc[~ok, "srmp_error_mi"].abs().sort_values(ascending=False).index).head(12).to_string(index=False))
print("\nSaved: outputs/culvert_events_srmp.csv")
