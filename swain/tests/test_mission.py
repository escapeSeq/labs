import numpy as np

from hive.config import Config
from hive.sim.engine import HiveEngine
from hive.sim.radio import swarm_connected


def _engine(n: int = 4) -> HiveEngine:
    cfg = Config()
    cfg.raw["swarm"]["n"] = n
    return HiveEngine(cfg)


def _goals_radio_connected(goals: list, range_m: float) -> bool:
    positions = {i: np.array([g[0], g[1], 0.8]) for i, g in enumerate(goals)}
    return swarm_connected(positions, range_m)


def test_idle_until_commanded():
    engine = _engine(4)
    for _ in range(200):
        engine.step()
    idle_reach = max(float(np.hypot(d.body.position[0], d.body.position[1])) for d in engine.drones)
    assert idle_reach < 16.0
    assert engine.world.mission.kind == "idle"
    engine.start_mission("seek")
    for _ in range(200):
        engine.step()
    seek_reach = max(float(np.hypot(d.body.position[0], d.body.position[1])) for d in engine.drones)
    assert seek_reach > idle_reach + 3.0
    assert engine.world.mission.kind in ("seek", "idle")


def test_seek_keeps_moving_when_nothing_is_found():
    engine = _engine(8)
    for tgt in engine.world.targets:
        tgt.position[:] = [1.0e6, 1.0e6, 0.8]
        tgt.discovered = False
    engine.start_mission("seek")
    for _ in range(120):
        engine.step()
    assert engine.world.mission.kind == "seek"
    far = 0.0
    speed = 0.0
    for d in engine.drones:
        if not d.body.alive:
            continue
        speed = max(speed, float(np.linalg.norm(d.body.velocity[:2])))
        if d.goal is not None:
            far = max(far, float(np.linalg.norm(d.goal[:2] - d.body.position[:2])))
    assert far > 3.0 or speed > 0.8


def test_seek_does_not_stall_with_a_hidden_target():
    engine = _engine(8)
    engine.configure_world(area_m2=2500, target_radius_m=1.0, n_obstacles=12)
    engine.world.targets[-1].position[:] = [48.0, 48.0, 0.8]
    engine.world.targets[-1].discovered = False
    engine.start_mission("seek")
    for _ in range(600):
        engine.step()
    assert engine.world.mission.kind == "seek"
    center = np.mean([d.body.position for d in engine.drones if d.body.alive], axis=0)
    assert float(np.hypot(center[0], center[1])) > 8.0


def test_resize_keeps_world_time_and_live_drones():
    engine = _engine(4)
    engine.start_mission("seek")
    for _ in range(30):
        engine.step()
    t = engine.time
    pos0 = engine.drones[0].body.position.copy()
    tgt0 = engine.world.targets[0].position.copy()
    engine.resize(7)
    assert engine.cfg.n == 7
    assert len(engine.drones) == 7
    assert engine.time == t
    assert np.allclose(engine.drones[0].body.position, pos0)
    assert np.allclose(engine.world.targets[0].position, tgt0)
    assert engine.world.mission.kind == "seek"
    engine.resize(5)
    assert len(engine.drones) == 5
    assert engine.drones[0].body.alive


def test_start_aborts_the_previous_mission():
    engine = _engine(4)
    engine.start_mission("seek")
    engine.start_mission("patrol")
    assert engine.world.mission.kind == "patrol"
    assert engine.world.mission.stack == []
    engine.abort_mission()
    assert engine.world.mission.kind == "idle"
    assert engine.world.mission.stack == []


def test_suspend_resume_then_abort_is_idle():
    engine = _engine(4)
    engine.start_mission("patrol")
    engine.suspend_mission()
    assert engine.world.mission.kind == "idle"
    engine.resume_mission()
    assert engine.world.mission.kind == "patrol"
    engine.abort_mission()
    assert engine.world.mission.kind == "idle"


def test_finished_mission_does_not_resume_a_killed_one():
    engine = _engine(4)
    engine.start_mission("seek")
    engine.start_mission("recon")
    assert engine.world.mission.kind == "recon"
    assert engine.world.mission.stack == []
    for tgt in engine.world.targets:
        tgt.discovered = False
    engine.world.mission.tick(engine)
    assert engine.world.mission.kind == "idle"


def test_seek_completes_when_all_found():
    engine = _engine(4)
    engine.start_mission("seek")
    for tgt in engine.world.targets:
        tgt.discovered = True
    engine.step()
    assert engine.world.mission.kind == "idle"


def test_patrol_splits_nearby_targets():
    engine = _engine(6)
    engine.configure_world(n_targets=2, n_obstacles=0, target_radius_m=1.0, area_m2=400)
    engine.world.targets[0].position[:] = [6.0, 6.0, 0.8]
    engine.world.targets[1].position[:] = [10.0, 6.0, 0.8]
    for tgt in engine.world.targets:
        tgt.discovered = True
    engine.start_mission("patrol")
    engine.step()
    claimed = {d.claimed_target for d in engine.drones if d.goal is not None}
    assert claimed == {0, 1}
    radio = float(engine.cfg.get("radio.range_m"))
    goals = [d.goal[:2] for d in engine.drones if d.goal is not None]
    assert _goals_radio_connected(goals, radio)


