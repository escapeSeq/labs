from __future__ import annotations

import numpy as np


def _unit(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    if n < 1e-9:
        return np.zeros_like(v)
    return v / n


def potential_accel(
    pos: np.ndarray,
    goal: np.ndarray | None,
    neighbors: list[np.ndarray],
    obstacle_points: list[np.ndarray],
    *,
    ka: float,
    kr: float,
    ks: float,
    kc: float,
    obstacle_d0: float,
    separate_d0: float,
    cohesion_radius: float,
    goal_saturate: float,
    mass: float,
) -> np.ndarray:
    """Decentralized virtual potential field. Gains are already m/s².

    `mass` is accepted for the call site but must not scale the result —
    dividing by a 29 g Crazyflie saturates every term at max accel and
    they cancel (flock vs goal), so the swarm crawls and burns battery.
    """
    del mass
    force = np.zeros(3, dtype=float)

    if goal is not None:
        delta = goal - pos
        dist = float(np.linalg.norm(delta))
        if dist > 1e-6:
            scale = min(dist, goal_saturate)
            force += ka * _unit(delta) * scale

    for op in obstacle_points:
        delta = pos - op
        dist = max(float(np.linalg.norm(delta)), 0.12)
        if dist < obstacle_d0:
            force += kr * ((1.0 / dist) - (1.0 / obstacle_d0)) * _unit(delta) / (dist * dist)

    local: list[np.ndarray] = []
    for q in neighbors:
        delta = pos - q
        dist = float(np.linalg.norm(delta))
        if dist < 1e-4:
            continue
        if dist < separate_d0:
            force += ks * _unit(delta) / (dist * dist)
        if dist < cohesion_radius:
            local.append(q)

    if local:
        centroid = sum(local) / len(local)
        force += kc * (centroid - pos)

    return force
