"""LRS migration, step 1: is there real legacy event data to migrate?

A migration moves events (traffic sections, speed limits, culverts...) that
were measured on an OLD version of the route system onto the NEW one. To
practice that honestly we need events that really were measured on older
mileposts. WSDOT's traffic layers carry a reporting year and an LRS date, so
older years may still sit on older mileposts. This script only looks:

  1. Which reporting years each traffic layer holds, and how many records.
  2. The LRS date (which version of the route system) each year was measured on.
  3. Any date or year fields in the speed limit layer.

Nothing is saved. Run it in your wa-highway-lrs folder.
"""
from datetime import datetime, timezone

import requests

BASE = "https://data.wsdot.wa.gov/arcgis/rest/services/Shared/"
LAYERS = {
    "Traffic Sections (AADT lines)": BASE + "TrafficData/FeatureServer/1",
    "Traffic Counts (points)": BASE + "TrafficData/FeatureServer/0",
}
SPEED = BASE + "RoadwayCharacteristicData/FeatureServer/4"


def get(url, **params):
    params.setdefault("f", "json")
    data = requests.get(url, params=params, timeout=120).json()
    if "error" in data:
        raise SystemExit(f"WSDOT error at {url}: {data['error']}")
    return data


def as_date(ms):
    if ms is None:
        return "none"
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")


for name, url in LAYERS.items():
    fields = {f["name"] for f in get(url).get("fields", [])}
    print(f"== {name} ==")
    if "ReportingYear" not in fields:
        print("   no ReportingYear field; fields:", sorted(fields))
        continue
    stats = [
        {"statisticType": "count", "onStatisticField": "OBJECTID", "outStatisticFieldName": "records"},
    ]
    if "LRSDate" in fields:
        stats += [
            {"statisticType": "min", "onStatisticField": "LRSDate", "outStatisticFieldName": "lrs_min"},
            {"statisticType": "max", "onStatisticField": "LRSDate", "outStatisticFieldName": "lrs_max"},
        ]
    import json
    rows = get(url + "/query", where="1=1", groupByFieldsForStatistics="ReportingYear",
               outStatistics=json.dumps(stats), orderByFields="ReportingYear")
    print(f"   {'year':>6} {'records':>8}   LRS date (route system version)")
    for f in rows.get("features", []):
        a = f["attributes"]
        lrs = ""
        if "lrs_min" in a:
            lo, hi = as_date(a["lrs_min"]), as_date(a["lrs_max"])
            lrs = lo if lo == hi else f"{lo} to {hi}"
        print(f"   {a['ReportingYear']:>6} {a['records']:>8}   {lrs}")
    print()

print("== Speed limits: date or year fields ==")
for f in get(SPEED).get("fields", []):
    text = (f["name"] + " " + (f.get("alias") or "")).lower()
    if any(w in text for w in ("date", "year", "lrs", "effective")):
        print(f"   {f['name']:<40} {f.get('alias', ''):<40} {f['type'].replace('esriFieldType', '')}")
