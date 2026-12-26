"""Lesson 5: how highway measures change between LRS versions.

WSDOT publishes a yearly snapshot of its linear referencing system (LRS).
When a highway is realigned (straightened, rerouted), the true distance (ARM)
after that point changes, while the milepost signs (SRMP) mostly don't.

This script compares the length of each of your 31 routes in three versions:
2010, 2022 and today. A route whose length changed was realigned somewhere,
and any location recorded by ARM in an old version can now point to the wrong spot.

Needs only pandas. Run it in your wa-highway-lrs folder.
"""
import json
import urllib.parse
import urllib.request

import pandas as pd

VERSIONS = {
    "2010": "https://services.arcgis.com/IYrj3otxNjPsrTRD/ArcGIS/rest/services/WSDOTHistoricStateRouteData24K_2010/FeatureServer",
    "2022": "https://services.arcgis.com/IYrj3otxNjPsrTRD/ArcGIS/rest/services/WSDOTHistoricStateRouteData24K_2022/FeatureServer",
    "current": "https://data.wsdot.wa.gov/arcgis/rest/services/Shared/LRSData/FeatureServer",
}
CHANGE = 0.02  # miles; smaller length differences are rounding


def get(url, **params):
    params["f"] = "json"
    with urllib.request.urlopen(url + "?" + urllib.parse.urlencode(params), timeout=120) as r:
        data = json.load(r)
    if "error" in data:
        raise RuntimeError(data["error"])
    return data


def find_lines_layer(svc):
    """Find the layer that stores begin/end ARM for each route piece, and its field names."""
    for lyr in get(svc).get("layers", []):
        fields = {f["name"].lower(): f["name"] for f in get(f"{svc}/{lyr['id']}").get("fields", [])}
        rid = fields.get("routeid") or fields.get("route_id") or fields.get("routeidentifier")
        earm = fields.get("earm") or fields.get("endaccumulatedroutemile")
        if rid and earm:
            return lyr["id"], lyr["name"], rid, earm
    return None


culverts = pd.read_csv("outputs/culvert_events_srmp.csv", dtype={"rid": str})
routes = sorted(culverts["rid"].unique())
in_list = ",".join(f"'{r}'" for r in routes)

lengths = {}
for version, svc in VERSIONS.items():
    found = find_lines_layer(svc)
    if not found:
        print(f"{version}: no layer with route ID and end ARM fields; layers are:")
        for lyr in get(svc).get("layers", []):
            print("   ", lyr["id"], lyr["name"])
        continue
    lid, lname, rid_f, earm_f = found
    stats = json.dumps([{"statisticType": "max", "onStatisticField": earm_f, "outStatisticFieldName": "route_end"}])
    data = get(f"{svc}/{lid}/query", where=f"{rid_f} IN ({in_list})", outStatistics=stats,
               groupByFieldsForStatistics=rid_f, returnGeometry="false")
    lengths[version] = {f["attributes"][rid_f]: f["attributes"]["route_end"] for f in data["features"]}
    print(f"{version}: layer [{lid}] {lname} | {len(lengths[version])} of {len(routes)} routes found")

table = pd.DataFrame(lengths).reindex(routes).round(2)
table.index.name = "route"
if {"2010", "current"} <= set(table.columns):
    table["change_since_2010_mi"] = (table["current"] - table["2010"]).round(2)
if {"2022", "current"} <= set(table.columns):
    table["change_since_2022_mi"] = (table["current"] - table["2022"]).round(2)
table.to_csv("outputs/route_length_by_version.csv")

print("\nRoute length (miles of ARM) in each LRS version:")
print(table.to_string())
if "change_since_2010_mi" in table:
    changed = table[table["change_since_2010_mi"].abs() > CHANGE]
    print(f"\nRoutes whose length changed since 2010: {len(changed)} of {len(table)}")
    if len(changed):
        affected = culverts[culverts["rid"].isin(changed.index)]
        print(f"Culverts on those routes: {len(affected)} of {len(culverts)}")
print("\nSaved: outputs/route_length_by_version.csv")
