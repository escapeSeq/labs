from hive.config import Config
from hive.mind.coverage import (
    coverage_resolution,
    disk_keys,
    mapped_fraction,
    union_mapped_fraction,
)
from hive.mind.occupancy import OccupancyGrid
from hive.sim.world import World
from hive.types import VoxelState


def test_disk_skips_blocked_and_counts_mapped():
    keys = disk_keys(
        (10.0, 10.0, 0.8),
        6.0,
        2.0,
        0.8,
        lambda x, y, z: 0 <= x <= 40 and 0 <= y <= 40,
        lambda x, y, z: False,
    )
    assert keys
    grid = OccupancyGrid(0.4, 8.0)
    assert mapped_fraction(grid, keys, 2.0) == 0.0
    for key in keys:
        grid.mark(key[0] * 2.0, key[1] * 2.0, key[2], VoxelState.EMPTY, 1.0)
    assert mapped_fraction(grid, keys, 2.0) == 1.0


def test_empty_keys_are_unmapped():
    grid = OccupancyGrid(0.4, 8.0)
    assert mapped_fraction(grid, [], 0.4) == 0.0
    assert union_mapped_fraction([grid], [], 0.4) == 0.0


def test_small_radius_uses_occupancy_spacing():
    res = coverage_resolution(1.0, 0.4, 2.0)
    assert res == 0.4
    keys = disk_keys(
        (11.3, 7.7, 0.8),
        1.0,
        res,
        0.8,
        lambda x, y, z: True,
        lambda x, y, z: False,
    )
    assert len(keys) >= 8
    grid = OccupancyGrid(0.4, 8.0)
    assert mapped_fraction(grid, keys, res) == 0.0


def test_union_coverage_is_not_a_local_max():
    res = 0.4
    keys = [(0, 0, 0.8), (10, 0, 0.8)]
    a = OccupancyGrid(0.4, 8.0)
    b = OccupancyGrid(0.4, 8.0)
    a.mark(0.0, 0.0, 0.8, VoxelState.EMPTY, 1.0)
    b.mark(4.0, 0.0, 0.8, VoxelState.EMPTY, 1.0)
    assert mapped_fraction(a, keys, res) == 0.5
    assert mapped_fraction(b, keys, res) == 0.5
    assert union_mapped_fraction([a, b], keys, res) == 1.0


def test_world_default_disks_start_unmapped():
    world = World(Config())
    assert world.coverage_res == 0.4
    for tgt in world.targets:
        assert len(tgt.coverage_keys) >= 8
        assert tgt.coverage_frac == 0.0
