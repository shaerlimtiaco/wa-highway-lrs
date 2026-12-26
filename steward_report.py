"""Lesson 3: sort the milepost mismatches into a data steward report.

Reads the results from Lesson 2 and puts every culvert whose converted
milepost disagrees with WSDOT's recorded milepost into one category,
with a plain-language reason and a suggested fix.

Run it in your wa-highway-lrs folder after arm_to_srmp.py.
"""
import pandas as pd

MATCH = 0.05      # miles; same tolerance as Lesson 2
NEAR_JUMP = 0.10  # miles; a culvert this close to a milepost equation is ambiguous
RAMP_WORDS = r"ramp|ROW|Ext|exit|cloverleaf|Maint|couplet|frontage"
CLEAR_GAP = 0.25  # miles; ARM and SRMP must differ this much to tell which one was recorded
BIG = 0.5         # miles; a ramp label only explains a difference bigger than this

c = pd.read_csv("outputs/culvert_events_srmp.csv", dtype={"rid": str})
jumps = pd.read_csv("outputs/milepost_equations.csv", dtype={"route": str})

c["matches"] = c["srmp_error_mi"].abs() <= MATCH
bad = c[~c["matches"]].copy()


def nearest_jump(rid, arm):
    j = jumps[jumps["route"] == rid]
    if j.empty:
        return None
    return (j["arm"] - arm).abs().min()


def categorize(row):
    recorded, arm, converted = row.wsdot_srmp, row.route_measure, row.converted_srmp
    name = str(row.road_name)
    gap = nearest_jump(row.rid, arm)
    if abs(recorded - arm) <= MATCH and abs(converted - arm) >= CLEAR_GAP:
        return ("Recorded ARM, not SRMP",
                f"WSDOT's recorded milepost ({recorded}) equals the true distance (ARM {arm}), "
                f"but the sign milepost here is {converted}.",
                f"Change the recorded milepost to {converted}.")
    if abs(row.srmp_error_mi) > BIG and pd.Series([name]).str.contains(RAMP_WORDS, case=False).iloc[0]:
        return ("Milepost of a ramp or related roadway",
                f"'{name.strip()}' is a ramp, exit or right-of-way record; its milepost ({recorded}) "
                f"seems measured along that roadway, not the highway mainline ({converted}).",
                "Confirm which roadway the culvert belongs to, then record the route and milepost of that roadway.")
    if gap is not None and gap <= NEAR_JUMP:
        return ("Next to a milepost equation",
                f"The culvert is {gap:.2f} mi from a milepost jump, where 'back' and 'ahead' sign values differ.",
                "Check which side of the equation the culvert is on and add a back/ahead indicator.")
    if abs(row.srmp_error_mi) <= BIG:
        return ("Small difference",
                f"Off by {abs(row.srmp_error_mi):.2f} mi. May come from an older LRS version or an imprecise location.",
                "Check the location against imagery and the LRS date the milepost was recorded under.")
    return ("Large difference, unexplained",
            f"Off by {abs(row.srmp_error_mi):.2f} mi with no ramp label or nearby equation.",
            "Field-check or compare against imagery before using this record.")


bad[["category", "reason", "suggested_fix"]] = bad.apply(lambda r: pd.Series(categorize(r)), axis=1)
order = ["Recorded ARM, not SRMP", "Milepost of a ramp or related roadway", "Next to a milepost equation",
         "Small difference", "Large difference, unexplained"]
bad["category"] = pd.Categorical(bad["category"], order, ordered=True)
bad = bad.sort_values(["category", "rid", "route_measure"])

cols = ["category", "site_num", "rid", "road_name", "route_measure", "converted_srmp", "wsdot_srmp",
        "srmp_error_mi", "flag", "reason", "suggested_fix"]
bad[cols].to_csv("outputs/steward_report.csv", index=False)

print(f"Matches: {c['matches'].sum()} of {len(c)}  |  For review: {len(bad)}\n")
print("Records for review by category:")
print(bad["category"].value_counts().reindex(order).to_string(), "\n")
print("Did your original QC catch them?")
print(pd.crosstab(bad["category"], bad["flag"]).to_string(), "\n")
for cat in order:
    sub = bad[bad["category"] == cat]
    if len(sub):
        r = sub.iloc[0]
        print(f"Example - {cat}: {r.road_name.strip()} (route {r.rid})\n  {r.reason}\n  Fix: {r.suggested_fix}\n")
print("Saved: outputs/steward_report.csv")
