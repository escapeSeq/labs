import numpy as np

from hive.config import Config
from hive.sim.crazyflie import Crazyflie21
from hive.sim.engine import HiveEngine
from hive.sim.pad import LaunchPad


def _body(cfg: Config, drone_id: int, pos) -> Crazyflie21:
    return Crazyflie21(cfg, drone_id, np.array(pos, dtype=float))


def _pad(slots: int = 1) -> LaunchPad:
    pad = LaunchPad(np.array([0.0, 0.0, 1.2]), 4.0, 0.15, 0.9)
    pad.slots = slots
    return pad


def test_a_pack_fills_on_the_pad_and_drains_off_it():
    cfg = Config()
    pad = _pad()
    parked = _body(cfg, 0, [1.4, 1.4, 0.02])
    stranded = _body(cfg, 1, [15.0, 15.0, 0.02])
    parked.battery = 0.2
    stranded.battery = 0.2
    for _ in range(200):
        pad.tick([parked, stranded], 0.05, 0.8, False)
    assert parked.battery > 0.22
    assert stranded.battery < 0.2
    assert not parked.airborne


def test_a_full_pack_does_not_overcharge():
    cfg = Config()
    pad = _pad()
    body = _body(cfg, 0, [1.4, 1.4, 0.02])
    for _ in range(400):
        pad.tick([body], 0.05, 0.8, False)
    assert body.battery == 1.0


def test_nobody_leaves_the_apron_until_a_mission_is_flying():
    cfg = Config()
    pad = _pad()
    bodies = [_body(cfg, i, [1.4 + i * 0.55, 1.4, 0.02]) for i in range(3)]
    for _ in range(40):
        pad.tick(bodies, 0.05, 0.8, False)
    assert not any(b.airborne for b in bodies)
    assert pad.tick(bodies, 0.05, 0.8, True) == [0, 1, 2]


def test_the_whole_apron_lifts_off_together():
    cfg = Config()
    pad = _pad()
    bodies = [_body(cfg, i, [1.4, 1.4 + i * 0.55, 0.02]) for i in range(4)]
    assert pad.tick(bodies, 0.05, 0.8, True) == [0, 1, 2, 3]
    assert all(b.airborne for b in bodies)


def test_a_part_charged_drone_is_left_behind_until_it_is_full():
    cfg = Config()
    pad = _pad()
    low = _body(cfg, 0, [1.4, 1.4, 0.02])
    full = _body(cfg, 1, [1.95, 1.4, 0.02])
    low.battery = 0.5
    assert pad.tick([low, full], 0.05, 0.8, True) == [1]
    assert not low.airborne
    while low.battery < 0.9:
        pad.tick([low, full], 0.05, 0.8, False)
    assert pad.tick([low, full], 0.05, 0.8, True) == [0]
    assert low.airborne


def test_the_rotation_spreads_returns_over_the_cycle():
    pad = _pad(slots=4)
    pad.aloft = 4
    calls = [pad.rotation_battery(i, 0) for i in range(4)]
    # The first slot flies its pack out; the others come in progressively
    # earlier, evenly spaced between the normal return and a full pack.
    assert calls[0] == 0.0
    assert calls[1] < calls[2] < calls[3] < 1.0
    assert calls[1] > 0.15
    gaps = [calls[2] - calls[1], calls[3] - calls[2]]
    assert abs(gaps[0] - gaps[1]) < 1e-9


def test_the_rotation_slot_advances_each_sortie():
    pad = _pad(slots=4)
    pad.aloft = 4
    assert pad.rotation_battery(0, 0) == 0.0
    assert pad.rotation_battery(0, 1) > 0.0
    assert pad.rotation_battery(1, 0) == pad.rotation_battery(0, 1)


def test_slots_wrap_so_a_bigger_swarm_shares_the_turn_order():
    pad = _pad(slots=4)
    pad.aloft = 8
    assert pad.shift_battery(4) == pad.shift_battery(0)
    assert pad.shift_battery(5) == pad.shift_battery(1)


def test_the_last_drone_up_does_not_go_home_for_a_top_up():
    pad = _pad(slots=4)
    pad.aloft = 1
    assert pad.shift_battery(3) == 0.0
    pad.aloft = 2
    assert pad.shift_battery(3) > 0.0


def test_the_swarm_starts_parked_then_launches_in_one_go():
    cfg = Config()
    cfg.raw["swarm"]["n"] = 4
    engine = HiveEngine(cfg)
    assert not any(d.body.airborne for d in engine.drones)
    for _ in range(60):
        engine.step()
    assert not any(d.body.airborne for d in engine.drones)
    engine.start_mission("seek")
    engine.step()
    assert all(d.body.airborne for d in engine.drones)


def test_a_spent_drone_comes_home_charges_and_flies_again():
    cfg = Config()
    cfg.raw["swarm"]["n"] = 3
    cfg.raw["crazyflie"]["flight_time_s"] = 30.0
    cfg.raw["crazyflie"]["charge_time_s"] = 20.0
    engine = HiveEngine(cfg)
    engine.configure_world(n_targets=1, n_obstacles=0, target_radius_m=1.0, area_m2=900)
    engine.world.targets[0].position[:] = [28.0, 28.0, 0.8]
    engine.world.targets[0].discovered = False
    engine.start_mission("seek")
    flew = False
    landed = False
    relaunched = False
    low = 1.0
    for _ in range(4000):
        engine.step()
        first = engine.drones[0]
        if first.body.airborne:
            flew = True
            if landed:
                relaunched = True
        elif flew and not landed:
            landed = True
            low = first.body.battery
            assert engine.world.pad.holds(first.body.position)
        if relaunched:
            break
    assert flew and landed and relaunched
    assert low < 0.3
    # Back out on a pack that had all but topped off, minus the tick it has
    # already been flying.
    assert engine.drones[0].body.battery > 0.85
    assert engine.drones[0].body.alive


def test_the_rotation_keeps_the_floor_covered_through_every_charge():
    cfg = Config()
    cfg.raw["swarm"]["n"] = 6
    cfg.raw["crazyflie"]["flight_time_s"] = 40.0
    cfg.raw["crazyflie"]["charge_time_s"] = 40.0
    engine = HiveEngine(cfg)
    engine.configure_world(n_targets=2, n_obstacles=0, target_radius_m=3.0, area_m2=400)
    for tgt in engine.world.targets:
        tgt.discovered = True
    engine.start_mission("patrol")
    empty = 0
    worst = 0
    # Several full cycles of flying, charging and going back out.
    for _ in range(int(300.0 / engine.dt)):
        engine.step()
        if any(d.body.airborne for d in engine.drones):
            empty = 0
            continue
        empty += 1
        worst = max(worst, empty)
    assert worst * engine.dt < 2.0
    assert all(d.body.alive for d in engine.drones)
