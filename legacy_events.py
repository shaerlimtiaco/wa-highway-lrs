"""LRS migration, step 2: build the LEGACY event table on the 2010 route system.

WSDOT only publishes current traffic data, so there is no real legacy event
table to download. We build one the way an agency's old records were made:
by locating each event on the OLD route lines.

  Events:     salmon-blocking culverts from my fish-passage project (GPS location
              plus today's ARM, located on today's route system).
  Old system: WSDOT's 2010 route lines, which carry a 2010 ARM at every vertex.

For each culvert we find the nearest point on its route's 2010 line and read the
2010 ARM there (interpolating between vertices). That ARM comes from the map,
NOT from today's ARM, so migrating it later is a real test.

Built-in check: on routes that did not change since 2010, the 2010 ARM and
today's ARM should agree to within a few hundredths of a mile.

Needs pandas, numpy and requests. Run it in your wa-highway-lrs folder.
"""
import math

import numpy as np
import pandas as pd
import requests

OLD = ("https://services.arcgis.com/IYrj3otxNjPsrTRD/ArcGIS/rest/services/"
       "WSDOTHistoricStateRouteData24K_2010/FeatureServer")
BARRIERS = ("https://raw.githubusercontent.com/shaerlimtiaco/fish-passage/main/"
            "fish_passage_barriers_located.geojson")
ON_ROUTE_M = 150     # farther than this from the 2010 line = not on the 2010 route at all
# Culvert GPS points often sit at an inlet or outlet, off the centerline, and the 2010
# lines are 1:24,000 data, so distances of 50-100 m are normal. A realignment shows up
# as a culvert much farther from the 2010 line than from today's line:
MOVED_M = 50         # 2010 distance minus today's distance above this = "road moved here"
SAME_ARM_MI = 0.03   # unchanged routes should agree within this


def get(url, **params):
    params["f"] = "json"
    out = requests.get(url, params=params, timeout=180).json()
    if "error" in out:
        raise SystemExit(f"Service error at {url}: {out['error']}")
    return out


def page(url, **params):
    rows, offset = [], 0
    while True:
        out = get(url, resultOffset=offset, resultRecordCount=1000, **params)
        feats = out.get("features", [])
        rows += feats
        offset += len(feats)
        if not out.get("exceededTransferLimit") or not feats:
            return rows


def to_xy(lon, lat, lat0=47.3):
    """Longitude/latitude to meters on a flat local grid (fine within the Puget Sound region)."""
    c = math.cos(math.radians(lat0))
    return np.asarray(lon, float) * 111_320 * c, np.asarray(lat, float) * 110_540


def segments_from_paths(paths):
    """Turn measured paths [[x, y, m], ...] into segment arrays (start, end, m at each end)."""
    ax, ay, am, bx, by, bm = [], [], [], [], [], []
    for path in paths:
        pts = [v for v in path if len(v) >= 3 and v[2] is not None]
        for p, q in zip(pts[:-1], pts[1:]):
            ax.append(p[0]); ay.append(p[1]); am.append(p[2])
            bx.append(q[0]); by.append(q[1]); bm.append(q[2])
    return tuple(np.asarray(v, float) for v in (ax, ay, am, bx, by, bm))


def locate_on_measured_line(px, py, segs):
    """Nearest point on a measured line: returns (measure there, distance in the same units).

    For each segment A->B, the closest point is A + t(B - A) with t clamped to 0..1.
    The measure is interpolated the same way: mA + t(mB - mA).
    """
    ax, ay, am, bx, by, bm = segs
    if len(ax) == 0:
        return np.nan, np.inf
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    t = np.where(length2 > 0, ((px - ax) * dx + (py - ay) * dy) / np.where(length2 > 0, length2, 1), 0)
    t = np.clip(t, 0, 1)
    cx, cy = ax + t * dx, ay + t * dy
    d = np.hypot(px - cx, py - cy)
    i = int(np.argmin(d))
    return float(am[i] + t[i] * (bm[i] - am[i])), float(d[i])


def find_measured_layer():
    for lyr in get(OLD)["layers"]:
        meta = get(f"{OLD}/{lyr['id']}")
        names = {f["name"].lower(): f["name"] for f in meta.get("fields", [])}
        rid = next((names[n] for n in names if n in ("routeid", "route_id", "routeidentifier")), None)
        if meta.get("geometryType") == "esriGeometryPolyline" and meta.get("hasM") and rid \
                and "increas" in lyr["name"].lower():
            return lyr["id"], rid
    raise SystemExit("No measured 'Increasing' 2010 line layer found; send this output to Claude.")


