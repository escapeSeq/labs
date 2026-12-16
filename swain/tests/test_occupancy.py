from hive.mind.merkle import MerkleStore
from hive.mind.occupancy import OccupancyGrid, merge_cell
from hive.types import Cell, VoxelState


def test_obstacle_outranks_unknown_and_empty():
    unknown = Cell(VoxelState.UNKNOWN, 1.0)
    empty = Cell(VoxelState.EMPTY, 2.0)
    obstacle = Cell(VoxelState.OBSTACLE, 1.5)
    assert merge_cell(unknown, empty).state == VoxelState.EMPTY
    assert merge_cell(empty, obstacle).state == VoxelState.OBSTACLE
    assert merge_cell(obstacle, empty).state == VoxelState.OBSTACLE


def test_newer_drone_position_wins():
    old = Cell(VoxelState.DRONE, 1.0, 3)
    new = Cell(VoxelState.DRONE, 2.0, 7)
    merged = merge_cell(old, new)
    assert merged.drone_id == 7
    assert merge_cell(new, old).drone_id == 7


def test_merkle_sends_only_changed_patches():
    grid = OccupancyGrid(0.4, 4.0)
    grid.mark(1.0, 1.0, 0.8, VoxelState.OBSTACLE, 1.0)
    store = MerkleStore(4)
    mine = store.digest_patches(grid, (1.0, 1.0, 0.8), 8.0)
    theirs = {origin: patch.digest for origin, patch in mine.items()}
    assert store.deltas(mine, theirs) == []
    grid.mark(1.2, 1.0, 0.8, VoxelState.EMPTY, 2.0)
    mine2 = store.digest_patches(grid, (1.0, 1.0, 0.8), 8.0)
    assert store.deltas(mine2, theirs)


def test_a_far_wall_still_leaves_in_the_patch():
    grid = OccupancyGrid(0.4, 4.0)
    grid.mark(20.0, 1.0, 0.8, VoxelState.OBSTACLE, 1.0)
    grid.mark(1.0, 1.0, 0.8, VoxelState.EMPTY, 1.0)
    dirty = grid.take_dirty((1.0, 1.0, 0.8), 8.0)
    assert any(c.state == VoxelState.OBSTACLE for c in dirty.values())
    leftover = grid.take_dirty((1.0, 1.0, 0.8), 8.0)
    assert leftover == {}


def test_hit_along_sees_the_mapped_wall():
    grid = OccupancyGrid(0.4, 4.0)
    grid.mark(8.0, 5.0, 0.8, VoxelState.OBSTACLE, 1.0)
    hit = grid.hit_along((4.0, 5.0, 0.8), (12.0, 5.0, 0.8), 12.0)
    assert hit is not None
    assert 3.0 < hit < 5.0
    assert grid.hit_along((4.0, 5.0, 0.8), (4.0, 12.0, 0.8), 12.0) is None
