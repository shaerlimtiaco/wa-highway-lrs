"""Shared linear referencing functions used by the scripts in this repo.

Each function works on small pandas tables and never touches the network,
so it can be tested with made-up data (see tests/test_lrs_tools.py).
"""
import numpy as np
import pandas as pd

RAMP_WORDS = r"ramp|ROW|Ext|exit|cloverleaf|Maint|couplet|frontage"


# Milepost equations (arm_to_srmp.py) ----------------------------------------------
def find_jumps(points, jump=0.015):
    """Places where SRMP changes by a different amount than ARM between neighboring points.

    points: columns RouteID, ARM, SRMP (one direction). Returns route, arm, srmp_back, srmp_ahead, jump_mi.
    """
    rows = []
    for rid, g in points.sort_values(["RouteID", "ARM"]).groupby("RouteID"):
        arm, srmp = g["ARM"].to_numpy(), g["SRMP"].to_numpy()
        for i in range(1, len(g)):
            d_arm, d_srmp = arm[i] - arm[i - 1], srmp[i] - srmp[i - 1]
            if abs(d_srmp - d_arm) > jump:
                rows.append({"route": rid, "arm": round(arm[i], 2), "srmp_back": round(srmp[i - 1] + d_arm, 2),
                             "srmp_ahead": round(srmp[i], 2), "jump_mi": round(d_srmp - d_arm, 2)})
    return pd.DataFrame(rows, columns=["route", "arm", "srmp_back", "srmp_ahead", "jump_mi"])


def to_srmp(points, rid, arm):
    """SRMP at a given ARM: the last route point at or before it, plus the extra distance."""
    g = points[(points["RouteID"] == rid) & (points["ARM"] <= arm)]
    if g.empty:
        return None
    last = g.sort_values("ARM").iloc[-1]
    return round(last["SRMP"] + (arm - last["ARM"]), 2)


# Data steward categories (steward_report.py) -----------------------------------------
def categorize(row, jumps, match=0.05, near_jump=0.10, clear_gap=0.25, big=0.5):
    """One cause, a reason and a suggested fix for a culvert whose converted SRMP disagrees with WSDOT's."""
    recorded, arm, converted = row["wsdot_srmp"], row["route_measure"], row["converted_srmp"]
    error = row["srmp_error_mi"]
    name = str(row["road_name"])
    j = jumps[jumps["route"] == row["rid"]]
    gap = (j["arm"] - arm).abs().min() if len(j) else None
    if abs(recorded - arm) <= match and abs(converted - arm) >= clear_gap:
        return ("Recorded ARM, not SRMP",
                f"WSDOT's recorded milepost ({recorded}) equals the true distance (ARM {arm}), "
                f"but the sign milepost here is {converted}.",
                f"Change the recorded milepost to {converted}.")
    if abs(error) > big and pd.Series([name]).str.contains(RAMP_WORDS, case=False).iloc[0]:
        return ("Milepost of a ramp or related roadway",
                f"'{name.strip()}' is a ramp, exit or right-of-way record; its milepost ({recorded}) "
                f"seems measured along that roadway, not the highway mainline ({converted}).",
                "Confirm which roadway the culvert belongs to, then record the route and milepost of that roadway.")
    if gap is not None and gap <= near_jump:
        return ("Next to a milepost equation",
                f"The culvert is {gap:.2f} mi from a milepost jump, where 'back' and 'ahead' sign values differ.",
                "Check which side of the equation the culvert is on and add a back/ahead indicator.")
    if abs(error) <= big:
        return ("Small difference",
                f"Off by {abs(error):.2f} mi. May come from an older LRS version or an imprecise location.",
                "Check the location against imagery and the LRS date the milepost was recorded under.")
    return ("Large difference, unexplained",
            f"Off by {abs(error):.2f} mi with no ramp label or nearby equation.",
            "Field-check or compare against imagery before using this record.")


# Line events (line_overlay.py) ---------------------------------------------------------
def gaps_and_overlaps(events, layer, gap=0.015):
    """Gaps (no record) and overlaps (two records on the same stretch) along each route.

    events: columns rid, begin, end.
    """
    issues = []
    for rid, g in events.sort_values(["rid", "begin"]).groupby("rid"):
        prev_end = None
        for b, e in zip(g["begin"], g["end"]):
            if prev_end is not None:
                if b - prev_end > gap:
                    issues.append({"layer": layer, "rid": rid, "type": "gap", "from": prev_end, "to": b})
                elif prev_end - b > gap:
                    issues.append({"layer": layer, "rid": rid, "type": "overlap", "from": b, "to": prev_end})
            prev_end = e if prev_end is None else max(prev_end, e)
    return issues


def _value_at(df, mid):
    hit = df[(df["begin"] <= mid) & (df["end"] > mid)]
    return hit.iloc[0] if len(hit) else None


def overlay(speed, traffic, routes, gap=0.015):
    """Cut each route wherever either layer changes; keep stretches covered by both (intersect).

    speed: rid, begin, end, speed_mph. traffic: rid, begin, end, aadt.
    """
    segments = []
    for rid in routes:
        s, t = speed[speed["rid"] == rid], traffic[traffic["rid"] == rid]
        cuts = sorted(set(s["begin"]) | set(s["end"]) | set(t["begin"]) | set(t["end"]))
        for a, b in zip(cuts, cuts[1:]):
            if b - a <= gap:
                continue
            sp, tr = _value_at(s, (a + b) / 2), _value_at(t, (a + b) / 2)
            if sp is None or tr is None:
                continue
            segments.append({"rid": rid, "begin": a, "end": b, "miles": round(b - a, 3),
                             "speed_mph": int(sp["speed_mph"]), "aadt": int(tr["aadt"])})
    return pd.DataFrame(segments, columns=["rid", "begin", "end", "miles", "speed_mph", "aadt"])


# LRS versions (change_points.py) -------------------------------------------------------
def smooth_shift(shift, window=7):
    """Moving median of the ARM shift so a single mis-matched point can't fake a change."""
    return shift.rolling(window, center=True, min_periods=1).median().round(2)


def change_points(route_rows, material=0.05, min_run=3):
    """Shift changes and removed stretches along one route.

    route_rows: arm_2010, on_route_today (bool), shift_smooth; sorted by arm_2010.
    """
    g = route_rows.reset_index(drop=True)
    out, run = [], []
    for i, r in g.iterrows():
        if not r["on_route_today"]:
            run.append(r)
        if (r["on_route_today"] or i == len(g) - 1) and run:
            if len(run) >= min_run:
                out.append({"kind": "2010 stretch not on today's route", "arm_2010_from": run[0]["arm_2010"],
                            "arm_2010_to": run[-1]["arm_2010"], "shift_after_mi": None})
            run = []
    level, prev_arm = None, None
    for r in g[g["on_route_today"]].itertuples():
        if level is None:
            level = r.shift_smooth
        elif abs(r.shift_smooth - level) > material:
            out.append({"kind": "shift changes", "arm_2010_from": prev_arm, "arm_2010_to": r.arm_2010,
                        "shift_after_mi": r.shift_smooth})
            level = r.shift_smooth
        prev_arm = r.arm_2010
    return out
