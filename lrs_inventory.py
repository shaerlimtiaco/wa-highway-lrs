"""Lesson 1: take inventory of WSDOT's linear referencing services.

Lists every layer in the LRS, traffic and fish passage services, with each
layer's geometry type, whether it stores measures (M values), and its fields.
Looks for the clues an LRS analyst checks first: measure fields (ARM, SRMP),
milepost equations (back/ahead), and dates (route versions over time).

Needs only the Python standard library. Writes lrs_inventory.txt next to it.
"""
import json
import urllib.request

SERVICES = [
    "https://data.wsdot.wa.gov/arcgis/rest/services/Shared/LRSData/FeatureServer",
    "https://data.wsdot.wa.gov/arcgis/rest/services/Shared/TrafficData/FeatureServer",
]
CLUES = ("arm", "srmp", "mile", "meas", "back", "ahead", "date", "from", "to_", "begin", "end", "route", "rid")


def get(url):
    with urllib.request.urlopen(url + "?f=json", timeout=60) as r:
        return json.load(r)


lines = []
for svc in SERVICES:
    info = get(svc)
    lines.append(f"\n=== {svc.split('/services/')[1]} ===")
    for lyr in info.get("layers", []) + info.get("tables", []):
        meta = get(f"{svc}/{lyr['id']}")
        geom = meta.get("geometryType", "table").replace("esriGeometry", "")
        lines.append(f"\n[{lyr['id']}] {meta.get('name')}  ({geom}, has M values: {meta.get('hasM', False)})")
        for f in meta.get("fields", []):
            name = f["name"]
            mark = "  <-- " if any(c in name.lower() for c in CLUES) else "      "
            lines.append(f"{mark}{name}  ({f['type'].replace('esriFieldType', '')})  {f.get('alias', '')}")

text = "\n".join(lines)
print(text)
with open("lrs_inventory.txt", "w", encoding="utf-8") as fh:
    fh.write(text)
print("\nSaved to lrs_inventory.txt")
