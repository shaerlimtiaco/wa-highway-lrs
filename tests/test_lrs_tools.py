"""Tests for lrs_tools.py, using tiny made-up highways instead of WSDOT downloads.

Each test builds a situation where we know the right answer in advance,
runs one function, and checks that it gives that answer.
"""
import numpy as np
import pandas as pd
import pytest

from lrs_tools import categorize, change_points, find_jumps, gaps_and_overlaps, overlay, smooth_shift, to_srmp


def route_points(jump_at=None, jump=0.0, start_offset=0.0, length=5.0):
    """Points every 0.01 mile on route 018; SRMP = ARM + offset, jumping by `jump` at `jump_at`."""
    arm = np.round(np.arange(0, length + 0.001, 0.01), 2)
    srmp = arm + start_offset
    if jump_at is not None:
        srmp = srmp + np.where(arm >= jump_at, jump, 0.0)
    return pd.DataFrame({"RouteID": "018", "ARM": arm, "SRMP": np.round(srmp, 2)})


# Milepost equations --------------------------------------------------------------------
def test_finds_one_milepost_equation():
    jumps = find_jumps(route_points(jump_at=2.0, jump=0.5))
    assert len(jumps) == 1
    assert jumps.iloc[0]["arm"] == 2.0
    assert jumps.iloc[0]["jump_mi"] == 0.5


def test_rounding_noise_is_not_a_jump():
    pts = route_points()
    pts.loc[100, "SRMP"] += 0.01  # one 0.01-mile wobble, like two-decimal rounding
    assert find_jumps(pts).empty


def test_converts_arm_to_srmp_on_both_sides_of_a_jump():
    pts = route_points(jump_at=2.0, jump=0.5, start_offset=8.87)
    assert to_srmp(pts, "018", 1.234) == pytest.approx(10.10)   # before: 1.234 + 8.87
    assert to_srmp(pts, "018", 3.0) == pytest.approx(12.37)     # after: 3.0 + 8.87 + 0.5


def test_unknown_route_gives_none():
    assert to_srmp(route_points(), "999", 1.0) is None


# Data steward categories ---------------------------------------------------------------
NO_JUMPS = pd.DataFrame(columns=["route", "arm", "srmp_back", "srmp_ahead", "jump_mi"])


def culvert(recorded, arm, converted, name="SR 18"):
    return pd.Series({"rid": "018", "road_name": name, "wsdot_srmp": recorded, "route_measure": arm,
                      "converted_srmp": converted, "srmp_error_mi": round(converted - recorded, 2)})


def test_recorded_arm_needs_a_clear_gap_between_arm_and_srmp():
    # I-90 Exit 27 style: recorded equals ARM, and the sign milepost is far away
    assert categorize(culvert(25.37, 25.36, 27.29), NO_JUMPS)[0] == "Recorded ARM, not SRMP"
    # ARM and SRMP only 0.08 apart: can't tell which was recorded
    assert categorize(culvert(51.20, 51.20, 51.12), NO_JUMPS)[0] == "Small difference"


def test_ramp_label_alone_is_not_evidence():
    assert categorize(culvert(0.19, 12.95, 15.03, "SR 16; EB off-ramp"), NO_JUMPS)[0] == \
        "Milepost of a ramp or related roadway"
    assert categorize(culvert(141.17, 141.20, 141.28, "I-5; NB ROW"), NO_JUMPS)[0] == "Small difference"


def test_next_to_a_milepost_equation():
    jumps = pd.DataFrame({"route": ["018"], "arm": [10.0], "srmp_back": [9.9], "srmp_ahead": [17.0],
                          "jump_mi": [7.1]})
    assert categorize(culvert(17.0, 10.04, 9.94), jumps)[0] == "Next to a milepost equation"


# Line events -----------------------------------------------------------------------------
def test_finds_gaps_and_overlaps_but_ignores_rounding():
    events = pd.DataFrame({"rid": ["005"] * 4, "begin": [0.0, 3.0, 3.01, 6.0], "end": [3.0, 5.0, 5.5, 8.0]})
    issues = gaps_and_overlaps(events, "speed limits")
    kinds = sorted(i["type"] for i in issues)
    assert kinds == ["gap", "overlap"]          # 3.01-5.0 overlaps 3.0-5.0; 5.5-6.0 is a gap
    seam = pd.DataFrame({"rid": ["005", "005"], "begin": [0.0, 3.01], "end": [3.0, 5.0]})
    assert gaps_and_overlaps(seam, "speed limits") == []   # a 0.01-mile seam is rounding


def test_overlay_cuts_wherever_either_layer_changes():
    speed = pd.DataFrame({"rid": ["005", "005"], "begin": [0.0, 3.0], "end": [3.0, 10.0], "speed_mph": [60, 70]})
    traffic = pd.DataFrame({"rid": ["005", "005"], "begin": [0.0, 5.0], "end": [5.0, 10.0], "aadt": [120000, 90000]})
    seg = overlay(speed, traffic, ["005"])
    assert list(zip(seg["begin"], seg["end"], seg["speed_mph"], seg["aadt"])) == [
        (0.0, 3.0, 60, 120000), (3.0, 5.0, 70, 120000), (5.0, 10.0, 70, 90000)]
    assert seg["miles"].sum() == pytest.approx(10.0)   # no miles lost or double-counted


def test_overlay_keeps_only_stretches_covered_by_both_layers():
    speed = pd.DataFrame({"rid": ["005"], "begin": [0.0], "end": [10.0], "speed_mph": [60]})
    traffic = pd.DataFrame({"rid": ["005"], "begin": [2.0], "end": [6.0], "aadt": [50000]})
    seg = overlay(speed, traffic, ["005"])
    assert seg["miles"].sum() == pytest.approx(4.0)


# LRS versions ------------------------------------------------------------------------------
def shift_table(shift, on_route=None):
    arm = np.round(np.arange(len(shift)) * 0.1, 2)
    df = pd.DataFrame({"arm_2010": arm, "shift_mi": shift,
                       "on_route_today": on_route if on_route is not None else [True] * len(shift)})
    df["shift_smooth"] = smooth_shift(df["shift_mi"])
    return df


def test_one_real_realignment_is_found_once():
    shift = [0.0] * 30 + [-0.16] * 30
    changes = change_points(shift_table(shift))
    assert len(changes) == 1
    assert changes[0]["shift_after_mi"] == -0.16


def test_wobbling_noise_is_not_a_realignment():
    shift = [0.0, 0.03, -0.02, 0.04, 0.0, -0.03, 0.02] * 8
    assert change_points(shift_table(shift)) == []


def test_removed_stretch_needs_three_points_in_a_row():
    on = [True] * 10 + [False] * 4 + [True] * 10 + [False] + [True] * 10
    changes = change_points(shift_table([0.0] * len(on), on_route=on))
    removed = [c for c in changes if c["kind"].startswith("2010 stretch")]
    assert len(removed) == 1                     # the run of 4 counts; the single point doesn't
    assert removed[0]["arm_2010_from"] == 1.0


def test_overlay_makes_no_sliver_segments_from_rounding():
    # The two layers change at 3.00 and 3.01: the 0.01-mile sliver between them is rounding
    speed = pd.DataFrame({"rid": ["005", "005"], "begin": [0.0, 3.0], "end": [3.0, 10.0], "speed_mph": [60, 70]})
    traffic = pd.DataFrame({"rid": ["005", "005"], "begin": [0.0, 3.01], "end": [3.01, 10.0], "aadt": [80000, 90000]})
    seg = overlay(speed, traffic, ["005"])
    assert (seg["miles"] > 0.015).all()
