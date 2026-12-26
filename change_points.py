"""Lesson 6: find WHERE each route changed between 2010 and today.

Idea: a spot on the ground doesn't move, but its true distance (ARM) can.
For each route that changed length, take points along WSDOT's 2010 route lines
(each carries its 2010 ARM) and find the nearest point on today's route. The difference "today's ARM minus
2010's ARM" is the SHIFT at that spot. Where the shift jumps, the road changed.
Spots with no nearby point today are stretches that were rebuilt or removed.

Then every culvert gets the shift at its location: culverts past a change
point have a different ARM today than they would have had in 2010.

Needs pandas and numpy. Run it in your wa-highway-lrs folder.
"""
import json
import math
import urllib.parse
import urllib.request

import numpy as np
import pandas as pd

OLD = "https://services.arcgis.com/IYrj3otxNjPsrTRD/ArcGIS/rest/services/WSDOTHistoricStateRouteData24K_2010/FeatureServer"
NOW_POINTS = "https://data.wsdot.wa.gov/arcgis/rest/services/Shared/AllStateRoutePoints/FeatureServer/0/query"
MATCH_M = 30     # meters; a 2010 point this close to today's route is the same spot
SHIFT = 0.02     # miles; route length changes smaller than this are rounding (Lesson 5)
MATERIAL = 0.05  # miles (about 260 ft); smaller shifts are re-measurement noise, not realignments
SMOOTH = 7       # points; a shift must hold across neighboring points to count
MIN_RUN = 3      # points; a "no longer on the route" stretch needs at least this many in a row


def get(url, **params):
    params["f"] = "json"
    data = urllib.parse.urlencode(params)
    with urllib.request.urlopen(url + "?" + data, timeout=180) as r:
        out = json.load(r)
    if "error" in out:
        raise RuntimeError(out["error"])
    return out


def page(url, **params):
    rows, offset = [], 0
    while True:
        out = get(url, resultOffset=offset, resultRecordCount=2000, **params)
        feats = out.get("features", [])
        rows += feats
        offset += len(feats)
        if not out.get("exceededTransferLimit") or not feats:
            return rows


def to_xy(lon, lat):
    """Longitude/latitude to meters on a flat local grid (accurate enough within a route)."""
    lat0 = math.radians(47.3)
    return np.asarray(lon) * 111_320 * math.cos(lat0), np.asarray(lat) * 110_540


# Routes that changed length (from Lesson 5)
lengths = pd.read_csv("outputs/route_length_by_version.csv", dtype={"route": str})
changed = lengths.loc[lengths["change_since_2010_mi"].abs() > SHIFT, "route"].tolist()
print("Routes that changed since 2010:", ", ".join(changed), "\n")

# 1. Find a 2010 route LINE layer that stores measures (M values) ------------------
# Every vertex of a measured line carries its ARM, so the 2010 lines give us
# "2010 ARM at this spot on the map" all along each route.
print("Layers in the 2010 LRS snapshot:")
choice = None
for lyr in get(OLD)["layers"]:
    meta = get(f"{OLD}/{lyr['id']}")
    names = {f["name"].lower(): f["name"] for f in meta.get("fields", [])}
    rid = next((names[n] for n in names if n in ("routeid", "route_id", "routeidentifier")), None)
    geom = meta.get("geometryType", "").replace("esriGeometry", "")
    print(f"  [{lyr['id']}] {lyr['name']} ({geom}, M values: {meta.get('hasM')}, route field: {rid})")
    if geom == "Polyline" and meta.get("hasM") and rid:
        score = 2 if "increas" in lyr["name"].lower() else 1
        if not choice or score > choice[0]:
            choice = (score, lyr["id"], rid)
if not choice:
    raise SystemExit("\nNo measured 2010 line layer with a route field - send this output to Claude.")
_, lid, rid_f = choice
print(f"Using 2010 layer [{lid}]\n")

# 2. Download the 2010 lines and today's route points for the changed routes -----
in_list = ",".join(f"'{r}'" for r in changed)
feats = page(f"{OLD}/{lid}/query", where=f"{rid_f} IN ({in_list})", outFields=rid_f,
             returnGeometry="true", returnM="true", outSR=4326)
rows = []
for f in feats:
    for path in f["geometry"].get("paths", []):
        last_m = None
        for v in path:
            if len(v) < 3 or v[2] is None:
                continue
            if last_m is None or abs(v[2] - last_m) >= 0.02:   # keep about one vertex per 0.02 mile
                rows.append({"rid": f["attributes"][rid_f], "arm_2010": v[2], "lon": v[0], "lat": v[1]})
                last_m = v[2]
old = pd.DataFrame(rows)
if old.empty:
    raise SystemExit("No measured 2010 vertices for these routes - send this output to Claude.")
