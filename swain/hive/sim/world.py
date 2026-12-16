from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from hive.config import Config
from hive.mind.coverage import coverage_resolution, disk_keys
from hive.mind.mission import MissionControl
from hive.mind.patrol import PatrolWatch
from hive.mind.recon import ReconPlan
from hive.mind.search import ChainSweep
from hive.sim.pad import BERTH_SLOP_M, LaunchPad


@dataclass(slots=True)
class Box:
    lo: np.ndarray
    hi: np.ndarray

    def contains(self, p: np.ndarray) -> bool:
        return bool(np.all(p >= self.lo) and np.all(p <= self.hi))

    def distance(self, p: np.ndarray) -> float:
        clamped = np.minimum(np.maximum(p, self.lo), self.hi)
        return float(np.linalg.norm(p - clamped))

    def closest_point(self, p: np.ndarray) -> np.ndarray:
        return np.minimum(np.maximum(p, self.lo), self.hi)


@dataclass(slots=True)
class Target:
    target_id: int
    position: np.ndarray
    claimed_by: int | None = None
    completed: bool = False
    discovered: bool = False
    coverage_frac: float = 0.0
    coverage_keys: list[tuple[int, int, float]] = field(default_factory=list)


@dataclass(slots=True)
class Feature:
    lm_id: int
    position: np.ndarray


