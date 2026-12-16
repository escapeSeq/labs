import numpy as np

from hive.config import Config
from hive.sim.engine import HiveEngine


def test_engine_scales_and_steps():
    cfg = Config()
    cfg.raw["swarm"]["n"] = 3
    engine = HiveEngine(cfg)
    for _ in range(40):
        engine.step()
    snap = engine.snapshot()
    assert snap["n"] == 3
    assert snap["metrics"]["alive"] == 3
    assert abs(snap["world"]["size"][0] - snap["world"]["size"][1]) < 1e-9
    assert snap["metrics"]["on_pad"] == 3
    assert not any(d["airborne"] for d in snap["drones"])
    engine.resize(5)
    assert engine.cfg.n == 5
    engine.fail(0)
    assert not engine.drones[0].body.alive


def test_n_bounds():
    cfg = Config()
    engine = HiveEngine(cfg)
    try:
        engine.resize(2)
        assert False
    except ValueError:
        pass


def test_small_swarm_stays_alive():
    cfg = Config()
    cfg.raw["swarm"]["n"] = 6
    engine = HiveEngine(cfg)
    for _ in range(80):
        engine.step()
    metrics = engine.metrics()
    assert metrics["alive"] == 6
    assert metrics["mapped_voxels"] > 0
    assert metrics["mean_battery"] > 0.9
    snap = engine.snapshot()
    assert snap["leader"] is None
    assert all(d["role"] in ("drone", "relay") for d in snap["drones"])
    assert snap["occupancy_source"] == "global"
    assert snap["world"]["obstacles"]
    assert snap["occupancy"]


def test_search_leaves_the_corner():
    cfg = Config()
    cfg.raw["swarm"]["n"] = 4
    engine = HiveEngine(cfg)
    engine.start_mission("seek")
    for _ in range(400):
        engine.step()
    reach = max(float(np.hypot(d.body.position[0], d.body.position[1])) for d in engine.drones)
    assert reach > 7.5


def test_world_sliders_keep_swarm():
    cfg = Config()
    cfg.raw["swarm"]["n"] = 4
    engine = HiveEngine(cfg)
    engine.start_mission("seek")
    for _ in range(20):
        engine.step()
    t = engine.time
    pos0 = engine.drones[0].body.position.copy()
    engine.configure_world(n_targets=6, n_obstacles=30, target_radius_m=35.0)
    assert engine.time == t
    assert np.allclose(engine.drones[0].body.position, pos0)
    assert len(engine.world.targets) == 6
    assert len(engine.world.obstacles) == 30
    snap = engine.snapshot()
    assert snap["world"]["n_targets"] == 6
    assert snap["world"]["n_obstacles"] == 30
    assert snap["world"]["target_radius_m"] == 35.0
    engine.configure_world(n_targets=2, n_obstacles=10)
    assert len(engine.world.targets) == 2
    assert len(engine.world.obstacles) == 10
    assert engine.world.mission.kind == "seek"


def test_map_area_stays_square():
    cfg = Config()
    cfg.raw["swarm"]["n"] = 4
    engine = HiveEngine(cfg)
    assert abs(float(engine.world.size[0]) - float(engine.world.size[1])) < 1e-9
    engine.configure_world(area_m2=100)
    assert abs(float(engine.world.size[0]) ** 2 - 100.0) < 1e-6
    assert abs(float(engine.world.size[0]) - float(engine.world.size[1])) < 1e-9
    snap = engine.snapshot()
    assert abs(snap["world"]["area_m2"] - 100.0) < 1e-6
    engine.configure_world(area_m2=900)
    assert abs(float(engine.world.size[0]) - 30.0) < 1e-6
    assert engine.world.size[0] == engine.world.size[1]
    engine.configure_world(area_m2=2500, target_radius_m=1.0)
    assert abs(float(engine.world.size[0]) - 50.0) < 1e-6
    assert engine.cfg.get("mission.complete_radius_m") == 1.0


def test_cruise_covers_ground_without_killing_the_pack():
    cfg = Config()
    cfg.raw["swarm"]["n"] = 4
    engine = HiveEngine(cfg)
    engine.start_mission("seek")
    for _ in range(400):
        engine.step()
    reach = max(float(np.hypot(d.body.position[0], d.body.position[1])) for d in engine.drones)
    side = float(engine.world.size[0])
    assert reach > min(12.0, side * 0.35)
    assert engine.metrics()["mean_battery"] > 0.85