now = page(NOW_POINTS, where=f"RouteID IN ({in_list}) AND Direction = 'i'",
           outFields="RouteID,ARM,Longitude,Latitude", returnGeometry="false")
now = pd.DataFrame([f["attributes"] for f in now]).rename(
    columns={"RouteID": "rid", "ARM": "arm_now", "Longitude": "lon", "Latitude": "lat"})
print(f"2010 measured vertices: {len(old):,} | today's route points: {len(now):,}\n")

# 3. Match each 2010 point to the nearest point on today's route ------------------
matched = []
for rid in changed:
    o, n = old[old.rid == rid].copy(), now[now.rid == rid]
    if o.empty or n.empty:
        continue
    ox, oy = to_xy(o.lon, o.lat)
    nx, ny = to_xy(n.lon.values, n.lat.values)
    for i, (x, y) in enumerate(zip(ox, oy)):
        d = np.hypot(nx - x, ny - y)
        j = int(d.argmin())
        matched.append({"rid": rid, "arm_2010": round(float(o.arm_2010.iloc[i]), 2),
                        "arm_now": round(float(n.arm_now.iloc[j]), 2), "dist_m": round(float(d[j]), 1)})
m = pd.DataFrame(matched).sort_values(["rid", "arm_2010"]).reset_index(drop=True)
m["on_route_today"] = m["dist_m"] <= MATCH_M
m["shift_mi"] = np.where(m["on_route_today"], (m["arm_now"] - m["arm_2010"]).round(2), np.nan)
m.to_csv("outputs/arm_shift_2010_to_now.csv", index=False)

# 4. Describe each route ----------------------------------------------------------
# Smooth the shift with a moving median so a single mis-snapped point can't fake a change,
# and group off-route points into runs of consecutive points.
m["shift_smooth"] = m.groupby("rid")["shift_mi"].transform(
    lambda x: x.rolling(SMOOTH, center=True, min_periods=1).median()).round(2)
changes = []
for rid, g in m.groupby("rid"):
    g = g.reset_index(drop=True)
    run = []
    for i, r in g.iterrows():
        if not r.on_route_today:
            run.append(r)
        if (r.on_route_today or i == len(g) - 1) and run:
            if len(run) >= MIN_RUN:
                changes.append({"route": rid, "kind": "2010 stretch not on today's route",
                                "arm_2010_from": run[0].arm_2010, "arm_2010_to": run[-1].arm_2010,
                                "shift_after_mi": None})
            run = []
    on = g[g.on_route_today]
    level, prev_arm = None, None
    for r in on.itertuples():
        if level is None:
            level = r.shift_smooth
        elif abs(r.shift_smooth - level) > MATERIAL:
            changes.append({"route": rid, "kind": "shift changes", "arm_2010_from": prev_arm,
                            "arm_2010_to": r.arm_2010, "shift_after_mi": r.shift_smooth})
            level = r.shift_smooth
        prev_arm = r.arm_2010
changes = pd.DataFrame(changes)
if len(changes):
    changes = changes.sort_values(["route", "arm_2010_from"])
changes.to_csv("outputs/route_change_points.csv", index=False)
m.to_csv("outputs/arm_shift_2010_to_now.csv", index=False)
print(f"Where each route changed (2010 ARM), counting shifts over {MATERIAL} mi that hold across {SMOOTH} points:")
print(changes.to_string(index=False) if len(changes) else "  no change points found", "\n")

# 5. Which culverts sit past a change point? --------------------------------------
c = pd.read_csv("outputs/culvert_events_srmp.csv", dtype={"rid": str})
c = c[c["rid"].isin(changed)].copy()
good = m[m.on_route_today]


def shift_at(rid, arm_now):
    g = good[good.rid == rid]
    if g.empty:
        return np.nan
    return g.iloc[(g.arm_now - arm_now).abs().argmin()]["shift_smooth"]


c["shift_since_2010_mi"] = [shift_at(r, a) for r, a in zip(c.rid, c.route_measure)]
c["arm_in_2010"] = (c["route_measure"] - c["shift_since_2010_mi"]).round(2)
c.to_csv("outputs/culverts_arm_2010_vs_now.csv", index=False)
moved = c[c["shift_since_2010_mi"].abs() > MATERIAL]
print(f"Culverts on changed routes: {len(c)} | whose ARM shifted more than {MATERIAL} mi since 2010: {len(moved)}")
print(moved.groupby("rid")["shift_since_2010_mi"].agg(["count", "min", "max"]).to_string() if len(moved) else "")
print("\nSaved: outputs/arm_shift_2010_to_now.csv, outputs/route_change_points.csv, outputs/culverts_arm_2010_vs_now.csv")
