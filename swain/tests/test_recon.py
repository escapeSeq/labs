import numpy as np

from hive.mind.recon import ReconPlan, crew_size, relays_needed, trail_station
from hive.sim.world import Target

BASE = np.array([0.0, 0.0, 0.8])
HOP = 6.4


def _target(tid: int, x: float, y: float) -> Target:
    return Target(target_id=tid, position=np.array([x, y, 0.8]), discovered=True)


def _positions(ids: list[int]) -> dict[int, np.ndarray]:
    return {d: BASE.copy() for d in ids}


def _plan(targets: list[Target], ids: list[int], radius: float = 1.0) -> ReconPlan:
    plan = ReconPlan()
    plan.tick(targets, ids, _positions(ids), BASE, HOP, radius)
    return plan


def test_a_trail_spends_one_drone_per_radio_hop():
    assert relays_needed(BASE, np.array([5.0, 0.0, 0.8]), HOP) == 0
    assert relays_needed(BASE, np.array([12.0, 0.0, 0.8]), HOP) == 1
    assert relays_needed(BASE, np.array([26.0, 0.0, 0.8]), HOP) == 4


def test_trail_stations_stand_in_a_line_within_reach_of_each_other():
    tgt = np.array([20.0, 20.0, 0.8])
    posts = [BASE[:2]] + [
        np.array(trail_station(BASE, tgt, HOP, i, 0.8))[:2]
        for i in range(relays_needed(BASE, tgt, HOP))
    ]
    posts.append(tgt[:2])
    for a, b in zip(posts, posts[1:]):
        assert float(np.linalg.norm(b - a)) <= HOP + 1e-6
    along = (tgt[:2] - BASE[:2]) / float(np.linalg.norm(tgt[:2] - BASE[:2]))
    for post in posts:
        off = post - BASE[:2]
        sideways = along[0] * off[1] - along[1] * off[0]
        assert abs(float(sideways)) < 1e-6


def test_a_crew_grows_with_the_disk_it_has_to_map():
    assert crew_size(1.0) == 1
    assert crew_size(8.0) == 2
    assert crew_size(40.0) == 4


def test_a_near_target_is_worked_before_a_far_one():
    far = _target(0, 30.0, 0.0)
    near = _target(1, 4.0, 0.0)
    plan = _plan([far, near], [0, 1, 2, 3])
    assert plan.squads[0].target_id == 1


def test_a_second_target_opens_only_when_the_swarm_can_pay_for_it():
    targets = [_target(0, 14.0, 0.0), _target(1, 0.0, 14.0)]
    thin = _plan(targets, [0])
    assert len(thin.squads) == 1
    fat = _plan(targets, list(range(8)))
    assert len(fat.squads) == 2
    assert {s.target_id for s in fat.squads} == {0, 1}
    for squad in fat.squads:
        assert squad.crew


def test_spare_drones_thicken_the_crew_not_the_trail():
    tgt = _target(0, 8.0, 0.0)
    plan = _plan([tgt], list(range(6)))
    assert len(plan.squads) == 1
    squad = plan.squads[0]
    assert len(squad.relays) == 0
    assert len(squad.crew) == 6


def test_everyone_gets_a_seat_and_nobody_gets_two():
    ids = list(range(9))
    plan = _plan([_target(0, 10.0, 0.0), _target(1, 0.0, 9.0), _target(2, 18.0, 18.0)], ids)
    seated = [d for s in plan.squads for d in s.relays + s.crew]
    assert sorted(seated) == ids
    assert len(set(seated)) == len(seated)


def test_the_plan_only_redraws_when_the_work_changes():
    targets = [_target(0, 10.0, 0.0), _target(1, 0.0, 10.0)]
    ids = list(range(8))
    plan = _plan(targets, ids)
    before = dict(plan.seats)
    plan.tick(targets, ids, _positions(ids), BASE, HOP, 1.0)
    assert plan.seats == before
    targets[0].completed = True
    plan.tick(targets, ids, _positions(ids), BASE, HOP, 1.0)
    assert [s.target_id for s in plan.squads] == [1]
    assert sorted(plan.squads[0].relays + plan.squads[0].crew) == ids


def test_a_target_out_of_radio_reach_still_gets_a_crew():
    plan = _plan([_target(0, 90.0, 0.0)], [0, 1])
    squad = plan.squads[0]
    assert squad.crew
    assert len(squad.relays) == 0


def test_no_open_target_means_no_seats():
    done = _target(0, 5.0, 0.0)
    done.completed = True
    plan = _plan([done], [0, 1, 2])
    assert plan.squads == []
    assert plan.seat_of(0) is None
