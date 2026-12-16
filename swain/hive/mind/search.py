from __future__ import annotations

import math

import numpy as np

from hive.sim.radio import swarm_connected


def fit_search_lane(side: float, n_drones: int, max_lane: float = 8.0) -> float:
    """Lane width that still gives every airframe a distinct first row."""
    usable = max(float(side) - 2.0, 4.0)
    cap = max(float(max_lane), 1.5)
    n_lanes = max(int(max(n_drones, 1)), int(math.ceil(usable / cap)))
    n_lanes = max(n_lanes, 2)
    return max(1.5, min(cap, usable / n_lanes))


def rect_ray_m(px: float, py: float, sx: float, sy: float, theta: float) -> float:
    """Floor left in front of (px, py) along theta before the wall."""
    cx = math.cos(theta)
    cy = math.sin(theta)
    best = float("inf")
    if cx > 1e-9:
        best = min(best, (sx - px) / cx)
    elif cx < -1e-9:
        best = min(best, -px / cx)
    if cy > 1e-9:
        best = min(best, (sy - py) / cy)
    elif cy < -1e-9:
        best = min(best, -py / cy)
    if best == float("inf"):
        return 0.0
    return max(0.0, best)


def _longest_run(flags: list[bool]) -> tuple[int, int]:
    """Longest circular run of True as (start, count)."""
    n = len(flags)
    if n == 0 or all(flags):
        return (0, n)
    best = (0, 0)
    for start in range(n):
        if not flags[start] or flags[(start - 1) % n]:
            continue
        count = 0
        while count < n and flags[(start + count) % n]:
            count += 1
        if count > best[1]:
            best = (start, count)
    return best


class LawnmowerSearch:
    """Boustrophedon coverage. Each drone owns every Nth lane.

    A waypoint is the far end of the current clear stretch — a full row,
    not a short hop — so the plant can cruise instead of stop-and-go.
    Cleared target disks are skipped so the swarm resumes on the previous
    50 m border and works outward. An empty pass reverses and keeps going;
    the swarm does not park because it found nothing.
    """

    def __init__(
        self,
        drone_id: int,
        n_drones: int,
        size_xy: tuple[float, float],
        lane: float,
        hover: float,
        step: float,
    ) -> None:
        self.drone_id = drone_id
        self.n_drones = max(n_drones, 1)
        self.sx, self.sy = size_xy
        self.lane = max(lane, 1.5)
        self.hover = hover
        self.step = max(step, 1.5)
        self.shift = 0
        self.going_east = True
        self._fit_lanes()
        self.row = self.drone_id % self.n_lanes
        self.x = self._start_x()

    def _fit_lanes(self) -> None:
        span = max(self.sy - 1.0 - self.lane * 0.5, self.lane)
        self.n_lanes = max(1, int(math.floor(span / self.lane)) + 1)
        self.step = min(self.step, max(1.5, self.lane))

    def retune(
        self,
        n_drones: int,
        size_xy: tuple[float, float],
        lane: float | None = None,
        drone_id: int | None = None,
    ) -> None:
        old_n = self.n_drones
        old_id = self.drone_id
        if drone_id is not None:
            self.drone_id = int(drone_id)
        self.n_drones = max(n_drones, 1)
        self.sx, self.sy = size_xy
        if lane is not None:
            self.lane = max(lane, 1.5)
        self._fit_lanes()
        if self.drone_id != old_id or self.n_drones != old_n:
            self.row = self.drone_id % self.n_lanes
        else:
            self.row = self.row % self.n_lanes
        self.x = min(max(self.x, self.lane * 0.5), self.sx - self.lane * 0.5)

    def _y_of(self, row: int) -> float:
        return min(max(self.lane * 0.5 + row * self.lane, 1.0), self.sy - 1.0)

    def _y(self) -> float:
        return self._y_of(self.row)

    def _start_x(self) -> float:
        return self.lane * 0.5 if self.going_east else self.sx - self.lane * 0.5

    def _pass_end(self) -> float:
        return self.sx - self.lane * 0.5 if self.going_east else self.lane * 0.5

    def _inside_cleared(self, x: float, y: float, disks: list[tuple[float, float, float]]) -> bool:
        for cx, cy, radius in disks:
            if (x - cx) ** 2 + (y - cy) ** 2 <= radius * radius:
                return True
        return False

    def advance(self) -> None:
        nxt = self.row + self.n_drones
        if nxt >= self.n_lanes:
            self.going_east = not self.going_east
            self.shift = 1 - self.shift if self.n_lanes > 1 else 0
            self.row = (self.drone_id + self.shift) % self.n_lanes
        else:
            self.row = nxt
            self.going_east = not self.going_east
        self.x = self._start_x()

    def waypoint(self, disks: list[tuple[float, float, float]]) -> tuple[float, float, float]:
        for _ in range(max(400, self.n_lanes * 4)):
            y = self._y()
            end = self._pass_end()
            step = self.step if self.going_east else -self.step
            x = self.x
            last: float | None = None
            while (self.going_east and x <= end + 1e-6) or (not self.going_east and x >= end - 1e-6):
                if not self._inside_cleared(x, y, disks):
                    last = x
                elif last is not None:
                    break
                x += step
            if last is not None:
                return (last, y, self.hover)
            self.advance()
        return (self._pass_end(), self._y(), self.hover)

    def start_on_border(self, cx: float, cy: float, radius: float) -> None:
        """Snap to this drone's next lane that kisses the cleared disk, facing out."""
        best: tuple[float, int, float, bool] | None = None
        k = self.drone_id % self.n_lanes
        seen = 0
        while seen < self.n_lanes:
            y = self._y_of(k)
            dy = y - cy
            if abs(dy) <= radius:
                dx = math.sqrt(max(radius * radius - dy * dy, 0.0))
                for x, east in ((cx + dx, True), (cx - dx, False)):
                    if 1.0 < x < self.sx - 1.0:
                        outward = abs(x - cx) + abs(y - cy)
                        if best is None or outward > best[0]:
                            best = (outward, k, x, east)
            k = (k + self.n_drones) % self.n_lanes
            seen += 1
            if self.n_drones >= self.n_lanes:
                break
        if best is None:
            self.row = self.drone_id % self.n_lanes
            self.going_east = True
            self.x = self._start_x()
            return
        _, self.row, self.x, self.going_east = best