def test_every_flying_drone_walks_a_perimeter():
    engine = _engine(8)
    engine.configure_world(n_targets=2, n_obstacles=0, target_radius_m=2.0, area_m2=400)
    engine.world.targets[0].position[:] = [8.0, 8.0, 0.8]
    engine.world.targets[1].position[:] = [14.0, 8.0, 0.8]
    for tgt in engine.world.targets:
        tgt.discovered = True
    engine.start_mission("patrol")
    engine.step()
    flying = [d for d in engine.drones if d.body.airborne]
    assert len(flying) == 8
    rings = [t.position[:2] for t in engine.world.targets]
    for d in flying:
        assert d.goal is not None
        # Nobody is parked off the rings to carry a signal: every goal is a slot
        # on one of the perimeters.
        gaps = [abs(float(np.linalg.norm(d.goal[:2] - c)) - 2.0) for c in rings]
        assert min(gaps) < 0.05
    assert {d.claimed_target for d in flying} == {0, 1}
    # Two rings face their packs at each other, so the watch is one swarm.
    radio = float(engine.cfg.get("radio.range_m"))
    assert _goals_radio_connected([d.goal[:2] for d in flying], radio)


def test_the_watch_walks_out_of_touch_with_base():
    engine = _engine(6)
    engine.configure_world(n_targets=1, n_obstacles=0, target_radius_m=3.0, area_m2=2500)
    engine.world.targets[0].position[:] = [40.0, 40.0, 0.8]
    engine.world.targets[0].discovered = True
    engine.start_mission("patrol")
    radio = float(engine.cfg.get("radio.range_m"))
    ring = engine.world.targets[0].position[:2]
    reached = False
    for _ in range(1200):
        engine.step()
        near = [
            float(np.linalg.norm(d.body.position[:2] - ring))
            for d in engine.drones
            if d.body.airborne
        ]
        if near and min(near) < 5.0:
            reached = True
            break
    assert reached, "the watch never got out to the ring"
    metrics = engine.metrics()
    # Far past radio reach of the ground station, and none the worse for it.
    assert metrics["connected_to_gs"] < metrics["alive"]
    flying = {d.drone_id: d.body.position.copy() for d in engine.drones if d.body.airborne}
    assert metrics["largest_group"] >= max(len(flying) - 1, 1)
    assert swarm_connected(flying, radio * 2.0)
    assert engine.world.mission.kind == "patrol"


def test_a_charged_drone_is_met_where_it_was_promised():
    cfg = Config()
    cfg.raw["swarm"]["n"] = 4
    cfg.raw["crazyflie"]["flight_time_s"] = 40.0
    cfg.raw["crazyflie"]["charge_time_s"] = 40.0
    engine = HiveEngine(cfg)
    engine.configure_world(n_targets=1, n_obstacles=0, target_radius_m=3.0, area_m2=400)
    engine.world.targets[0].position[:] = [9.0, 9.0, 0.8]
    engine.world.targets[0].discovered = True
    engine.start_mission("patrol")
    plan = engine.world.patrol
    ring = engine.world.targets[0].position[:2]
    radio = float(engine.cfg.get("radio.range_m"))
    booked: dict[int, tuple] = {}
    pickups: list[tuple[float, float]] = []
    for _ in range(int(300.0 / engine.dt)):
        engine.step()
        for d in engine.drones:
            meet = plan.meet_of(d.drone_id)
            if meet is not None:
                booked[d.drone_id] = (meet.at_s, meet.point)
                continue
            if d.drone_id not in booked:
                continue
            _at_s, point = booked.pop(d.drone_id)
            if not d.body.airborne:
                continue
            peers = [
                float(np.linalg.norm(o.body.position - d.body.position))
                for o in engine.drones
                if o.drone_id != d.drone_id and o.body.airborne
            ]
            pickups.append((min(peers) if peers else 1.0e9, float(np.linalg.norm(point[:2] - ring))))
    assert booked or pickups, "nobody booked a way back before going for a charge"
    assert pickups, "nobody was ever picked up again"
    for gap, promised_at in pickups:
        # Picked up means back in radio touch, and the spot promised was a slot
        # on the perimeter rather than somewhere off the watch.
        assert gap <= radio
        assert abs(promised_at - 3.0) < 0.05
    assert all(d.body.alive for d in engine.drones)
    assert engine.world.mission.kind == "patrol"


def test_patrol_stays_until_aborted():
    engine = _engine(4)
    engine.world.targets[1].discovered = True
    engine.world.targets[2].discovered = True
    engine.start_mission("patrol")
    engine.world.targets[3].discovered = True
    engine.step()
    assert engine.world.mission.kind == "patrol"
    engine.abort_mission()
    assert engine.world.mission.kind == "idle"


