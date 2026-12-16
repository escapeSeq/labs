import numpy as np

from hive.config import Config
from hive.mind.escape import (
    blocked_toward,
    closest_obstacle,
    peer_detour,
    start_escape,
    step_escape,
)
from hive.sim.engine import HiveEngine
from hive.sim.radio import largest_group, swarm_connected
from hive.sim.world import Box


class _Box:
    def __init__(self, lo, hi) -> None:
        self.lo = np.array(lo, dtype=float)
        self.hi = np.array(hi, dtype=float)

    def distance(self, p):
        clamped = np.minimum(np.maximum(p, self.lo), self.hi)
        return float(np.linalg.norm(p - clamped))

    def closest_point(self, p):
        return np.minimum(np.maximum(p, self.lo), self.hi)


def test_blocked_when_goal_is_through_the_box():
    box = _Box([2.0, 0.0, 0.0], [4.0, 2.0, 2.0])
    pos = np.array([1.4, 1.0, 0.8])
    _b, dist, hit = closest_obstacle([box], pos)
    assert dist < 0.7
    assert blocked_toward(pos, np.array([5.0, 1.0, 0.8]), hit, dist)
    assert not blocked_toward(pos, np.array([0.2, 1.0, 0.8]), hit, dist)


def test_escape_retreats_along_own_trail():
    pos = np.array([6.0, 5.0, 0.8])
    closest = np.array([8.0, 5.0, 0.8])
    flock = np.array([4.0, 5.0, 0.8])
    trail = [
        np.array([4.0, 5.0, 0.8]),
        np.array([5.0, 5.0, 0.8]),
        np.array([6.0, 5.0, 0.8]),
    ]

    def raycast(_p, direction):
        return 2.6

    def clamp(p):
        return p

    state = start_escape(pos, closest, 0.0, flock, raycast, 0.4, trail_len=len(trail))
    assert state.phase == "retreat"
    nxt, wp = step_escape(state, pos, 0.1, flock, 0.4, clamp, trail=trail)
    assert nxt is not None and nxt.phase == "retreat"
    assert float(wp[0]) < pos[0]


def test_escape_backs_up_then_slides_around():
    pos = np.array([1.4, 1.0, 0.8])
    closest = np.array([2.0, 1.0, 0.8])
    flock = np.array([5.0, 1.0, 0.8])

    def raycast(_p, direction):
        return 2.6 if direction[1] >= 0 else 0.4

    def clamp(p):
        return p

    state = start_escape(pos, closest, 0.0, flock, raycast, 0.4)
    assert state.phase == "back"
    nxt, wp = step_escape(state, pos, 0.1, flock, 0.4, clamp)
    assert nxt is not None and nxt.phase == "back"
    assert wp[0] < pos[0]
    nxt, wp = step_escape(nxt, pos, 0.8, flock, 1.2, clamp)
    assert nxt is not None and nxt.phase == "slide"
    assert abs(wp[1] - pos[1]) > 0.5


def test_a_peer_past_the_wall_becomes_the_way_around():
    wall = _Box([8.0, 0.0, 0.0], [10.0, 7.0, 3.0])

    def blocked(a, b, horizon=12.0):
        del horizon
        for t in np.linspace(0.0, 1.0, 60):
            if wall.distance(a + (b - a) * t) < 1e-9:
                return True
        return False

    pos = np.array([6.0, 5.0, 0.8])
    goal = np.array([12.0, 5.0, 0.8])
    assert blocked(pos, goal)
    ahead = np.array([9.0, 9.0, 0.8])
    hop = peer_detour(pos, goal, [ahead], blocked)
    assert hop is not None
    assert np.allclose(hop[:2], ahead[:2])
    behind = np.array([5.0, 4.0, 0.8])
    assert peer_detour(pos, goal, [behind], blocked) is None


def _linked_to_base(engine, radio: float) -> bool:
    nodes = {d.drone_id: d.body.position.copy() for d in engine.drones if d.body.alive}
    nodes[-1] = engine.world.ground_station.copy()
    linked = {-1}
    grew = True
    while grew:
        grew = False
        for did, pos in nodes.items():
            if did in linked:
                continue
            if any(float(np.linalg.norm((pos - nodes[o])[:2])) <= radio for o in linked):
                linked.add(did)
                grew = True
    return len(linked) == len(nodes)


def test_a_wall_does_not_strand_a_drone():
    cfg = Config()
    cfg.raw["swarm"]["n"] = 4
    cfg.raw["world"]["n_obstacles"] = 0
    engine = HiveEngine(cfg)
    wall = Box(np.array([8.0, 2.0, 0.0]), np.array([10.0, 12.0, 3.0]))
    engine.world.obstacles = [wall]
    hover = 0.8
    for i, d in enumerate(engine.drones[:3]):
        d.body.position[:] = [5.5, 5.0 + i * 0.9, hover]
        d.body.velocity[:] = 0.0
        d.body.takeoff(hover)
    engine.drones[3].body.position[:] = [12.2, 6.2, hover]
    engine.drones[3].body.velocity[:] = 0.0
    engine.drones[3].body.takeoff(hover)
    engine.start_mission("seek")
    radio = float(engine.cfg.get("radio.range_m"))
    ticks = 0
    linked = 0
    reach = 0.0
    while engine.world.mission.kind == "seek" and ticks < 500:
        engine.step()
        ticks += 1
        live = {d.drone_id: d.body.position.copy() for d in engine.drones if d.body.alive}
        if largest_group(live, radio) >= 3:
            linked += 1
        reach = max(
            reach,
            max(float(np.linalg.norm(d.body.position[:2])) for d in engine.drones if d.body.alive),
        )
    assert ticks > 50
    assert linked / ticks > 0.45
    live = {d.drone_id: d.body.position.copy() for d in engine.drones if d.body.alive}
    assert largest_group(live, radio) >= 3
    assert reach > 12.0
    assert wall.distance(engine.drones[3].body.position) > 0.4


def test_a_long_wall_does_not_stop_the_sweep():
    cfg = Config()
    cfg.raw["swarm"]["n"] = 4
    cfg.raw["world"]["n_obstacles"] = 0
    engine = HiveEngine(cfg)
    wall = Box(np.array([8.0, 2.0, 0.0]), np.array([10.0, 11.0, 3.0]))
    engine.world.obstacles = [wall]
    hover = 0.8
    for i, d in enumerate(engine.drones):
        d.body.position[:] = [5.0, 5.0 + i * 0.8, hover]
        d.body.velocity[:] = 0.0
        d.body.takeoff(hover)
    engine.start_mission("seek")
    through = {d.drone_id: False for d in engine.drones}
    far = 0.0
    for _ in range(400):
        engine.step()
        for d in engine.drones:
            if d.body.position[0] > 10.2 or d.body.position[1] > 11.5:
                through[d.drone_id] = True
            far = max(far, float(d.body.position[0]))
    # Every drone works the far side; nobody is parked near base to hold a link.
    assert sum(through.values()) >= len(engine.drones) - 1
    assert far > 12.0
    for d in engine.drones:
        assert wall.distance(d.body.position) > 0.3
