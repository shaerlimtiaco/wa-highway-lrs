"""LRS migration, step 3: move the legacy events onto today's route system and prove it.

Input: the legacy table from step 2 (route + 2010 ARM for each culvert). A real
migration only has route + old milepost, so we use ONLY those to migrate, two
independent ways:

  A. Measure translation: add the 2010-to-today shift at that milepost, read from
     a calibration table built for EVERY route (2010 line vertices matched to
     today's route points) and interpolated between the calibration points on
     either side. (Version 1 used change_points.py's table, which only covered
     routes whose length changed and needed a point within 0.1 mile; that missed
     shifts inside routes whose total length stayed the same.)
  B. Geometry: find the spot at that 2010 milepost ON the 2010 route line, then
     the nearest point on TODAY's route, and read today's ARM there.

Reconciliation: compare both with the culvert's true ARM today (located directly
on today's route in my fish-passage project), and put every legacy event in
exactly one group, so the report shows nothing was lost:

  unchanged            old and new mileposts agree; nothing to migrate
  shifted, migrated    milepost changed, and both methods got today's ARM
  one method right     only one method matched; review
  source location differs  both methods agree with each other but not with today's
                       ARM: the migration is consistent, so look at where the
                       legacy event itself was recorded
  methods disagree     neither matched and they don't agree; review
  retired              the 2010 spot is no longer on today's route
  not migrated         no 2010 milepost to start from (from step 2)

Needs pandas, numpy and requests. Run it in your wa-highway-lrs folder after
legacy_events.py.
"""
import json
import os

import numpy as np
import pandas as pd
import requests

from legacy_events import OLD, find_measured_layer, page, segments_from_paths, to_xy

ROUTE_POINTS = ("https://data.wsdot.wa.gov/arcgis/rest/services/Shared/"
                "AllStateRoutePoints/FeatureServer/0/query")
COHO_POINTS = "../wa-tire-runoff-coho/data/route_points.csv"   # reuse if it's there
MATCH_MI = 0.03      # a migrated ARM this close to the true ARM counts as correct
RETIRED_M = 150      # the 2010 spot farther than this from today's route = retired
CALIB_M = 30         # a 2010 vertex this close to today's route is a calibration point
GAP_MI = 0.50        # interpolate only if there's a calibration point this close on each side
SMOOTH = 7           # moving median over calibration points, so one bad match can't fake a shift


# ---------- the two migration methods (no internet; tested) ----------

def calibration_table(segs, px, py, parm, calib_m=CALIB_M, smooth=SMOOTH):
    """Calibration points for one route: 2010 measure -> shift to today's ARM.

    Every 2010 line vertex that lies within calib_m of today's route gives one
    point: shift = today's ARM at the nearest route point - the vertex's 2010 measure.
    """
    # Segment starts AND ends, so each path's last vertex counts too.
    ax = np.concatenate([segs[0], segs[3]])
    ay = np.concatenate([segs[1], segs[4]])
    am = np.concatenate([segs[2], segs[5]])
    rows = []
    for x, y, m in zip(ax, ay, am):
        arm_now, d = nearest_arm(x, y, px, py, parm)
        if d <= calib_m:
            rows.append((m, arm_now - m))
    t = pd.DataFrame(rows, columns=["arm_2010", "shift"]).sort_values("arm_2010")
    t = t.drop_duplicates("arm_2010").reset_index(drop=True)
    t["shift_smooth"] = t["shift"].rolling(smooth, center=True, min_periods=1).median()
    return t