WEDGE_STEPS = 72


class ChainSweep:
    """Spokes of drones pivoting on the ground station.

    A spoke is a trail of stations running from base out to the far wall,
    spaced for radio rather than for sensor overlap. Only as many drones as
    that trail needs go on one spoke; every spare drone opens another spoke
    on its own slice of the floor, so the swarm fans out instead of queueing
    up on one line.

    Each spoke turns like a radar hand through its own sector and reverses
    at the ends. Turning waits on the spoke being formed and peer-linked,
    not on a trail back to base — the swarm can sweep well out of GS range.
    """

    def __init__(
        self,
        n: int,
        size_xy: tuple[float, float],
        base: tuple[float, float],
        hover: float,
        radio_m: float = 8.0,
        reach_m: float = 4.0,
        tip_mps: float = 1.5,
    ) -> None:
        self.n = max(int(n), 1)
        self.live = self.n
        self.sx, self.sy = (float(size_xy[0]), float(size_xy[1]))
        self.base = (float(base[0]), float(base[1]))
        self.hover = float(hover)
        self.radio_m = max(float(radio_m), 2.0)
        self.reach_m = max(float(reach_m), 1.0)
        self.tip_mps = max(float(tip_mps), 0.2)
        self.order: list[int] = list(range(self.n))
        self.u = 0.0
        self.dir = 1
        self.passes = 0
        self.stretch = 1.0
        self._stall = 0
        self._fit()

    def _fit(self) -> None:
        self.pivot = (
            min(max(self.base[0], 0.0), self.sx),
            min(max(self.base[1], 0.0), self.sy),
        )
        wedge = 2.0 * math.pi / WEDGE_STEPS
        rays = [
            rect_ray_m(self.pivot[0], self.pivot[1], self.sx, self.sy, i * wedge)
            for i in range(WEDGE_STEPS)
        ]
        self.max_ray = max(max(rays), 1.0)
        start, count = _longest_run([r >= 0.35 * self.max_ray for r in rays])
        self.full = count >= WEDGE_STEPS
        self.a_lo = start * wedge
        self.span = 2.0 * math.pi if self.full else max(count - 1, 1) * wedge
        inside = sorted(rays[(start + i) % WEDGE_STEPS] for i in range(max(count, 1)))
        self.mid_ray = max(inside[len(inside) // 2], 1.0)
        # Stations only have to hold radio, not overlap sensors, so they sit
        # near the hop limit. A little slack is still kept back: a drone that
        # lags around a crate would otherwise snap the trail behind it.
        self.hard = min(self.radio_m * 0.85, self.reach_m * 1.8)
        self.tight = min(self.radio_m * 0.7, self.reach_m * 1.8)
        self._respace()

    def _respace(self) -> None:
        """Size the trail, then spend whatever is spare on more spokes."""
        self.spacing = min(self.tight * self.stretch, self.hard)
        need = max(1, int(math.ceil(self.mid_ray / self.spacing)))
        self.spokes = max(1, min(self.live // need, WEDGE_STEPS // 4))
        self.per = max(1, self.live // self.spokes)
        self.spacing = max(1.5, min(self.spacing, self.max_ray / self.per))
        self.sector = self.span / self.spokes
        self.u = min(max(self.u, 0.0), self.sector)

    def _reach_further(self) -> None:
        """A whole wedge swept and still hunting: buy reach with some slack."""
        if self.spacing >= self.hard - 1e-9:
            return
        self.stretch *= 1.25
        self._respace()

    def retune(
        self,
        n: int,
        size_xy: tuple[float, float],
        base: tuple[float, float] | None = None,
        radio_m: float | None = None,
    ) -> None:
        self.n = max(int(n), 1)
        self.live = self.n
        self.sx, self.sy = (float(size_xy[0]), float(size_xy[1]))
        if base is not None:
            self.base = (float(base[0]), float(base[1]))
        if radio_m is not None:
            self.radio_m = max(float(radio_m), 2.0)
        self._fit()

    def reset(self) -> None:
        self.u = 0.0
        self.dir = 1
        self.passes = 0
        self.stretch = 1.0
        self._stall = 0
        self._respace()

    def ray_len(self, theta: float) -> float:
        return rect_ray_m(self.pivot[0], self.pivot[1], self.sx, self.sy, theta)

    def rank(self, drone_id: int) -> int:
        try:
            return self.order.index(int(drone_id))
        except ValueError:
            return int(drone_id) % max(self.live, 1)

    def seat(self, drone_id: int) -> tuple[int, int]:
        """Which spoke this drone rides, and how far out along it."""
        rank = self.rank(drone_id)
        spoke = min(rank // self.per, self.spokes - 1)
        return spoke, rank - spoke * self.per

    def bearing(self, spoke: int) -> float:
        return self.a_lo + spoke * self.sector + self.u

    def tip_m(self) -> float:
        return self.spacing * self.per

    def waypoint(self, drone_id: int) -> tuple[float, float, float]:
        spoke, out = self.seat(drone_id)
        theta = self.bearing(spoke)
        # Station radius is fixed so a spoke only turns. Letting it breathe
        # with the wall distance would spend the outer drones' speed on radial
        # travel and stretch the links.
        want = self.spacing * (out + 1)
        r = min(want, max(self.ray_len(theta) - 0.7, 1.0))
        x = self.pivot[0] + r * math.cos(theta)
        y = self.pivot[1] + r * math.sin(theta)
        return (
            min(max(x, 0.4), self.sx - 0.4),
            min(max(y, 0.4), self.sy - 0.4),
            self.hover,
        )

    def formed(self, poses: list[tuple[int, object]]) -> bool:
        """Most of the spoke is standing on station."""
        if not poses:
            return False
        tol = max(1.6, self.spacing * 0.5)
        on = 0
        for did, pos in poses:
            wx, wy, _z = self.waypoint(did)
            if math.hypot(float(pos[0]) - wx, float(pos[1]) - wy) <= tol:
                on += 1
        return on >= max(1, int(math.ceil(0.6 * len(poses))))

    def linked(self, poses: list[tuple[int, object]]) -> bool:
        """Every drone on the spoke can still reach every other by radio."""
        if len(poses) <= 1:
            return True
        hop = self.radio_m * 0.95
        positions = {
            int(did): np.array([float(pos[0]), float(pos[1]), 0.0])
            for did, pos in poses
        }
        return swarm_connected(positions, hop)

    def tick(self, poses: list[tuple[int, object]], dt: float = 0.05) -> None:
        if not poses:
            return
        order = sorted(int(did) for did, _pos in poses)
        if order != self.order:
            self.order = order
            if len(order) != self.live:
                self.live = len(order)
                self._fit()
        ready = self.formed(poses) and self.linked(poses)
        self._stall = 0 if ready else self._stall + 1
        if not ready and self._stall < 120:
            return
        omega = min(0.25, self.tip_mps / max(self.tip_m(), 1.0))
        if not ready:
            omega *= 0.3
        self.u += self.dir * omega * max(float(dt), 0.0)
        if self.full:
            self.u %= self.sector
            return
        if self.u >= self.sector:
            self.u = self.sector
            self.dir = -1
            self.passes += 1
            self._reach_further()
        elif self.u <= 0.0:
            self.u = 0.0
            self.dir = 1
            self.passes += 1
            self._reach_further()

    def snapshot(self) -> dict:
        return {
            "u": self.u,
            "dir": self.dir,
            "passes": self.passes,
            "stretch": self.stretch,
        }

    def restore(self, saved: dict) -> None:
        self.u = min(max(float(saved.get("u", 0.0)), 0.0), self.sector)
        self.dir = 1 if int(saved.get("dir", 1)) >= 0 else -1
        self.passes = int(saved.get("passes", 0))
        self.stretch = max(1.0, float(saved.get("stretch", 1.0)))
        self._respace()
