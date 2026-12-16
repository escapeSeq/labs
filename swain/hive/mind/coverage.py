from __future__ import annotations

import math

from hive.mind.occupancy import OccupancyGrid, voxel_key
from hive.types import VoxelState


def coverage_resolution(radius: float, occ_res: float = 0.4, coarse: float = 2.0) -> float:
    """Sample spacing for a target disk. Shrinks with the radius so 1 m disks still have cells."""
    if radius <= 0.0:
        return max(occ_res, 0.1)
    return max(occ_res, min(coarse, radius / 4.0))


def disk_keys(
    center: tuple[float, float, float],
    radius: float,
    res: float,
    z: float,
    in_bounds,
    blocked,
) -> list[tuple[int, int, float]]:
    """Coverage samples on a horizontal disk. Obstacle interiors are skipped."""
    keys: list[tuple[int, int, float]] = []
    r2 = radius * radius
    n = int(math.ceil(radius / res))
    cx, cy, _ = voxel_key(center[0], center[1], z, res)
    for dx in range(-n, n + 1):
        for dy in range(-n, n + 1):
            x = (cx + dx) * res
            y = (cy + dy) * res
            if (x - center[0]) ** 2 + (y - center[1]) ** 2 > r2:
                continue
            if not in_bounds(x, y, z):
                continue
            if blocked(x, y, z):
                continue
            keys.append((cx + dx, cy + dy, z))
    return keys


def key_center(key: tuple[int, int, float], res: float) -> tuple[float, float, float]:
    return (key[0] * res, key[1] * res, key[2])


def cell_is_mapped(grid: OccupancyGrid, x: float, y: float, z: float) -> bool:
    k = voxel_key(x, y, z, grid.resolution)
    for ox, oy, oz in ((0, 0, 0), (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
        cell = grid.cells.get((k[0] + ox, k[1] + oy, k[2] + oz))
        if cell is not None and cell.state != VoxelState.UNKNOWN:
            return True
    return False


def mapped_fraction(grid: OccupancyGrid, keys: list[tuple[int, int, float]], res: float) -> float:
    if not keys:
        return 0.0
    hit = sum(1 for key in keys if cell_is_mapped(grid, *key_center(key, res)))
    return hit / len(keys)


def union_mapped_fraction(
    grids: list[OccupancyGrid], keys: list[tuple[int, int, float]], res: float
) -> float:
    if not keys:
        return 0.0
    hit = 0
    for key in keys:
        x, y, z = key_center(key, res)
        if any(cell_is_mapped(g, x, y, z) for g in grids):
            hit += 1
    return hit / len(keys)


def frontier_waypoint(
    grid: OccupancyGrid,
    keys: list[tuple[int, int, float]],
    res: float,
    pos: tuple[float, float, float],
    slot: int = 0,
    crew: int = 1,
) -> tuple[float, float, float] | None:
    """The cell this drone should go map next, spread over what is left.

    Ordering by distance and then stepping in by the drone's place in the
    crew hands the near work to whoever is nearest and sends the rest to
    the far side of the disk, so a crew peels the frontier apart instead of
    all chasing the same cell.
    """
    unknown: list[tuple[float, float, float]] = []
    for key in keys:
        p = key_center(key, res)
        if not cell_is_mapped(grid, *p):
            unknown.append(p)
    if not unknown:
        return None
    unknown.sort(key=lambda p: (p[0] - pos[0]) ** 2 + (p[1] - pos[1]) ** 2)
    if crew <= 1:
        return unknown[0]
    step = (max(slot, 0) % crew) * len(unknown) // crew
    return unknown[min(step, len(unknown) - 1)]