def translate_by_shift(arm_2010, table, gap=GAP_MI):
    """Method A for one route. Returns (new ARM, note).

    Interpolates the shift between the calibration points just below and just
    above arm_2010, if both are within `gap` miles.
    """
    if table is None or table.empty:
        return np.nan, "no calibration points on this route"
    below = table[table["arm_2010"] <= arm_2010]
    above = table[table["arm_2010"] >= arm_2010]
    if below.empty or above.empty:
        return np.nan, "outside the calibrated stretch"
    lo, hi = below.iloc[-1], above.iloc[0]
    if arm_2010 - lo["arm_2010"] > gap or hi["arm_2010"] - arm_2010 > gap:
        return np.nan, "calibration points too far apart here"
    if hi["arm_2010"] == lo["arm_2010"]:
        shift = lo["shift_smooth"]
    else:
        t = (arm_2010 - lo["arm_2010"]) / (hi["arm_2010"] - lo["arm_2010"])
        shift = lo["shift_smooth"] + t * (hi["shift_smooth"] - lo["shift_smooth"])
    return arm_2010 + shift, "interpolated"


def point_at_measure(segs, m):
    """The map spot (x, y) at measure m on a measured line, or None if m isn't on it."""
    ax, ay, am, bx, by, bm = segs
    lo, hi = np.minimum(am, bm), np.maximum(am, bm)
    hit = np.where((lo <= m) & (m <= hi) & (hi > lo))[0]
    if len(hit) == 0:
        return None
    i = hit[0]
    t = (m - am[i]) / (bm[i] - am[i])
    return float(ax[i] + t * (bx[i] - ax[i])), float(ay[i] + t * (by[i] - ay[i]))


def nearest_arm(x, y, px, py, parm):
    """Today's ARM at the route point nearest (x, y), and the distance to it."""
    if len(px) == 0:
        return np.nan, np.inf
    d = np.hypot(px - x, py - y)
    j = int(np.argmin(d))
    return float(parm[j]), float(d[j])


def reconcile(arm_2010, arm_true, arm_a, arm_b, dist_b, status, match=MATCH_MI, retired_m=RETIRED_M):
    """Put one legacy event in exactly one group."""
    if status == "not on a 2010 route" or pd.isna(arm_2010):
        return "not migrated"
    if pd.isna(arm_b) or dist_b > retired_m:
        return "retired"
    a_ok = pd.notna(arm_a) and abs(arm_a - arm_true) <= match
    b_ok = abs(arm_b - arm_true) <= match
    if abs(arm_2010 - arm_true) <= match and a_ok and b_ok:
        return "unchanged"
    if a_ok and b_ok:
        return "shifted, migrated"
    if a_ok or b_ok:
        return "one method right"
    if pd.notna(arm_a) and abs(arm_a - arm_b) <= match:
        return "source location differs"
    return "methods disagree"


# ---------- data (cached in data/) ----------

def today_points(routes):
    if os.path.exists(COHO_POINTS):
        pts = pd.read_csv(COHO_POINTS, dtype={"rid": str})
        if set(routes) <= set(pts["rid"]):
            return pts[pts["rid"].isin(routes)]
    os.makedirs("data", exist_ok=True)
    path = "data/route_points_today.csv"
    if os.path.exists(path):
        return pd.read_csv(path, dtype={"rid": str})
    rows = []
    for r in routes:
        fs = page(ROUTE_POINTS, where=f"RouteID='{r}' AND Direction='i'",
                  outFields="RouteID,ARM,Longitude,Latitude", returnGeometry="false")
        rows += [f["attributes"] for f in fs]
    pts = pd.DataFrame(rows).rename(columns={"RouteID": "rid", "ARM": "arm",
                                             "Longitude": "lon", "Latitude": "lat"})
    pts.to_csv(path, index=False)
    return pts


def lines_2010(routes):
    os.makedirs("data", exist_ok=True)
    path = "data/lines_2010.json"
    cache = json.load(open(path)) if os.path.exists(path) else {}
    lid, rid_f = find_measured_layer()
    for r in routes:
        if r in cache:
            continue
        fs = page(f"{OLD}/{lid}/query", where=f"{rid_f}='{r}'", outFields=rid_f,
                  returnGeometry="true", returnM="true", outSR=4326)
        cache[r] = [p for f in fs for p in f["geometry"].get("paths", [])]
        json.dump(cache, open(path, "w"))
    segs = {}
    for r in routes:
        paths = []
        for path_ in cache[r]:
            xs, ys = to_xy([v[0] for v in path_], [v[1] for v in path_])
            paths.append([[x, y, v[2] if len(v) > 2 else None] for x, y, v in zip(xs, ys, path_)])
        segs[r] = segments_from_paths(paths)
    return segs