def test_seek_spoke_stays_mesh_connected():
    engine = _engine(8)
    engine.start_mission("seek")
    engine.step()
    sweep = engine.world.sweep
    radio = float(engine.cfg.get("radio.range_m"))
    positions = {
        d.drone_id: np.array(sweep.waypoint(d.drone_id))[:2]
        for d in engine.drones
    }
    assert swarm_connected(positions, radio)
    gs = engine.world.ground_station[:2]
    stations = list(positions.values())
    assert len({round(float(np.linalg.norm(s - gs)), 1) for s in stations}) >= 4


def test_seek_spends_spare_drones_on_another_spoke():
    engine = _engine(8)
    engine.start_mission("seek")
    engine.step()
    sweep = engine.world.sweep
    assert sweep.spokes >= 2
    assert sweep.per * sweep.spacing >= sweep.mid_ray - sweep.spacing
    seats = {sweep.seat(d.drone_id)[0] for d in engine.drones}
    assert len(seats) == sweep.spokes
    bearings = {round(sweep.bearing(s), 3) for s in seats}
    assert len(bearings) == sweep.spokes


def test_seek_mesh_stays_connected_without_a_base_trail():
    engine = _engine(8)
    engine.configure_world(area_m2=2500, n_obstacles=0, target_radius_m=1.0)
    engine.start_mission("seek")
    radio = float(engine.cfg.get("radio.range_m"))
    for _ in range(240):
        engine.step()
    live = {d.drone_id: d.body.position.copy() for d in engine.drones if d.body.alive}
    assert swarm_connected(live, radio)


def test_seek_holds_one_sweep_direction():
    engine = _engine(8)
    engine.configure_world(n_obstacles=0)
    engine.start_mission("seek")
    flips = 0
    last = None
    samples = 0
    for _ in range(160):
        engine.step()
        east = 0
        west = 0
        for d in engine.drones:
            if d.goal is None:
                continue
            dx = d.goal[0] - d.body.position[0]
            if dx > 1.5:
                east += 1
            elif dx < -1.5:
                west += 1
        if east + west < 3:
            continue
        samples += 1
        sign = 1 if east >= west else -1
        if last is not None and sign != last:
            flips += 1
        last = sign
    assert samples > 20
    assert flips <= 1


def test_swarm_stays_radio_connected_on_seek():
    engine = _engine(8)
    engine.configure_world(area_m2=2500, n_obstacles=6, target_radius_m=1.0)
    engine.start_mission("seek")
    radio = float(engine.cfg.get("radio.range_m"))
    hits = 0
    for _ in range(320):
        engine.step()
        live = {d.drone_id: d.body.position.copy() for d in engine.drones if d.body.alive}
        if swarm_connected(live, radio):
            hits += 1
    assert hits / 320 > 0.9
    assert swarm_connected(
        {d.drone_id: d.body.position.copy() for d in engine.drones if d.body.alive},
        radio,
    )


def test_recon_maps_known_targets():
    engine = _engine(4)
    engine.world.targets[0].discovered = True
    engine.start_mission("recon")
    assert engine.world.mission.kind == "recon"
    engine.step()
    goals = [d.goal for d in engine.drones if d.goal is not None]
    assert goals
    assert any(d.claimed_target == 0 for d in engine.drones)


def test_recon_splits_over_targets_it_can_afford():
    engine = _engine(10)
    engine.configure_world(n_targets=4, n_obstacles=0, target_radius_m=1.0, area_m2=400)
    for tgt in engine.world.targets:
        tgt.discovered = True
    engine.start_mission("recon")
    engine.step()
    squads = engine.world.recon.squads
    assert len(squads) >= 2
    assert len({s.target_id for s in squads}) == len(squads)
    working = {d.claimed_target for d in engine.drones if d.claimed_target is not None}
    assert len(working) >= 2


def test_recon_squads_stay_mesh_connected():
    engine = _engine(8)
    engine.configure_world(n_targets=3, n_obstacles=8, target_radius_m=1.0, area_m2=900)
    for tgt in engine.world.targets:
        tgt.discovered = True
    engine.start_mission("recon")
    radio = float(engine.cfg.get("radio.range_m"))
    ticks = 0
    linked = 0
    while engine.world.mission.kind == "recon" and ticks < 400:
        engine.step()
        ticks += 1
        live = {d.drone_id: d.body.position.copy() for d in engine.drones if d.body.alive}
        if swarm_connected(live, radio):
            linked += 1
    assert ticks > 40
    assert linked / ticks > 0.75


def test_recon_covers_every_target_it_knows_about():
    engine = _engine(6)
    engine.configure_world(n_targets=3, n_obstacles=6, target_radius_m=1.0, area_m2=400)
    for tgt in engine.world.targets:
        tgt.discovered = True
    engine.start_mission("recon")
    for _ in range(900):
        engine.step()
        if engine.world.mission.kind != "recon":
            break
    assert all(tgt.completed for tgt in engine.world.targets)
    assert engine.world.mission.kind == "idle"
