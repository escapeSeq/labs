from __future__ import annotations

from collections import defaultdict

import numpy as np

from hive.types import RadioMsg


def keep_range_m(range_m: float, keep_frac: float = 0.55) -> float:
    """Max gap to the nearest peer before the pack pulls itself back together."""
    return max(2.0, float(range_m) * float(keep_frac))


def _group(start: int, positions: dict[int, np.ndarray], range_m: float) -> set[int]:
    """Everyone reachable from one drone in radio hops."""
    seen = {start}
    stack = [start]
    while stack:
        i = stack.pop()
        p = positions[i]
        for j, q in positions.items():
            if j in seen:
                continue
            if float(np.linalg.norm(p - q)) <= range_m:
                seen.add(j)
                stack.append(j)
    return seen


def swarm_connected(positions: dict[int, np.ndarray], range_m: float) -> bool:
    """True when every live drone can reach every other in radio hops."""
    if len(positions) <= 1:
        return True
    ids = list(positions)
    return len(_group(ids[0], positions, range_m)) == len(ids)


def largest_group(positions: dict[int, np.ndarray], range_m: float) -> int:
    """Size of the biggest bunch that can still talk to each other.

    Away from the ground station this is the only cohesion figure that means
    anything: a watch out of radio reach of base is still a swarm as long as it
    holds together.
    """
    best = 0
    left = set(positions)
    while left:
        group = _group(next(iter(left)), positions, range_m)
        best = max(best, len(group))
        left -= group
    return best


class RadioChannel:
    """Range-limited 2.4 GHz broadcast. No global bus — only neighbors hear you."""

    def __init__(self, range_m: float) -> None:
        self.range_m = range_m
        self._inbox: dict[int, list[RadioMsg]] = defaultdict(list)

    def neighbors(self, positions: dict[int, np.ndarray], src: int, k: int = 8) -> list[int]:
        """In-range peers, capped to the k nearest (Crazyradio airtime)."""
        if src not in positions:
            return []
        p = positions[src]
        ranked: list[tuple[float, int]] = []
        for other, q in positions.items():
            if other == src:
                continue
            dist = float(np.linalg.norm(p - q))
            if dist <= self.range_m:
                ranked.append((dist, other))
        ranked.sort()
        return [other for _, other in ranked[:k]]

    def in_range(self, a: np.ndarray, b: np.ndarray) -> bool:
        return float(np.linalg.norm(a - b)) <= self.range_m

    def broadcast(self, src: int, positions: dict[int, np.ndarray], msg: RadioMsg) -> None:
        for dst in self.neighbors(positions, src):
            self._inbox[dst].append(msg)

    def unicast(self, dst: int, msg: RadioMsg) -> None:
        self._inbox[dst].append(msg)

    def drain(self, dst: int) -> list[RadioMsg]:
        msgs = self._inbox.pop(dst, [])
        return msgs
