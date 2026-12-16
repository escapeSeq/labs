from __future__ import annotations

import math

from hive.types import Cell, VoxelState


# Merge rank: Obstacle outranks everything except a fresher drone occupancy.
_RANK = {
    VoxelState.UNKNOWN: 0,
    VoxelState.EMPTY: 1,
    VoxelState.DRONE: 2,
    VoxelState.OBSTACLE: 3,
}


def voxel_key(x: float, y: float, z: float, res: float) -> tuple[int, int, int]:
    return (int(round(x / res)), int(round(y / res)), int(round(z / res)))


def voxel_center(key: tuple[int, int, int], res: float) -> tuple[float, float, float]:
    return (key[0] * res, key[1] * res, key[2] * res)


def merge_cell(local: Cell, incoming: Cell) -> Cell:
    """CRDT merge: Obstacle > Unknown; newer timestamp wins for drone positions."""
    if incoming.state == VoxelState.DRONE:
        if local.state != VoxelState.DRONE or incoming.ts >= local.ts:
            return Cell(VoxelState.DRONE, incoming.ts, incoming.drone_id)
        return local
    if local.state == VoxelState.DRONE and incoming.ts < local.ts:
        return local
    if _RANK[incoming.state] > _RANK[local.state]:
        return Cell(incoming.state, incoming.ts, incoming.drone_id)
    if incoming.state == local.state and incoming.ts > local.ts:
        return Cell(incoming.state, incoming.ts, incoming.drone_id)
    return local


