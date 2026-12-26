"""Lesson 3: sort the milepost mismatches into a data steward report.

Reads the results from Lesson 2 and puts every culvert whose converted
milepost disagrees with WSDOT's recorded milepost into one category,
with a plain-language reason and a suggested fix.

Run it in your wa-highway-lrs folder after arm_to_srmp.py.
"""
import pandas as pd

from lrs_tools import categorize

MATCH = 0.05      # miles; same tolerance as Lesson 2
NEAR_JUMP = 0.10  # miles; a culvert this close to a milepost equation is ambiguous
RAMP_WORDS = r"ramp|ROW|Ext|exit|cloverleaf|Maint|couplet|frontage"
CLEAR_GAP = 0.25  # miles; ARM and SRMP must differ this much to tell which one was recorded
BIG = 0.5         # miles; a ramp label only explains a difference bigger than this

c = pd.read_csv("outputs/culvert_events_srmp.csv", dtype={"rid": str})
jumps = pd.read_csv("outputs/milepost_equations.csv", dtype={"route": str})

c["matches"] = c["srmp_error_mi"].abs() <= MATCH
bad = c[~c["matches"]].copy()


bad[["category", "reason", "suggested_fix"]] = bad.apply(lambda r: pd.Series(categorize(r, jumps, MATCH, NEAR_JUMP, CLEAR_GAP, BIG)), axis=1)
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
