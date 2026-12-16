from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def _xy(p) -> np.ndarray:
    return np.asarray(p, dtype=float)[:2].copy()


def _pt(p) -> tuple[float, float, float]:
    arr = np.asarray(p, dtype=float)
    z = float(arr[2]) if arr.shape[0] > 2 else 0.8
    return (float(arr[0]), float(arr[1]), z)


@dataclass
class Lane:
    """A path around a wall that someone has already flown, or is flying.

    A drone that hits a crate and finds a way past does not keep that to
    itself: the via, the wall it is going around, and the destination sit in
    shared memory so the next drone can take the same turn instead of driving
    into the same face.
    """

    src: int
    via: tuple[float, float, float]
    wall: tuple[float, float, float]
    dest: tuple[float, float, float]
    ts: float
    expire_s: float = 4.0

    def alive(self, now: float) -> bool:
        return float(now) - self.ts <= self.expire_s

    def key(self) -> tuple[int, int, int]:
        return (int(round(self.via[0])), int(round(self.via[1])), int(self.src))

    def to_payload(self) -> dict:
        return {
            "src": self.src,
            "via": list(self.via),
            "wall": list(self.wall),
            "dest": list(self.dest),
            "ts": self.ts,
            "expire": self.expire_s,
        }

    @classmethod
    def from_payload(cls, payload: dict) -> Lane | None:
        try:
            return cls(
                src=int(payload.get("src", -1)),
                via=_pt(payload["via"]),
                wall=_pt(payload["wall"]),
                dest=_pt(payload["dest"]),
                ts=float(payload["ts"]),
                expire_s=float(payload.get("expire", 4.0)),
            )
        except (KeyError, TypeError, ValueError):
            return None


class LaneBoard:
    """Last-writer-wins set of working detours, gossiped over the mesh."""

    def __init__(self, expire_s: float = 4.0) -> None:
        self.expire_s = float(expire_s)
        self.lanes: dict[tuple[int, int, int], Lane] = {}

    def expire(self, now: float) -> None:
        self.lanes = {k: lane for k, lane in self.lanes.items() if lane.alive(now)}

    def note(self, lane: Lane) -> None:
        prev = self.lanes.get(lane.key())
        if prev is None or lane.ts >= prev.ts:
            self.lanes[lane.key()] = lane

    def offer(
        self,
        src: int,
        pos,
        via,
        dest,
        wall,
        now: float,
    ) -> Lane:
        lane = Lane(
            src=int(src),
            via=_pt(via),
            wall=_pt(wall),
            dest=_pt(dest),
            ts=float(now),
            expire_s=self.expire_s,
        )
        self.note(lane)
        return lane

    def around(
        self,
        pos,
        goal,
        blocked,
        now: float,
        min_gain: float = 0.8,
        max_hop: float = 8.0,
    ) -> np.ndarray | None:
        """A via on a live lane that is reachable and closer to the goal."""
        self.expire(now)
        if goal is None:
            return None
        here = _xy(pos)
        tgt = _xy(goal)
        span = float(np.linalg.norm(tgt - here))
        if span < 1e-6 or not blocked(pos, goal):
            return None
        hover = float(np.asarray(pos, dtype=float)[2]) if np.asarray(pos).shape[0] > 2 else 0.8
        best: tuple[float, np.ndarray] | None = None
        for lane in self.lanes.values():
            gate = np.array(lane.via, dtype=float)
            at = _xy(gate)
            left = float(np.linalg.norm(tgt - at))
            clears = not blocked(pos, gate) and not blocked(gate, goal)
            if not clears:
                continue
            if span - left < min_gain and not blocked(pos, goal):
                continue
            step = float(np.linalg.norm(at - here))
            if step > max_hop or step < 0.35:
                continue
            cost = step + left
            if best is None or cost < best[0]:
                gate[2] = hover
                best = (cost, gate)
        if best is None:
            return None
        return best[1]

    def payloads(self, now: float) -> list[dict]:
        self.expire(now)
        return [lane.to_payload() for lane in self.lanes.values()]

    def snapshot(self, now: float) -> list[dict]:
        self.expire(now)
        return [
            {"via": list(lane.via), "wall": list(lane.wall), "dest": list(lane.dest), "src": lane.src}
            for lane in self.lanes.values()
        ]