class OccupancyGrid:
    """Sparse 3D occupancy grid. Only voxels near the drone are kept/synced."""

    def __init__(self, resolution: float, local_radius: float) -> None:
        self.resolution = resolution
        self.local_radius = local_radius
        self.cells: dict[tuple[int, int, int], Cell] = {}
        self.dirty: set[tuple[int, int, int]] = set()

    def set(self, key: tuple[int, int, int], cell: Cell) -> None:
        prev = self.cells.get(key)
        merged = merge_cell(prev, cell) if prev else cell
        changed = (
            prev is None
            or prev.state != merged.state
            or prev.drone_id != merged.drone_id
            or (merged.state == VoxelState.DRONE and prev.ts != merged.ts)
        )
        self.cells[key] = merged
        if changed:
            self.dirty.add(key)

    def take_dirty(self, pos: tuple[float, float, float], radius: float) -> dict[tuple[int, int, int], Cell]:
        """Hand off cells that neighbors need. Walls travel; the rest stay local.

        Empty and drone voxels are only useful next to the sender, but an
        obstacle another drone has not yet seen is the one thing worth shouting
        down the mesh, so those leave even when they sit outside the sync
        bubble.
        """
        out: dict[tuple[int, int, int], Cell] = {}
        leftover: set[tuple[int, int, int]] = set()
        r2 = radius * radius
        res = self.resolution
        for key in self.dirty:
            cell = self.cells.get(key)
            cx, cy, cz = voxel_center(key, res)
            near = (cx - pos[0]) ** 2 + (cy - pos[1]) ** 2 + (cz - pos[2]) ** 2 <= r2
            wall = cell is not None and cell.state == VoxelState.OBSTACLE
            if near or wall:
                out[key] = cell if cell is not None else self.cells[key]
            else:
                leftover.add(key)
        self.dirty = leftover
        return out

    def mark(self, x: float, y: float, z: float, state: VoxelState, ts: float, drone_id: int = -1) -> None:
        self.set(voxel_key(x, y, z, self.resolution), Cell(state, ts, drone_id))

    def merge_patch(self, patch: dict[tuple[int, int, int], Cell]) -> int:
        changed = 0
        for key, cell in patch.items():
            before = self.cells.get(key)
            self.set(key, cell)
            if before != self.cells[key]:
                changed += 1
        return changed

    def local_keys(self, pos: tuple[float, float, float], radius: float | None = None) -> list[tuple[int, int, int]]:
        r = radius if radius is not None else self.local_radius
        cx, cy, cz = voxel_key(*pos, self.resolution)
        span = int(round(r / self.resolution))
        keys: list[tuple[int, int, int]] = []
        for dx in range(-span, span + 1):
            for dy in range(-span, span + 1):
                for dz in range(-span, span + 1):
                    keys.append((cx + dx, cy + dy, cz + dz))
        return keys

    def export_patch(self, pos: tuple[float, float, float], radius: float) -> dict[tuple[int, int, int], Cell]:
        out: dict[tuple[int, int, int], Cell] = {}
        res = self.resolution
        for key, cell in self.cells.items():
            cx, cy, cz = voxel_center(key, res)
            if (cx - pos[0]) ** 2 + (cy - pos[1]) ** 2 + (cz - pos[2]) ** 2 <= radius * radius:
                out[key] = cell
        return out

    def occupied_snapshot(self, limit: int = 8000) -> list[dict]:
        items = []
        for key, cell in self.cells.items():
            if cell.state == VoxelState.UNKNOWN:
                continue
            items.append(
                {
                    "k": list(key),
                    "s": int(cell.state),
                    "id": cell.drone_id,
                }
            )
            if len(items) >= limit:
                break
        return items

    def known_count(self) -> int:
        return sum(1 for c in self.cells.values() if c.state != VoxelState.UNKNOWN)

    def hit_along(
        self,
        a: tuple[float, float, float] | list[float],
        b: tuple[float, float, float] | list[float],
        horizon: float = 12.0,
    ) -> float | None:
        """How far along a→b the first known wall sits, or None if the line is clear of what we have mapped."""
        ax, ay, az = float(a[0]), float(a[1]), float(a[2]) if len(a) > 2 else 0.8
        bx, by, bz = float(b[0]), float(b[1]), float(b[2]) if len(b) > 2 else az
        dx, dy, dz = bx - ax, by - ay, bz - az
        dist = math.hypot(dx, dy)
        if dist < 1e-6:
            return None
        look = min(dist, float(horizon))
        step = max(self.resolution * 0.5, 0.12)
        n = max(1, int(look / step))
        inv = 1.0 / dist
        for i in range(1, n + 1):
            t = look * i / n
            key = voxel_key(ax + dx * inv * t, ay + dy * inv * t, az + dz * inv * t, self.resolution)
            cell = self.cells.get(key)
            if cell is not None and cell.state == VoxelState.OBSTACLE:
                return t
        return None

    def nearest_obstacle(
        self, pos: tuple[float, float, float] | list[float], radius: float
    ) -> tuple[float, tuple[float, float, float] | None]:
        """Closest mapped wall within radius, as (range, point)."""
        px, py, pz = float(pos[0]), float(pos[1]), float(pos[2]) if len(pos) > 2 else 0.8
        best = float(radius)
        hit: tuple[float, float, float] | None = None
        res = self.resolution
        for key, cell in self.cells.items():
            if cell.state != VoxelState.OBSTACLE:
                continue
            cx, cy, cz = voxel_center(key, res)
            dist = math.sqrt((cx - px) ** 2 + (cy - py) ** 2 + (cz - pz) ** 2)
            if dist < best:
                best = dist
                hit = (cx, cy, cz)
        if hit is None:
            return 1.0e9, None
        return best, hit

    def nearby_obstacles(
        self, pos: tuple[float, float, float] | list[float], radius: float
    ) -> list[tuple[float, float, float]]:
        px, py, pz = float(pos[0]), float(pos[1]), float(pos[2]) if len(pos) > 2 else 0.8
        r2 = float(radius) * float(radius)
        res = self.resolution
        out: list[tuple[float, float, float]] = []
        for key, cell in self.cells.items():
            if cell.state != VoxelState.OBSTACLE:
                continue
            cx, cy, cz = voxel_center(key, res)
            if (cx - px) ** 2 + (cy - py) ** 2 + (cz - pz) ** 2 <= r2:
                out.append((cx, cy, cz))
        return out

    def scale_xy(self, scale: float) -> None:
        if abs(scale - 1.0) < 1e-9:
            return
        moved: dict[tuple[int, int, int], Cell] = {}
        for (x, y, z), cell in self.cells.items():
            moved[(int(round(x * scale)), int(round(y * scale)), z)] = cell
        self.cells = moved
        self.dirty = set(moved)
