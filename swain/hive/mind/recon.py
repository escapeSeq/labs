from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from hive.sim.world import Target


@dataclass
class Squad:
    """One target, the crew mapping it, and the thin trail holding it to base."""

    target_id: int
    relays: list[int] = field(default_factory=list)
    crew: list[int] = field(default_factory=list)


def _gap(a, b) -> float:
    return float(np.linalg.norm((np.asarray(a, dtype=float) - np.asarray(b, dtype=float))[:2]))


def relays_needed(base, target, hop: float) -> int:
    """Parked drones it takes to hand a signal from base out to a target."""
    return max(0, int(math.ceil(_gap(target, base) / max(float(hop), 0.5))) - 1)


def trail_station(base, target, hop: float, index: int, hover: float) -> tuple[float, float, float]:
    """Where the index-th relay stands on the line from base to a target."""
    anchor = np.asarray(base, dtype=float)
    span = _gap(target, anchor)
    if span < 1e-6:
        return (float(anchor[0]), float(anchor[1]), float(hover))
    along = (np.asarray(target, dtype=float) - anchor)[:2] / span
    out = min(float(hop) * (int(index) + 1), span)
    return (float(anchor[0] + along[0] * out), float(anchor[1] + along[1] * out), float(hover))


def crew_size(disk_radius_m: float) -> int:
    """A bigger disk is worth more mappers; a small one only ties up drones."""
    return int(min(4, max(1, round(float(disk_radius_m) / 4.0))))


class ReconPlan:
    """Split the swarm over open targets; crews fly together, not on a base trail.

    A squad sends every drone to map its target disk. A second target opens
    only when the swarm can spare a crew for it; spare drones thicken crews
    instead of idling on a relay line home. The plan is redrawn only when the
    open targets or the roster change, never while it is flying.
    """

    def __init__(self, hop: float = 6.4) -> None:
        self.squads: list[Squad] = []
        self.seats: dict[int, tuple[int, str, int]] = {}
        self.hop = float(hop)
        self._key: tuple | None = None

    def reset(self) -> None:
        self.squads = []
        self.seats = {}
        self._key = None

    def seat_of(self, drone_id: int) -> tuple[Squad, str, int] | None:
        seat = self.seats.get(int(drone_id))
        if seat is None:
            return None
        idx, role, slot = seat
        if idx >= len(self.squads):
            return None
        return self.squads[idx], role, slot

    def tick(
        self,
        targets: list[Target],
        live_ids: list[int],
        positions: dict[int, np.ndarray],
        base,
        hop: float,
        disk_radius_m: float,
    ) -> None:
        self.hop = float(hop)
        open_t = [t for t in targets if t.discovered and not t.completed]
        key = (
            tuple(sorted(t.target_id for t in open_t)),
            tuple(sorted(int(d) for d in live_ids)),
        )
        if key == self._key:
            return
        self._key = key
        self._draw(open_t, sorted(int(d) for d in live_ids), positions, base, hop, disk_radius_m)

    def _draw(
        self,
        open_t: list[Target],
        ids: list[int],
        positions: dict[int, np.ndarray],
        base,
        hop: float,
        disk_radius_m: float,
    ) -> None:
        self.squads = []
        self.seats = {}
        if not open_t or not ids:
            return
        anchor = np.asarray(base, dtype=float)
        want_crew = crew_size(disk_radius_m)
        left = len(ids)
        picked: list[list] = []
        for tgt in sorted(open_t, key=lambda t: _gap(t.position, anchor)):
            relays = 0
            need = want_crew
            if picked and need > left:
                break
            crew = min(want_crew, left)
            if crew < 1:
                break
            picked.append([tgt, relays, crew])
            left -= crew
            if left <= 0:
                break
        i = 0
        while left > 0 and picked:
            picked[i % len(picked)][2] += 1
            left -= 1
            i += 1
        pool = list(ids)
        for tgt, relays, crew in picked:
            take = sorted(pool, key=lambda d: _gap(positions.get(d, anchor), tgt.position))
            take = take[: relays + crew]
            for d in take:
                pool.remove(d)
            take.sort(key=lambda d: _gap(positions.get(d, anchor), anchor))
            squad = Squad(target_id=tgt.target_id, relays=take[:relays], crew=take[relays:])
            idx = len(self.squads)
            self.squads.append(squad)
            for slot, d in enumerate(squad.relays):
                self.seats[d] = (idx, "relay", slot)
            for slot, d in enumerate(squad.crew):
                self.seats[d] = (idx, "crew", slot)
