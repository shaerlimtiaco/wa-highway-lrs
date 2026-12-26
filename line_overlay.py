"""Lesson 4: overlay two kinds of line events (dynamic segmentation).

Speed limits and traffic volumes are both stored as stretches of highway:
a route, a begin mile and an end mile (ARM). This script:
1. Downloads both for your 31 routes.
2. Checks each layer for gaps and overlaps (a steward's first QA step).
3. Overlays them: cuts the highway wherever EITHER layer changes, so every
   new segment has one speed limit AND one traffic volume.
4. Gives each fish passage barrier its segment's speed limit and traffic.

Run it in your wa-highway-lrs folder. Needs pandas (already in base).
"""
import json
import urllib.parse
import urllib.request

import pandas as pd

from lrs_tools import gaps_and_overlaps, overlay

SPEED_URL = "https://data.wsdot.wa.gov/arcgis/rest/services/Shared/RoadwayCharacteristicData/FeatureServer/4/query"
TRAFFIC_URL = "https://data.wsdot.wa.gov/arcgis/rest/services/Shared/TrafficData/FeatureServer/1/query"
GAP = 0.015  # miles; 0.01-mile seams are 2-decimal rounding, not real gaps or overlaps


def download(url, where, fields):
    rows, offset = [], 0
    while True:
        params = {"where": where, "outFields": fields, "returnGeometry": "false", "f": "json",
                  "resultOffset": offset, "resultRecordCount": 1000, "orderByFields": "OBJECTID"}
        with urllib.request.urlopen(url + "?" + urllib.parse.urlencode(params), timeout=120) as r:
            data = json.load(r)
        if "error" in data:
            raise RuntimeError(data["error"])
        batch = [f["attributes"] for f in data["features"]]
        rows += batch
        offset += len(batch)
        if not data.get("exceededTransferLimit") or not batch:
            return pd.DataFrame(rows)


culverts = pd.read_csv("outputs/culvert_events_srmp.csv", dtype={"rid": str})
routes = sorted(culverts["rid"].unique())
in_list = ",".join(f"'{r}'" for r in routes)
where = f"RouteIdentifier IN ({in_list})"

# Speed limits add a direction letter: '005i' (increasing) and '005d' (decreasing).
# ARM counts up in the increasing direction, so use 'i' and strip the letter to match '005'.
speed_where = "RouteIdentifier IN (" + ",".join(f"'{r}i'" for r in routes) + ")"
speed = download(SPEED_URL, speed_where, "RouteIdentifier,BeginAccumulatedRouteMile,EndAccumulatedRouteMile,SpeedLimit,"
                 "BeginStateRouteMilepost,BeginAheadBackIndicator")
if not speed.empty:
    speed["RouteIdentifier"] = speed["RouteIdentifier"].str[:-1]
    speed.to_csv("outputs/speed_limits_raw.csv", index=False)  # keeps WSDOT's own SRMP for a later cross-check
traffic = download(TRAFFIC_URL, where, "RouteIdentifier,BeginAccumulatedRouteMile,EndAccumulatedRouteMile,AADT,ReportingYear")
for name, url, df in (("Speed limits", SPEED_URL, speed), ("Traffic", TRAFFIC_URL, traffic)):
    if df.empty:
        params = {"where": "1=1", "outFields": "*", "returnGeometry": "false", "f": "json", "resultRecordCount": 15}
        with urllib.request.urlopen(url + "?" + urllib.parse.urlencode(params), timeout=120) as r:
            sample = [f["attributes"] for f in json.load(r)["features"]]
        print(f"{name}: no rows matched your route IDs. Here are 15 sample records from the service:\n")
        print(pd.DataFrame(sample).to_string())
        raise SystemExit("\nSend this output to Claude so the route IDs can be matched.")
year = int(traffic["ReportingYear"].max())
traffic = traffic[traffic["ReportingYear"] == year]

cols = {"RouteIdentifier": "rid", "BeginAccumulatedRouteMile": "begin", "EndAccumulatedRouteMile": "end"}
speed = speed.rename(columns=cols).rename(columns={"SpeedLimit": "speed_mph"})
traffic = traffic.rename(columns=cols).rename(columns={"AADT": "aadt"})
for df in (speed, traffic):
    df[["begin", "end"]] = df[["begin", "end"]].round(3)
print(f"Speed limit segments: {len(speed):,} | Traffic sections ({year}): {len(traffic):,}\n")


# 1. QA: gaps and overlaps within each layer -----------------------------------
issues = pd.DataFrame(gaps_and_overlaps(speed, "speed limits", GAP) + gaps_and_overlaps(traffic, "traffic", GAP))
if issues.empty:
    issues = pd.DataFrame(columns=["layer", "rid", "type", "from", "to"])
issues["miles"] = (issues["to"] - issues["from"]).round(3)
issues.to_csv("outputs/line_event_qa.csv", index=False)
print("QA - gaps and overlaps inside each layer:")
print(issues.groupby(["layer", "type"])["miles"].agg(["count", "sum"]).round(2).to_string() if len(issues) else "  none", "\n")


# 2. Overlay: cut wherever either layer changes ---------------------------------
seg = overlay(speed, traffic, routes, GAP)
seg.to_csv("outputs/speed_traffic_segments.csv", index=False)

print(f"Overlay: {len(seg):,} combined segments covering {seg['miles'].sum():,.1f} miles")
print(f"  (inputs: speed limits {(speed['end'] - speed['begin']).sum():,.1f} mi, "
      f"traffic {(traffic['end'] - traffic['begin']).sum():,.1f} mi)\n")
seg["traffic_class"] = pd.cut(seg["aadt"], [0, 10_000, 40_000, 100_000, 10**7],
                              labels=["under 10k", "10k-40k", "40k-100k", "100k+"], right=False)
print("Miles of highway by speed limit and daily traffic:")
print(seg.pivot_table(index="speed_mph", columns="traffic_class", values="miles", aggfunc="sum",
                      observed=False, fill_value=0).round(1).to_string(), "\n")


# 3. Each barrier gets its segment's speed limit and traffic ---------------------
def lookup(rid, arm):
    hit = seg[(seg.rid == rid) & (seg.begin <= arm) & (seg.end > arm)]
    return (hit.iloc[0]["speed_mph"], hit.iloc[0]["aadt"]) if len(hit) else (None, None)


culverts[["speed_mph", "aadt"]] = [lookup(r, m) for r, m in zip(culverts.rid, culverts.route_measure)]
culverts.to_csv("outputs/culverts_speed_traffic.csv", index=False)
found = culverts["speed_mph"].notna().sum()
print(f"Barriers with both a speed limit and traffic volume: {found} of {len(culverts)}")
busy_fast = culverts[(culverts["aadt"] >= 100_000) & (culverts["speed_mph"] >= 60)]
print(f"Barriers under highways with 100,000+ vehicles a day at 60+ mph: {len(busy_fast)}")
print("\nSaved: outputs/speed_traffic_segments.csv, outputs/culverts_speed_traffic.csv, outputs/line_event_qa.csv")
