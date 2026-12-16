import numpy as np

from hive.config import Config
from hive.mind.lanes import LaneBoard
from hive.mind.occupancy import voxel_key
from hive.sim.engine import HiveEngine
from hive.sim.world import Box
from hive.types import VoxelState


def test_a_working_lane_is_the_way_around():
    board = LaneBoard()
    pos = np.array([6.0, 5.0, 0.8])
    goal = np.array([12.0, 5.0, 0.8])
    via = np.array([9.0, 9.0, 0.8])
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

    assert blocked(pos, goal)
    board.offer(0, pos, via, goal, wall, 1.0)
    hop = board.around(pos, goal, blocked, 1.0)
    assert hop is not None
    assert abs(float(hop[1]) - 9.0) < 0.05
    assert not blocked(pos, hop)


def test_a_stale_lane_is_dropped():
    board = LaneBoard(expire_s=2.0)
    board.offer(0, [0, 0, 0.8], [4, 4, 0.8], [8, 0, 0.8], [4, 0, 0.8], 1.0)
    board.expire(4.0)
    assert board.lanes == {}


def test_a_wall_is_heard_before_it_is_seen():
    cfg = Config()
    cfg.raw["swarm"]["n"] = 3
    cfg.raw["world"]["n_obstacles"] = 0
    engine = HiveEngine(cfg)
    engine.world.obstacles = [Box(np.array([9.0, 2.0, 0.0]), np.array([11.0, 10.0, 3.0]))]
    hover = 0.8
    engine.drones[0].body.position[:] = [6.0, 6.0, hover]
    engine.drones[1].body.position[:] = [0.5, 6.0, hover]
    engine.drones[2].body.position[:] = [-6.0, 6.0, hover]
    for d in engine.drones:
        d.body.velocity[:] = 0.0
        d.body.takeoff(hover)
    engine.start_mission("seek")
    for _ in range(10):
        engine.step()
    rear = engine.drones[2]
    _dist, hit = rear.grid.nearest_obstacle(tuple(float(x) for x in rear.body.position), 30.0)
    assert hit is not None
    assert abs(hit[0] - 9.0) < 2.5
    # Still well outside its own ranger, so the wall arrived by radio.
    assert float(np.linalg.norm(rear.body.position[:2] - np.array([9.0, 6.0]))) > 5.0
    walls = sum(1 for c in rear.grid.cells.values() if c.state == VoxelState.OBSTACLE)
    assert walls >= 1


def test_a_heard_wall_blocks_the_straight_line():
    cfg = Config()
    cfg.raw["swarm"]["n"] = 2
    cfg.raw["world"]["n_obstacles"] = 0
    engine = HiveEngine(cfg)
    rear = engine.drones[1]
    key = voxel_key(9.0, 6.0, 0.8, rear.grid.resolution)
    rear.grid.mark(9.0, 6.0, 0.8, VoxelState.OBSTACLE, 1.0)
    assert key in rear.grid.cells
    pos = np.array([5.0, 6.0, 0.8])
    goal = np.array([14.0, 6.0, 0.8])
    rear.body.position[:] = pos
    assert rear._path_blocked(pos, goal)
    aside = np.array([5.0, 12.0, 0.8])
    assert not rear._path_blocked(pos, aside)
