import numpy as np

from hive.config import Config
from hive.mind.vision import blocks_path, camera_sweep, look_yaw
from hive.sim.engine import HiveEngine
from hive.sim.world import Box


def test_camera_sees_box_ahead():
    def raycast(_pos, direction, _rng):
        return 1.5 if direction[0] > 0.7 else None

    best, rays = camera_sweep(raycast, np.array([0.0, 0.0, 0.8]), 0.0, 4.0)
    assert best is not None
    assert best[0] == 1.5
    assert len(rays) == 7


def test_blocks_path_only_when_on_the_way():
    pos = np.array([0.0, 0.0, 0.8])
    hit = np.array([2.0, 0.0, 0.8])
    assert blocks_path(pos, np.array([4.0, 0.0, 0.8]), hit, 2.0)
    assert not blocks_path(pos, np.array([-4.0, 0.0, 0.8]), hit, 2.0)


def test_look_yaw_faces_the_goal():
    assert abs(look_yaw(0.0, np.array([0.0, 0.0, 0.8]), np.array([0.0, 3.0, 0.8])) - np.pi / 2) < 1e-6


def test_vision_starts_a_go_around():
    cfg = Config()
    cfg.raw["swarm"]["n"] = 3
    cfg.raw["world"]["n_obstacles"] = 0
    engine = HiveEngine(cfg)
    engine.world.obstacles = [Box(np.array([8.0, 4.0, 0.0]), np.array([10.0, 8.0, 3.0]))]
    drone = engine.drones[0]
    drone.body.position[:] = [5.0, 6.0, 0.8]
    drone.goal = np.array([14.0, 6.0, 0.8])
    drone.sense(0.0)
    assert drone._vision is not None
    assert drone.vision_hits
    wp = drone._tick_escape(0.1, [np.array([5.0, 6.0, 0.8])])
    assert drone._escape is not None
    assert wp is not None
    assert abs(wp[1] - 6.0) > 0.3 or wp[0] < 5.0
