from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def toward_xy(pos, goal) -> np.ndarray | None:
    """Unit direction from pos toward goal on the floor."""
    if goal is None:
        return None
    delta = np.asarray(goal, dtype=float)[:2] - np.asarray(pos, dtype=float)[:2]
    span = float(np.linalg.norm(delta))
    if span < 0.4:
        return None
    return delta / span


def trail_toward(from_pos, goal, ground=None) -> np.ndarray | None:
    """March direction on the floor — outward from base when the pack is seeking."""
    if ground is not None:
        delta = np.asarray(from_pos, dtype=float)[:2] - np.asarray(ground, dtype=float)[:2]
        span = float(np.linalg.norm(delta))
        if span > 0.5:
            return delta / span
    return toward_xy(from_pos, goal)


def behind(pos, from_pos, toward: np.ndarray, slack: float = 0.35) -> bool:
    """True when pos sits on the trail behind from_pos (opposite the march)."""
    back = np.asarray(pos, dtype=float)[:2] - np.asarray(from_pos, dtype=float)[:2]
    if float(np.linalg.norm(back)) < 0.5:
        return False
    unit = np.asarray(toward, dtype=float)[:2]
    n = float(np.linalg.norm(unit))
    if n < 1e-6:
        return False
    return float(np.dot(back, unit / n)) < -slack


def scout_gate(
    pos,
    goal,
    wall,
    blocked,
    hover: float,
    offsets: tuple[float, ...] = (2.5, 4.0, 6.0),
) -> np.ndarray | None:
    """Probe sideways for a gate the rest of the pack can use.

    A drone behind the one that saw the wall has room to try the flanks before
    it arrives at the face. The first lateral slot with a clear line in and a
    clear line out is offered to everyone else as a working path.
    """
    if goal is None:
        return None
    here = np.asarray(pos, dtype=float)
    tgt = np.asarray(goal, dtype=float)
    delta = tgt[:2] - here[:2]
    span = float(np.linalg.norm(delta))
    if span < 0.5:
        return None
    along = delta / span
    perp = np.array([-along[1], along[0]], dtype=float)
    z = float(hover)
    for sign in (1.0, -1.0):
        for reach in offsets:
            gate = np.array([here[0] + perp[0] * sign * reach, here[1] + perp[1] * sign * reach, z])
            if blocked(here, gate) or blocked(gate, tgt):
                continue
            # Prefer the gate that stays closer to the wall we are going around.
            w = np.asarray(wall, dtype=float)[:2]
            if float(np.linalg.norm(gate[:2] - w)) > span + 2.0:
                continue
            return gate
    return None


@dataclass
class WallAlert:
    """A wall shout from up-trail, for drones behind to read and act on."""

    src: int
    from_pos: tuple[float, float, float]
    toward: tuple[float, float]
    wall: tuple[float, float, float]
    at_s: float
    expire_s: float = 6.0

    def alive(self, now: float) -> bool:
        return float(now) - self.at_s <= self.expire_s
