import math

import numpy as np

from hive.mind.patrol import PatrolWatch, hop_m, ring_omega
from hive.mind.rendezvous import Meet, made_good_mps, ring_point, turnaround_s
from hive.sim.world import Target


def _tgt(tid: int, x: float, y: float) -> Target:
    return Target(tid, np.array([x, y, 0.8], dtype=float))


def test_a_fuller_pack_means_a_shorter_trip():
    lots = turnaround_s(0.5, 20.0, 20.0, 3.0, 420.0, 420.0, 0.9)
    dregs = turnaround_s(0.1, 20.0, 20.0, 3.0, 420.0, 420.0, 0.9)
    assert dregs > lots


def test_the_flight_home_is_charged_for_twice_over():
    near = turnaround_s(0.4, 5.0, 5.0, 3.0, 420.0, 420.0, 0.9)
    far = turnaround_s(0.4, 60.0, 60.0, 3.0, 420.0, 420.0, 0.9)
    # Further out costs the two flights and the deeper hole they leave in the pack.
    assert far > near + 2.0 * (55.0 / made_good_mps(3.0))


def test_ring_point_lands_on_the_perimeter():
    wp = ring_point(np.array([10.0, 10.0, 0.8]), 0.5, 4.0, 0.9)
    assert abs(math.hypot(wp[0] - 10.0, wp[1] - 10.0) - 4.0) < 1e-9
    assert wp[2] == 0.9


def test_a_booking_survives_the_charge():
    watch = PatrolWatch()
    watch.book(Meet(2, 0, 1.1, 300.0, (5.0, 5.0, 0.8)))
    known = [_tgt(0, 10.0, 10.0)]
    on_ring = {0: np.array([14.0, 10.0, 0.8]), 1: np.array([14.0, 10.4, 0.8])}
    # Drone 2 is on the deck, so it is not in the roster the watch is handed.
    for _ in range(3):
        watch.tick(known, [0, 1], np.array([14.0, 10.2, 0.8]), 60.0, 8.0, 4.0, 0.05, on_ring)
    assert watch.meet_of(2) is not None
    assert watch.post_of(2) is None


def test_a_drone_back_early_waits_on_the_spot_it_was_promised():
    watch = PatrolWatch()
    point = (14.0, 10.0, 0.8)
    watch.book(Meet(2, 0, 0.0, 300.0, point))
    known = [_tgt(0, 10.0, 10.0)]
    pos = {
        0: np.array([6.0, 10.0, 0.8]),
        1: np.array([6.0, 10.4, 0.8]),
        2: np.array(point, dtype=float),
    }
    watch.tick(known, [0, 1, 2], np.array([9.0, 10.0, 0.8]), 100.0, 8.0, 4.0, 0.05, pos)
    assert watch.post_of(2) == point
    assert 2 not in watch.assignments


def test_being_in_earshot_at_the_hour_settles_the_promise():
    watch = PatrolWatch()
    point = (14.0, 10.0, 0.8)
    watch.book(Meet(2, 0, 0.0, 300.0, point))
    known = [_tgt(0, 10.0, 10.0)]
    pos = {
        0: np.array([13.0, 10.6, 0.8]),
        1: np.array([13.4, 10.2, 0.8]),
        2: np.array(point, dtype=float),
    }
    watch.tick(known, [0, 1, 2], np.array([13.4, 10.2, 0.8]), 320.0, 8.0, 4.0, 0.05, pos)
    assert watch.meet_of(2) is None
    assert watch.post_of(2) is None
    assert 2 in watch.assignments


def test_a_watch_that_moved_on_strings_out_to_collect():
    watch = PatrolWatch()
    point = (10.0, 10.0, 0.8)
    watch.book(Meet(5, 0, 0.0, 300.0, point))
    # The watch has moved to the next ring by the time the drone is due back.
    known = [_tgt(0, 6.0, 10.0), _tgt(1, 24.0, 10.0)]
    watch.anchor_id = 1
    watch.cover = [1]
    pos = {did: np.array([22.0 + 0.4 * did, 10.0, 0.8], dtype=float) for did in range(5)}
    pos[5] = np.array(point, dtype=float)
    watch.tick(known, [0, 1, 2, 3, 4, 5], np.array([22.8, 10.0, 0.8]), 320.0, 8.0, 2.0, 0.05, pos)
    party = [did for did in range(5) if watch.post_of(did) is not None]
    assert party, "nobody was sent out to meet it"
    assert len(party) <= 3
    hop = hop_m(8.0)
    # The line runs from the waiting drone back toward the ring, one hop apart,
    # so the swarm it is joining is never out of earshot of itself.
    chain = sorted(
        [np.array(point, dtype=float)] + [np.array(watch.post_of(did)) for did in party],
        key=lambda p: float(p[0]),
    )
    for near, far in zip(chain, chain[1:]):
        assert float(np.linalg.norm(far - near)) <= hop + 1e-6
    # Everyone not out collecting is still walking a perimeter.
    for did in range(5):
        assert (did in watch.assignments) != (did in party)


def test_a_pickup_out_of_reach_turns_the_whole_watch_around():
    watch = PatrolWatch()
    point = (2.0, 2.0, 0.8)
    watch.book(Meet(2, 0, 0.0, 300.0, point))
    known = [_tgt(0, 4.0, 4.0), _tgt(1, 80.0, 80.0)]
    watch.anchor_id = 1
    watch.cover = [1]
    pos = {
        0: np.array([78.0, 80.0, 0.8]),
        1: np.array([78.0, 80.4, 0.8]),
        2: np.array(point, dtype=float),
    }
    watch.tick(known, [0, 1, 2], np.array([78.0, 80.2, 0.8]), 320.0, 8.0, 2.0, 0.05, pos)
    assert watch.migrating_to == 0


def test_the_ring_turns_at_the_rate_the_booking_assumes():
    watch = PatrolWatch()
    known = [_tgt(0, 10.0, 10.0)]
    radius = 4.0
    on_ring = {0: np.array([14.0, 10.0, 0.8]), 1: np.array([13.9, 10.4, 0.8])}
    watch.tick(known, [0, 1], np.array([14.0, 10.2, 0.8]), 0.0, 8.0, radius, 0.0, on_ring)
    start = watch.heading[0]
    watch.tick(known, [0, 1], np.array([14.0, 10.2, 0.8]), 1.0, 8.0, radius, 1.0, on_ring)
    assert abs((watch.heading[0] - start) - ring_omega(radius)) < 1e-9
