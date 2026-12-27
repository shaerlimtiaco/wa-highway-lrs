"""Tests for the LRS migration (legacy_events.py and migrate_events.py).

Every test uses a small made-up route where the right answer is known: a straight
line running east, 2 miles long, measured 10.0 to 12.0 in the "2010" system.
"""
import numpy as np
import pandas as pd
import pytest

import legacy_events as le
import migrate_events as me

MILE = 1609.344
XS = np.linspace(0, 2 * MILE, 5)                  # 2010 vertices every half mile
MS = np.linspace(10.0, 12.0, 5)
SEGS = le.segments_from_paths([[[x, 0, m] for x, m in zip(XS, MS)]])

# "Today": the same road, but the first mile now measures +0.05 and the second +0.10.
PX = np.linspace(0, 2 * MILE, 201)
PY = np.zeros(201)
BASE = np.linspace(10.0, 12.0, 201)
PARM = np.where(BASE <= 11, BASE + 0.05, BASE + 0.10)


# ---------- step 2: locating an event on the 2010 line ----------

def test_a_point_beside_the_line_gets_the_measure_at_its_foot():
    m, d = le.locate_on_measured_line(0.25 * MILE, 5.0, SEGS)
    assert m == pytest.approx(10.25)
    assert d == pytest.approx(5.0)


def test_a_point_past_the_end_clamps_to_the_end():
    m, d = le.locate_on_measured_line(-30.0, 0.0, SEGS)
    assert m == pytest.approx(10.0)
    assert d == pytest.approx(30.0)


def test_vertices_without_a_measure_are_skipped():
    segs = le.segments_from_paths([[[0, 0, None], [1, 0, 1.0], [2, 0, 2.0]]])
    assert len(segs[0]) == 1


def test_no_line_means_no_measure():
    m, d = le.locate_on_measured_line(0.0, 0.0, le.segments_from_paths([]))
    assert np.isnan(m) and np.isinf(d)


# ---------- step 3: the two migration methods ----------

def test_point_at_measure_works_in_both_directions():
    assert me.point_at_measure(SEGS, 10.5) == pytest.approx((0.5 * MILE, 0.0))
    reverse = le.segments_from_paths([[[0, 0, 11.0], [MILE, 0, 10.0]]])
    assert me.point_at_measure(reverse, 10.25) == pytest.approx((0.75 * MILE, 0.0))
    assert me.point_at_measure(SEGS, 13.0) is None


def test_calibration_table_includes_the_last_vertex():
    t = me.calibration_table(SEGS, PX, PY, PARM, smooth=1)
    assert t["arm_2010"].max() == pytest.approx(12.0)
    assert list(t["shift"].round(2)) == [0.05, 0.05, 0.05, 0.10, 0.10]


def test_measure_translation_interpolates_between_calibration_points():
    t = me.calibration_table(SEGS, PX, PY, PARM, smooth=1)
    assert me.translate_by_shift(10.25, t)[0] == pytest.approx(10.30)
    assert me.translate_by_shift(11.75, t)[0] == pytest.approx(11.85)
    assert me.translate_by_shift(11.25, t)[0] == pytest.approx(11.325)   # halfway between +0.05 and +0.10


def test_no_guessing_outside_or_across_big_gaps():
    t = me.calibration_table(SEGS, PX, PY, PARM, smooth=1)
    assert np.isnan(me.translate_by_shift(13.0, t)[0])
    sparse = t.iloc[[0, 4]]                                             # 2 miles apart
    assert np.isnan(me.translate_by_shift(10.25, sparse, gap=0.5)[0])
    assert np.isnan(me.translate_by_shift(10.0, None)[0])


def test_geometry_method_finds_todays_measure():
    spot = me.point_at_measure(SEGS, 10.5)
    arm, d = me.nearest_arm(*spot, PX, PY, PARM)
    assert arm == pytest.approx(10.55, abs=0.006)
    assert d == pytest.approx(0.0, abs=1.0)


# ---------- reconciliation: every event in exactly one group ----------

@pytest.mark.parametrize("args, group", [
    ((10.5, 10.5, 10.5, 10.5, 5, "located"), "unchanged"),
    ((10.5, 10.65, 10.65, 10.65, 5, "located"), "shifted, migrated"),
    ((10.5, 10.65, np.nan, 10.65, 5, "located"), "one method right"),
    ((10.5, 10.65, 10.50, 10.51, 5, "located"), "source location differs"),
    ((10.5, 10.65, 10.20, 10.90, 5, "located"), "methods disagree"),
    ((10.5, 10.5, 10.5, 10.5, 400, "located"), "retired"),
    ((np.nan, 10.0, np.nan, np.nan, np.inf, "not on a 2010 route"), "not migrated"),
])
def test_reconcile(args, group):
    assert me.reconcile(*args) == group


def test_vertices_on_a_stretch_that_no_longer_exists_are_not_calibration_points():
    # The 2010 road made a detour 500 m north at measure 10.5; today's road runs straight.
    detour = le.segments_from_paths([[[0, 0, 10.0], [0.5 * MILE, 500, 10.5], [MILE, 0, 11.0]]])
    t = me.calibration_table(detour, PX, PY, PARM, smooth=1)
    assert 10.5 not in set(t["arm_2010"].round(3))
    assert set(t["arm_2010"].round(3)) == {10.0, 11.0}