class World:
    """Indoor warehouse-style map: boxes, inspectable targets, visual landmarks."""

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.rng = np.random.default_rng(cfg.seed)
        size = np.asarray(cfg.get("world.size_m"), dtype=float)
        self.size = size
        self.ground_station = np.asarray(cfg.get("radio.ground_station"), dtype=float)
        self.obstacles: list[Box] = []
        self.targets: list[Target] = []
        self.landmarks: list[Feature] = []
        self.flock_waypoint = np.array([size[0] * 0.55, size[1] * 0.55, 1.1], dtype=float)
        self.search_center = self.ground_station.copy()
        self.search_r0 = max(8.0, float(cfg.get("sensing.ranger_range_m", 4.0)))
        self.cleared_disks: list[tuple[float, float, float]] = []
        self.apron_scale = 1.0
        self.mission = MissionControl()
        self.patrol = PatrolWatch()
        self.recon = ReconPlan()
        self.pad = LaunchPad(
            self.ground_station,
            self.pad_radius_m(cfg.n),
            float(cfg.get("mesh.rtb_battery", 0.15)),
            float(cfg.get("mesh.launch_battery", 0.9)),
        )
        self.retune_pad(cfg.n)
        self.sweep = self._make_sweep()
        self.coverage_res = coverage_resolution(
            float(cfg.get("mission.complete_radius_m", 1.0)),
            float(cfg.get("occupancy.resolution_m", 0.4)),
            float(cfg.get("mission.coverage_res_m", 2.0)),
        )
        self._build(cfg.scenario)

    def _make_sweep(self) -> ChainSweep:
        reach = max(
            float(self.cfg.get("sensing.ranger_range_m", 4.0)),
            float(self.cfg.get("sensing.camera_range_m", 4.0)),
        )
        return ChainSweep(
            max(int(self.cfg.n), 1),
            (float(self.size[0]), float(self.size[1])),
            (float(self.ground_station[0]), float(self.ground_station[1])),
            float(self.cfg.get("crazyflie.hover_z_m", 0.8)),
            float(self.cfg.get("radio.range_m", 8.0)),
            reach,
            float(self.cfg.get("crazyflie.max_speed_mps", 3.0)) * 0.85,
        )

    def retune_sweep(self) -> None:
        fresh = self._make_sweep()
        fresh.restore(self.sweep.snapshot())
        self.sweep = fresh

    def reset_sweep(self) -> None:
        self.sweep = self._make_sweep()

    def _build(self, scenario: str) -> None:
        n_obs = int(self.cfg.get("world.n_obstacles", 10))
        if scenario in ("warehouse", "mixed", "search", "relay"):
            self._set_obstacles(n_obs)
        n_tgt = int(self.cfg.get("world.n_targets", 4))
        if scenario != "flock":
            self._set_targets(n_tgt)
            self._build_coverage()
        n_lm = int(self.cfg.get("world.n_landmarks", 18))
        self.landmarks.append(Feature(n_lm, np.array([2.2, 2.2, 1.0])))
        self.landmarks.append(Feature(n_lm + 1, np.array([2.8, 1.6, 0.9])))
        for i in range(n_lm):
            if self.obstacles and i < len(self.obstacles):
                box = self.obstacles[i % len(self.obstacles)]
                corner = np.array([box.hi[0], box.hi[1], min(box.hi[2], 2.0)])
                self.landmarks.append(Feature(i, corner))
            else:
                self.landmarks.append(Feature(i, self._free_point(z=1.2)))

    def _free_point(self, z: float) -> np.ndarray:
        side = float(self.size[0])
        pad = min(1.5, max(0.4, side * 0.08))
        for _ in range(40):
            p = np.array(
                [
                    self.rng.uniform(pad, side - pad),
                    self.rng.uniform(pad, side - pad),
                    z,
                ]
            )
            if all(b.distance(p) > 0.6 for b in self.obstacles):
                return p
        return np.array([self.size[0] * 0.5, self.size[1] * 0.5, z])

    def _build_coverage(self) -> None:
        radius = float(self.cfg.get("mission.complete_radius_m", 1.0))
        self.coverage_res = coverage_resolution(
            radius,
            float(self.cfg.get("occupancy.resolution_m", 0.4)),
            float(self.cfg.get("mission.coverage_res_m", 2.0)),
        )
        res = self.coverage_res
        hover = float(self.cfg.get("crazyflie.hover_z_m", 0.8))

        def in_bounds(x: float, y: float, z: float) -> bool:
            return self.in_bounds(np.array([x, y, z]))

        def blocked(x: float, y: float, z: float) -> bool:
            box = self.obstacle_hit(np.array([x, y, z]))
            return box is not None and box.distance(np.array([x, y, z])) < 0.05

        for tgt in self.targets:
            tgt.coverage_keys = disk_keys(
                tuple(float(v) for v in tgt.position),
                radius,
                res,
                hover,
                in_bounds,
                blocked,
            )

    def apply_layout(
        self,
        n_targets: int | None = None,
        n_obstacles: int | None = None,
        target_radius_m: float | None = None,
        area_m2: float | None = None,
    ) -> float:
        radius_changed = False
        scale = 1.0
        if area_m2 is not None:
            scale = self.set_area(area_m2)
        if n_obstacles is not None:
            self._set_obstacles(n_obstacles)
        if n_targets is not None:
            self._set_targets(n_targets)
        if target_radius_m is not None:
            radius = float(target_radius_m)
            prev = float(self.cfg.get("mission.complete_radius_m", 50.0))
            self.cfg.raw.setdefault("mission", {})["complete_radius_m"] = radius
            self.search_r0 = radius
            radius_changed = abs(radius - prev) > 1e-6
            self.cleared_disks = [(cx, cy, radius) for cx, cy, _r in self.cleared_disks]
        self._build_coverage()
        if radius_changed:
            for tgt in self.targets:
                tgt.completed = False
                tgt.coverage_frac = 0.0
        return scale

    def set_area(self, area_m2: float) -> float:
        area = min(max(float(area_m2), 100.0), 2500.0)
        new_side = math.sqrt(area)
        old_side = float(self.size[0])
        scale = new_side / max(old_side, 1e-6)
        if abs(scale - 1.0) < 1e-9:
            return 1.0
        height = float(self.size[2])
        self.size = np.array([new_side, new_side, height], dtype=float)
        world_cfg = self.cfg.raw.setdefault("world", {})
        world_cfg["area_m2"] = area
        world_cfg["size_m"] = self.size.tolist()

        def scale_xy(p: np.ndarray) -> np.ndarray:
            out = np.asarray(p, dtype=float).copy()
            out[0] *= scale
            out[1] *= scale
            return out

        for box in self.obstacles:
            box.lo = scale_xy(box.lo)
            box.hi = scale_xy(box.hi)
        for tgt in self.targets:
            tgt.position = scale_xy(tgt.position)
        for lm in self.landmarks:
            lm.position = scale_xy(lm.position)
        self.ground_station = scale_xy(self.ground_station)
        self.flock_waypoint = scale_xy(self.flock_waypoint)
        self.search_center = scale_xy(self.search_center)
        self.cleared_disks = [(cx * scale, cy * scale, r) for cx, cy, r in self.cleared_disks]
        self.apron_scale *= scale
        self.retune_sweep()
        self.retune_pad(self.cfg.n)
        return scale

    def _set_obstacles(self, n: int) -> None:
        n = max(0, n)
        self.obstacles = self.obstacles[:n]
        while len(self.obstacles) < n:
            box = self._roll_obstacle()
            if box is not None:
                self.obstacles.append(box)

    def _roll_obstacle(self) -> Box | None:
        side = float(self.size[0])
        sz = float(self.size[2])
        crate = min(2.2, max(0.5, side * 0.12))
        for _ in range(80):
            w = self.rng.uniform(0.4, crate)
            d = self.rng.uniform(0.4, crate)
            h = self.rng.uniform(1.2, min(3.2, sz - 0.2))
            pad = min(3.0, side * 0.12)
            inner = min(6.0, side * 0.22)
            lo = inner
            hi_x = side - pad - w
            hi_y = side - pad - d
            if hi_x <= lo or hi_y <= lo:
                x = max(0.4, side * 0.35)
                y = max(0.4, side * 0.35)
            else:
                x = self.rng.uniform(lo, hi_x)
                y = self.rng.uniform(lo, hi_y)
            box = Box(np.array([x, y, 0.0]), np.array([x + w, y + d, h]))
            if any(box.distance(t.position) < 0.8 for t in self.targets):
                continue
            return box
        return Box(
            np.array([side * 0.4, side * 0.4, 0.0]),
            np.array([side * 0.4 + min(1.2, crate), side * 0.4 + min(1.2, crate), 2.0]),
        )

    def _set_targets(self, n: int) -> None:
        n = max(0, n)
        hover = float(self.cfg.get("crazyflie.hover_z_m", 0.8))
        side = float(self.size[0])
        inset = min(2.0, side * 0.08)
        anchors = (
            (0.25, 0.25),
            (0.69, 0.28),
            (0.31, 0.72),
            (0.75, 0.69),
            (0.50, 0.50),
            (0.16, 0.56),
            (0.88, 0.44),
            (0.44, 0.88),
            (0.56, 0.19),
            (0.19, 0.19),
            (0.91, 0.88),
            (0.09, 0.81),
            (0.62, 0.56),
            (0.38, 0.38),
            (0.81, 0.12),
            (0.12, 0.44),
        )
        self.targets = self.targets[:n]
        while len(self.targets) < n:
            i = len(self.targets)
            if i < len(anchors):
                p = np.array(
                    [
                        min(max(anchors[i][0] * side, inset), side - inset),
                        min(max(anchors[i][1] * side, inset), side - inset),
                        hover,
                    ]
                )
                if self.obstacle_hit(p) is not None:
                    p = self._free_point(z=hover)
            else:
                p = self._free_point(z=hover)
            used = {t.target_id for t in self.targets}
            tid = i if i not in used else (max(used) + 1 if used else 0)
            self.targets.append(Target(tid, p, coverage_keys=[]))

    def active_target(self) -> Target | None:
        open_tgts = [t for t in self.targets if t.discovered and not t.completed]
        if not open_tgts:
            return None
        return min(open_tgts, key=lambda t: t.target_id)

    def begin_border_search(self, target: Target) -> None:
        self.search_center = target.position.copy()
        self.search_r0 = float(self.cfg.get("mission.complete_radius_m", 50.0))
        disk = (float(target.position[0]), float(target.position[1]), self.search_r0)
        if disk not in self.cleared_disks:
            self.cleared_disks.append(disk)

    def discover_nearby(self, origin: np.ndarray) -> list[Target]:
        reach = max(
            float(self.cfg.get("sensing.ranger_range_m", 4.0)),
            float(self.cfg.get("sensing.camera_range_m", 3.0)),
        )
        found: list[Target] = []
        for tgt in self.targets:
            if tgt.discovered:
                continue
            delta = tgt.position - origin
            dist = float(np.linalg.norm(delta))
            if dist > reach:
                continue
            hit = self.raycast(origin, delta, dist)
            if hit is not None and hit < dist - 0.05:
                continue
            tgt.discovered = True
            found.append(tgt)
        return found

    def apron(self) -> tuple[np.ndarray, float]:
        """The berths beside base: a corner of floor that grows with the world.

        Resizing the floor scales everything standing on it, drones included, so
        the apron has to travel with them or a drone would come home to a berth
        that is no longer on the charging deck.
        """
        spacing = float(self.cfg.get("swarm.spawn_spacing_m", 0.55)) * self.apron_scale
        origin = np.array([1.4 * self.apron_scale, 1.4 * self.apron_scale, 0.03])
        return origin, spacing

    def pad_radius_m(self, n: int) -> float:
        """Reaches past the far corner of the apron, so anything berthed charges."""
        origin, spacing = self.apron()
        cols = max(1, int(math.ceil(math.sqrt(max(int(n), 1)))))
        rows = int(math.ceil(max(int(n), 1) / cols))
        far = origin[:2] + np.array([(cols - 1) * spacing, (rows - 1) * spacing])
        return float(np.linalg.norm(far - self.ground_station[:2])) + BERTH_SLOP_M + 0.8

    def retune_pad(self, n: int) -> None:
        self.pad.retune(self.ground_station, self.pad_radius_m(n), n)

    def spawn_positions(self, n: int) -> list[np.ndarray]:
        origin, spacing = self.apron()
        cols = max(1, int(np.ceil(np.sqrt(n))))
        out: list[np.ndarray] = []
        i = 0
        while len(out) < n:
            r, c = divmod(i, cols)
            p = origin + np.array([c * spacing, r * spacing, 0.0])
            if all(b.distance(p) > 0.4 for b in self.obstacles):
                out.append(p)
            i += 1
            if i > n * 8:
                out.append(origin + np.array([len(out) * 0.3, 0.0, 0.0]))
        return out

    def spawn_extra(self, count: int, occupied: list[np.ndarray]) -> list[np.ndarray]:
        """Park new airframes on the apron without overlapping live drones."""
        origin, spacing = self.apron()
        out: list[np.ndarray] = []
        i = 0
        while len(out) < count:
            r, c = divmod(i, 8)
            p = origin + np.array([c * spacing, r * spacing, 0.0])
            clear_obs = all(b.distance(p) > 0.4 for b in self.obstacles)
            clear_craft = all(float(np.linalg.norm(p[:2] - o[:2])) > 0.45 for o in occupied)
            if clear_obs and clear_craft:
                out.append(p)
            i += 1
            if i > 800:
                out.append(origin + np.array([len(out) * 0.4, 4.0, 0.0]))
        return out

    def in_bounds(self, p: np.ndarray) -> bool:
        return bool(np.all(p >= 0.0) and np.all(p <= self.size))

    def clamp(self, p: np.ndarray) -> np.ndarray:
        return np.minimum(np.maximum(p, 0.05), self.size - 0.05)

    def obstacle_hit(self, p: np.ndarray) -> Box | None:
        for b in self.obstacles:
            if b.contains(p):
                return b
        return None

    def eject(self, p: np.ndarray) -> np.ndarray:
        out = np.asarray(p, dtype=float).copy()
        for _ in range(4):
            box = self.obstacle_hit(out)
            if box is None:
                break
            options = (
                (out[0] - box.lo[0], np.array([box.lo[0] - 0.14, out[1], out[2]])),
                (box.hi[0] - out[0], np.array([box.hi[0] + 0.14, out[1], out[2]])),
                (out[1] - box.lo[1], np.array([out[0], box.lo[1] - 0.14, out[2]])),
                (box.hi[1] - out[1], np.array([out[0], box.hi[1] + 0.14, out[2]])),
                (out[2] - box.lo[2], np.array([out[0], out[1], box.lo[2] - 0.14])),
                (box.hi[2] - out[2], np.array([out[0], out[1], box.hi[2] + 0.14])),
            )
            out = min(options, key=lambda item: item[0])[1]
        return self.clamp(out)

    def raycast(self, origin: np.ndarray, direction: np.ndarray, max_range: float) -> float | None:
        d = np.asarray(direction, dtype=float)
        n = float(np.linalg.norm(d))
        if n < 1e-9:
            return None
        d = d / n
        best = None
        steps = 24
        for i in range(1, steps + 1):
            t = (i / steps) * max_range
            p = origin + d * t
            if not self.in_bounds(p):
                return t
            if self.obstacle_hit(p) is not None:
                return t
        return best

    def visible_landmarks(self, origin: np.ndarray, rng: np.random.Generator, noise: float) -> list[tuple[int, np.ndarray]]:
        cam = float(self.cfg.get("sensing.camera_range_m", 3.0))
        seen: list[tuple[int, np.ndarray]] = []
        for lm in self.landmarks:
            delta = lm.position - origin
            dist = float(np.linalg.norm(delta))
            if dist > cam:
                continue
            hit = self.raycast(origin, delta, dist)
            if hit is not None and hit < dist - 0.05:
                continue
            noisy = lm.position + rng.normal(0.0, noise, size=3)
            seen.append((lm.lm_id, noisy))
        return seen

    def to_snapshot(self) -> dict:
        return {
            "size": self.size.tolist(),
            "ground_station": self.ground_station.tolist(),
            "flock_waypoint": self.flock_waypoint.tolist(),
            "obstacles": [
                {"lo": b.lo.tolist(), "hi": b.hi.tolist()} for b in self.obstacles
            ],
            "targets": [
                {
                    "id": t.target_id,
                    "position": t.position.tolist(),
                    "claimed_by": t.claimed_by,
                    "completed": t.completed,
                    "discovered": t.discovered,
                    "coverage_frac": t.coverage_frac,
                    "radius_m": float(self.cfg.get("mission.complete_radius_m", 50.0)),
                }
                for t in self.targets
            ],
            "n_targets": len(self.targets),
            "n_obstacles": len(self.obstacles),
            "target_radius_m": float(self.cfg.get("mission.complete_radius_m", 50.0)),
            "area_m2": float(self.size[0] * self.size[1]),
            "search_center": self.search_center.tolist(),
            "search_r0": self.search_r0,
            "landmarks": [
                {"id": lm.lm_id, "position": lm.position.tolist()} for lm in self.landmarks
            ],
        }