def main():
    legacy = pd.read_csv("outputs/legacy_culvert_events_2010.csv", dtype={"rid": str, "site_num": str})
    truth = pd.read_csv("outputs/legacy_build_check.csv", dtype={"rid": str, "site_num": str})[["site_num", "arm_today"]]
    legacy["rid"] = legacy["rid"].str.zfill(3)
    routes = sorted(legacy["rid"].unique())

    print("Loading today's route points and the 2010 route lines (cached after the first run)...")
    pts = today_points(routes)
    segs = lines_2010(routes)
    xy = {}
    for r, g in pts.groupby("rid"):
        x, y = to_xy(g["lon"].values, g["lat"].values)
        xy[r] = (x, y, g["arm"].values)
    print("Building calibration tables for every route...")
    calib = {r: calibration_table(segs[r], *xy[r]) for r in routes if r in xy}
    pd.concat([t.assign(rid=r) for r, t in calib.items()]).to_csv("outputs/calibration_2010_to_now.csv", index=False)
    print(f"  calibration points: {sum(len(t) for t in calib.values()):,} on {len(calib)} routes")

    rows = []
    for e in legacy.itertuples():
        arm_a, note_a = (np.nan, "no 2010 milepost")
        arm_b, dist_b = (np.nan, np.inf)
        if pd.notna(e.arm_2010):
            arm_a, note_a = translate_by_shift(e.arm_2010, calib.get(e.rid))
            spot = point_at_measure(segs[e.rid], e.arm_2010)
            if spot is not None and e.rid in xy:
                arm_b, dist_b = nearest_arm(*spot, *xy[e.rid])
        rows.append({"arm_by_shift": arm_a, "shift_note": note_a,
                     "arm_by_geometry": arm_b, "geometry_dist_m": round(dist_b, 1) if np.isfinite(dist_b) else np.nan})
    out = pd.concat([legacy.reset_index(drop=True), pd.DataFrame(rows)], axis=1).merge(truth, on="site_num", how="left")
    out["group"] = [reconcile(r.arm_2010, r.arm_today, r.arm_by_shift, r.arm_by_geometry,
                              r.geometry_dist_m if pd.notna(r.geometry_dist_m) else np.inf, r.legacy_status)
                    for r in out.itertuples()]
    out.to_csv("outputs/migrated_culvert_events.csv", index=False)

    ledger = out["group"].value_counts().reindex(
        ["unchanged", "shifted, migrated", "one method right", "source location differs",
         "methods disagree", "retired", "not migrated"]).fillna(0).astype(int)
    print(f"\nRECONCILIATION LEDGER: {len(legacy)} legacy events in")
    print(ledger.to_string())
    print(f"  total accounted for: {ledger.sum()}  {'(matches - nothing lost)' if ledger.sum() == len(legacy) else '(MISMATCH)'}\n")

    print("Shifted events by route (today minus 2010):")
    s = out[out["group"] == "shifted, migrated"]
    if len(s):
        print((s["arm_today"] - s["arm_2010"]).groupby(s["rid"]).agg(["count", "median"]).round(3).to_string())

    print("\nThe flagged 'road moved here' culverts from step 2, after migration:")
    f = out[out["legacy_status"] == "road moved here"]
    print(f[["site_num", "rid", "arm_2010", "arm_today", "arm_by_shift", "arm_by_geometry", "group"]]
          .round(3).to_string(index=False))

    review = out[out["group"].isin(["one method right", "source location differs", "methods disagree", "retired"])]
    if len(review):
        print(f"\nFor review ({len(review)}):")
        print(review[["site_num", "rid", "arm_2010", "arm_today", "arm_by_shift", "arm_by_geometry",
                      "geometry_dist_m", "shift_note", "group"]].round(3).to_string(index=False))
    print("\nSaved: outputs/migrated_culvert_events.csv")


if __name__ == "__main__":
    main()