def main():
    feats = requests.get(BARRIERS, timeout=120).json()["features"]
    c = pd.DataFrame([f["properties"] for f in feats])
    c = c.rename(columns={"Site_Num": "site_num", "sr": "rid", "arm": "arm_today", "dist_ft": "dist_today_ft",
                          "LatWGS84_Meas": "lat", "LongWGS84_Meas": "lon"})
    c = c.dropna(subset=["rid", "lat", "lon"])
    c["rid"] = c["rid"].astype(str).str.zfill(3)
    c["dist_to_today_route_m"] = (c["dist_today_ft"] * 0.3048).round(1)
    c = c[["site_num", "rid", "arm_today", "dist_to_today_route_m", "lat", "lon"]].reset_index(drop=True)

    lengths = pd.read_csv("outputs/route_length_by_version.csv", dtype={"route": str})
    changed = set(lengths.loc[lengths["change_since_2010_mi"].abs() > 0.02, "route"])

    lid, rid_f = find_measured_layer()
    routes = sorted(c["rid"].unique())
    print(f"Culverts with a location: {len(c)} on {len(routes)} routes | 2010 layer [{lid}]")
    segs = {}
    for r in routes:
        fs = page(f"{OLD}/{lid}/query", where=f"{rid_f}='{r}'", outFields=rid_f,
                  returnGeometry="true", returnM="true", outSR=4326)
        paths = []
        for f in fs:
            for path in f["geometry"].get("paths", []):
                xs, ys = to_xy([v[0] for v in path], [v[1] for v in path])
                paths.append([[x, y, v[2] if len(v) > 2 else None] for x, y, v in zip(xs, ys, path)])
        segs[r] = segments_from_paths(paths)
        print(f"  route {r}: {len(segs[r][0]):,} measured 2010 segments", end="\r")
    print()

    arm_2010, dist = [], []
    for row in c.itertuples():
        px, py = to_xy(row.lon, row.lat)
        m, d = locate_on_measured_line(float(px), float(py), segs.get(row.rid, (np.array([]),) * 6))
        arm_2010.append(round(m, 3) if d <= ON_ROUTE_M else np.nan)
        dist.append(round(d, 1) if np.isfinite(d) else np.nan)
    c["arm_2010"] = arm_2010
    c["dist_to_2010_route_m"] = dist
    c["route_changed_since_2010"] = c["rid"].isin(changed)
    c["arm_diff"] = (c["arm_today"] - c["arm_2010"]).round(3)
    c["legacy_status"] = np.select(
        [c["arm_2010"].isna(),
         (c["dist_to_2010_route_m"] - c["dist_to_today_route_m"]) > MOVED_M],
        ["not on a 2010 route", "road moved here"], default="located")

    legacy = c[["site_num", "rid", "arm_2010", "dist_to_2010_route_m", "legacy_status", "lat", "lon"]]
    legacy.to_csv("outputs/legacy_culvert_events_2010.csv", index=False)
    c.to_csv("outputs/legacy_build_check.csv", index=False)

    print("Legacy status:")
    print(c["legacy_status"].value_counts().to_string())
    print(f"Distance to the line, median / 95th percentile: 2010 {c['dist_to_2010_route_m'].median():.1f} / "
          f"{c['dist_to_2010_route_m'].quantile(0.95):.1f} m | today {c['dist_to_today_route_m'].median():.1f} / "
          f"{c['dist_to_today_route_m'].quantile(0.95):.1f} m")
    flagged = c[c["legacy_status"] != "located"]
    if len(flagged):
        print(flagged[["site_num", "rid", "arm_today", "dist_to_today_route_m", "dist_to_2010_route_m",
                       "legacy_status"]].to_string(index=False))
    print()

    same = c[~c["route_changed_since_2010"] & (c["legacy_status"] == "located") & c["arm_today"].notna()]
    ok = (same["arm_diff"].abs() <= SAME_ARM_MI).mean()
    print(f"CHECK on routes that did NOT change since 2010 ({len(same)} culverts):")
    print(f"  2010 ARM within {SAME_ARM_MI} mi of today's ARM: {ok:.1%} | "
          f"median difference {same['arm_diff'].abs().median():.3f} mi")
    worst = same.reindex(same["arm_diff"].abs().sort_values(ascending=False).index).head(5)
    print(worst[["site_num", "rid", "arm_today", "arm_2010", "arm_diff", "dist_to_2010_route_m"]].to_string(index=False))

    moved = c[c["route_changed_since_2010"] & (c["legacy_status"] == "located")]
    print(f"\nOn routes that DID change ({len(moved)} culverts), today minus 2010 ARM by route:")
    if len(moved):
        print(moved.groupby("rid")["arm_diff"].agg(["count", "min", "median", "max"]).round(3).to_string())
    print("\nSaved: outputs/legacy_culvert_events_2010.csv (the legacy table), outputs/legacy_build_check.csv")


if __name__ == "__main__":
    main()
