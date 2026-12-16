import math

import numpy as np

from hive.mind.patrol import RING_BINS, PatrolWatch, arc_waypoint, cover_ids, hop_m, ring_gap, rtb_needed
from hive.sim.world import Target


def _tgt(tid: int, x: float, y: float) -> Target:
    return Target(tid, np.array([x, y, 0.8], dtype=float))


def test_cover_keeps_nearby_pair():
    known = [_tgt(0, 5.0, 5.0), _tgt(1, 9.0, 5.0)]
    ids = cover_ids(known, 6, hop_m(8.0), 1.0, 0)
    assert ids == [0, 1]


def test_cover_refuses_a_radio_break():
    known = [_tgt(0, 4.0, 4.0), _tgt(1, 40.0, 40.0)]
    ids = cover_ids(known, 4, hop_m(8.0), 1.0, 0)
    assert ids == [0]


def test_rtb_is_earlier_when_far_from_base():
    gs = np.array([0.0, 0.0, 1.2])
    land = 0.05
    near = rtb_needed(0.16, np.array([2.0, 2.0, 0.8]), gs, 3.0, 420.0, land)
    far = rtb_needed(0.16, np.array([80.0, 80.0, 0.8]), gs, 3.0, 420.0, land)
    assert not near
    assert far


def test_ring_gap_measures_perimeter_to_perimeter():
    assert ring_gap(_tgt(0, 0.0, 0.0), _tgt(1, 20.0, 0.0), 2.0) == 16.0


def test_a_ring_too_far_for_its_neighbours_watchers_is_left_out():
    # Nothing is parked between rings, so a ring only joins the watch when its
    # own watchers can hear the ring beside it.
    spread = [_tgt(0, 5.0, 5.0), _tgt(1, 30.0, 5.0)]
    assert cover_ids(spread, 8, hop_m(8.0), 1.0, 0) == [0]
    close = [_tgt(0, 5.0, 5.0), _tgt(1, 13.0, 5.0)]
    assert cover_ids(close, 8, hop_m(8.0), 2.0, 0) == [0, 1]


def test_a_ring_needs_a_watcher_of_its_own():
    known = [_tgt(0, 5.0, 5.0), _tgt(1, 9.0, 5.0), _tgt(2, 13.0, 5.0)]
    assert cover_ids(known, 2, hop_m(8.0), 1.0, 0) == [0, 1]


def test_full_circuit_then_release_for_next():
    watch = PatrolWatch()
    known = [_tgt(0, 6.0, 6.0), _tgt(1, 40.0, 40.0)]
    live = [0, 1, 2, 3]
    centroid = np.array([6.0, 6.0, 0.8])
    radio = 8.0
    radius = 2.0
    watch.tick(known, live, centroid, 0.0, radio, radius, 0.05, {})
    assert watch.cover == [0]
    assert watch.migrating_to is None
    watch.bins[0] = set(range(RING_BINS))
    watch.circled.add(0)
    watch.tick(known, live, centroid, 0.0, radio, radius, 0.05, {})
    assert watch.migrating_to == 1
    assert 0 not in watch.cover


def test_arc_waypoint_stays_on_the_ring():
    center = np.array([10.0, 10.0, 0.8])
    last = None
    heading = 0.0
    turns = 0.0
    for _ in range(40):
        wp = arc_waypoint(center, heading, 0, 3, 4.0, 0.8, 4.4)
        r = math.hypot(wp[0] - 10.0, wp[1] - 10.0)
        assert abs(r - 4.0) < 0.05
        ang = math.atan2(wp[1] - 10.0, wp[0] - 10.0)
        if last is not None:
            delta = (ang - last + math.pi) % (2.0 * math.pi) - math.pi
            assert delta >= -0.02
            turns += max(delta, 0.0)
        last = ang
        heading += 0.2
    assert turns > math.pi


def test_pack_from_the_center_goes_to_one_arc():
    watch = PatrolWatch()
    known = [_tgt(0, 10.0, 10.0)]
    live = [0, 1, 2, 3]
    center = np.array([10.0, 10.0, 0.8])
    positions = {did: center.copy() for did in live}
    watch.tick(known, live, center, 0.0, 8.0, 4.0, 0.05, positions)
    goals = [watch.waypoint(did, center, 4.0, 0.8, 4.4) for did in live]
    for wp in goals:
        assert abs(math.hypot(wp[0] - 10.0, wp[1] - 10.0) - 4.0) < 0.05
    angs = [math.atan2(wp[1] - 10.0, wp[0] - 10.0) for wp in goals]
    span = (max(angs) - min(angs) + math.pi) % (2.0 * math.pi) - math.pi
    assert abs(span) < 3.5
    assert watch.heading.get(0, 0.0) == 0.0
    assert not watch.ring_done(0)


def test_heading_advances_only_on_the_ring():
    watch = PatrolWatch()
    known = [_tgt(0, 10.0, 10.0)]
    live = [0, 1]
    center = np.array([10.0, 10.0, 0.8])
    inside = {0: center.copy(), 1: center.copy()}
    watch.tick(known, live, center, 0.0, 8.0, 4.0, 0.05, inside)
    frozen = watch.heading.get(0, 0.0)
    watch.tick(known, live, center, 0.0, 8.0, 4.0, 0.05, inside)
    assert watch.heading.get(0, 0.0) == frozen
    on_ring = {
        0: np.array([14.0, 10.0, 0.8]),
        1: np.array([14.0, 10.2, 0.8]),
    }
    watch.tick(known, live, center, 0.0, 8.0, 4.0, 0.2, on_ring)
    assert watch.heading[0] > frozen
