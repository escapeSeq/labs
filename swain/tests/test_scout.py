import numpy as np

from hive.config import Config
from hive.mind.lanes import LaneBoard
from hive.mind.scout import WallAlert, behind, scout_gate
from hive.sim.engine import HiveEngine
from hive.sim.world import Box


def test_behind_is_on_the_trail_not_beside():
    toward = np.array([1.0, 0.0])
    from_pos = (10.0, 5.0, 0.8)
    assert behind(np.array([6.0, 5.0, 0.8]), from_pos, toward)
    assert not behind(np.array([14.0, 5.0, 0.8]), from_pos, toward)
    assert not behind(np.array([10.0, 9.0, 0.8]), from_pos, toward)


def test_scout_gate_finds_a_lateral_opening():
    pos = np.array([5.0, 5.0, 0.8])
    goal = np.array([14.0, 5.0, 0.8])
    wall = np.array([9.0, 5.0, 0.8])

    def blocked(a, b, horizon=12.0):
        del horizon
        axy = np.asarray(a, dtype=float)[:2]
        bxy = np.asarray(b, dtype=float)[:2]
        for t in np.linspace(0.0, 1.0, 40):
            p = axy + (bxy - axy) * t
            if 8.0 <= p[0] <= 10.0 and 0.0 <= p[1] <= 7.0:
                return True
        return False

    gate = scout_gate(pos, goal, wall, blocked, 0.8)
    assert gate is not None
    assert float(gate[1]) > 7.0
    assert not blocked(pos, gate)
    assert not blocked(gate, goal)


def test_a_rear_drone_scouts_a_lane_for_the_pack():
    cfg = Config()
    cfg.raw["swarm"]["n"] = 3
    cfg.raw["world"]["n_obstacles"] = 0
    engine = HiveEngine(cfg)
    engine.world.obstacles = [Box(np.array([9.0, 2.0, 0.0]), np.array([11.0, 10.0, 3.0]))]
    hover = 0.8
    front = engine.drones[0]
    mid = engine.drones[1]
    rear = engine.drones[2]
    front.body.position[:] = [7.5, 5.0, hover]
    mid.body.position[:] = [3.0, 5.0, hover]
    rear.body.position[:] = [-1.0, 5.0, hover]
    for d in engine.drones:
        d.body.velocity[:] = 0.0
        d.body.takeoff(hover)
    engine.start_mission("seek")
    for _ in range(12):
        engine.step()
    assert rear._wall_alert is not None
    assert rear._wall_alert.alive(engine.time)
    assert behind(rear.body.position, rear._wall_alert.from_pos, rear._wall_alert.toward)
    lanes = rear.lanes.snapshot(engine.time)
    assert len(lanes) >= 1


def test_a_rear_drone_lane_reaches_a_blocked_front_drone():
    board = LaneBoard()
    pos = np.array([6.0, 5.0, 0.8])
    goal = np.array([14.0, 5.0, 0.8])
    wall = np.array([9.0, 5.0, 0.8])

    def blocked(a, b, horizon=12.0):
        del horizon
        axy = np.asarray(a, dtype=float)[:2]
        bxy = np.asarray(b, dtype=float)[:2]
        for t in np.linspace(0.0, 1.0, 40):
            p = axy + (bxy - axy) * t
            if 8.0 <= p[0] <= 10.0 and 0.0 <= p[1] <= 7.0:
                return True
        return False

    gate = scout_gate(pos, goal, wall, blocked, 0.8)
    assert gate is not None
    board.offer(2, pos, gate, goal, wall, 1.0)
    front = np.array([7.5, 5.0, 0.8])
    hop = board.around(front, goal, blocked, 1.0, max_hop=12.0)
    assert hop is not None
    assert not blocked(front, hop)


def test_wall_alert_expires():
    alert = WallAlert(0, (0.0, 0.0, 0.8), (1.0, 0.0), (9.0, 5.0, 0.8), 1.0, expire_s=2.0)
    assert alert.alive(2.5)
    assert not alert.alive(3.5)
