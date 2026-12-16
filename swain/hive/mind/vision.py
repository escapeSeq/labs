from __future__ import annotations

import math

import numpy as np


def camera_sweep(raycast, pos: np.ndarray, yaw: float, range_m: float, fov_deg: float = 80.0, beams: int = 7):
    """Front-camera fan. Returns (closest hit or None, rays for the HUD)."""
    hits: list[tuple[float, np.ndarray, float]] = []
    rays: list[list[float]] = []
    half = math.radians(fov_deg) * 0.5
    n = max(int(beams), 1)
    origin = np.asarray(pos, dtype=float)
    for i in range(n):
        t = 0.0 if n == 1 else i / (n - 1)
        ang = yaw - half + 2.0 * half * t
        direction = np.array([math.cos(ang), math.sin(ang), 0.0])
        dist = raycast(origin, direction, range_m)
        travel = float(range_m if dist is None else dist)
        rays.append([float(direction[0]), float(direction[1]), 0.0, travel])
        if dist is not None:
            hits.append((float(dist), origin + direction * float(dist), ang))
    best = min(hits, key=lambda item: item[0]) if hits else None
    return best, rays


def blocks_path(pos: np.ndarray, goal: np.ndarray | None, hit: np.ndarray | None, hit_dist: float) -> bool:
    if goal is None or hit is None or hit_dist < 0.15:
        return False
    to_g = np.asarray(goal[:2], dtype=float) - np.asarray(pos[:2], dtype=float)
    to_h = np.asarray(hit[:2], dtype=float) - np.asarray(pos[:2], dtype=float)
    g = float(np.linalg.norm(to_g))
    h = float(np.linalg.norm(to_h))
    if g < 0.35 or h < 1e-6:
        return False
    if hit_dist > g + 0.15:
        return False
    return float(np.dot(to_g, to_h) / (g * h)) > 0.65


def look_yaw(yaw: float, pos: np.ndarray, goal: np.ndarray | None) -> float:
    if goal is None:
        return yaw
    delta = np.asarray(goal[:2], dtype=float) - np.asarray(pos[:2], dtype=float)
    if float(np.linalg.norm(delta)) < 0.4:
        return yaw
    return math.atan2(float(delta[1]), float(delta[0]))
