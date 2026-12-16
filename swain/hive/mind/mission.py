from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from hive.sim.engine import HiveEngine
    from hive.sim.world import Target

KINDS = ("seek", "recon", "patrol")

LABELS = {
    "idle": "Idle — waiting for command",
    "seek": "Seek — find all targets",
    "recon": "Reconnaissance — map around targets",
    "patrol": "Patrol — perimeter watch",
}


@dataclass
class MissionFrame:
    kind: str
    token: int
    known_ids: set[int] = field(default_factory=set)
    search_states: dict[int, dict] = field(default_factory=dict)
    sweep: dict | None = None


class MissionControl:
    """Ground-station commands. Starting a mission aborts the one that is flying."""

    def __init__(self) -> None:
        self.active: MissionFrame | None = None
        self.stack: list[MissionFrame] = []
        self._token = 0

    @property
    def kind(self) -> str:
        return self.active.kind if self.active else "idle"

    def start(self, kind: str, engine: HiveEngine) -> None:
        kind = kind.strip().lower()
        if kind not in KINDS:
            raise ValueError(f"unknown mission {kind!r}")
        if self.active and self.active.kind == kind:
            return
        self.stack.clear()
        self.active = None
        self._token += 1
        frame = MissionFrame(kind=kind, token=self._token)
        self._begin(engine, frame)
        self.active = frame

    def suspend(self, engine: HiveEngine) -> None:
        if not self.active:
            return
        self._save(engine, self.active)
        self.stack.append(self.active)
        self.active = None

    def resume(self, engine: HiveEngine) -> None:
        if self.active or not self.stack:
            return
        self.active = self.stack.pop()
        self._restore(engine, self.active)

    def abort(self, engine: HiveEngine) -> None:
        del engine
        self.active = None
        self.stack.clear()

    def tick(self, engine: HiveEngine) -> None:
        if self.active and self._complete(engine, self.active):
            self.active = None

    def _begin(self, engine: HiveEngine, frame: MissionFrame) -> None:
        frame.known_ids = {t.target_id for t in engine.world.targets if t.discovered}
        if frame.kind == "seek":
            engine.world.reset_sweep()
        if frame.kind == "recon":
            engine.world.recon.reset()
        if frame.kind == "patrol":
            engine.world.patrol.reset()

    def _save(self, engine: HiveEngine, frame: MissionFrame) -> None:
        for d in engine.drones:
            if d._mower is not None:
                frame.search_states[d.drone_id] = {
                    "row": d._mower.row,
                    "x": d._mower.x,
                    "going_east": d._mower.going_east,
                    "search_wp": None if d._search_wp is None else d._search_wp.tolist(),
                }
        frame.sweep = engine.world.sweep.snapshot()

    def _restore(self, engine: HiveEngine, frame: MissionFrame) -> None:
        for d in engine.drones:
            saved = frame.search_states.get(d.drone_id)
            if saved and d._mower is not None:
                d._mower.row = int(saved["row"])
                d._mower.x = float(saved["x"])
                d._mower.going_east = bool(saved["going_east"])
                wp = saved.get("search_wp")
                d._search_wp = None if wp is None else np.array(wp, dtype=float)
        if frame.sweep:
            engine.world.sweep.restore(frame.sweep)

    def _complete(self, engine: HiveEngine, frame: MissionFrame) -> bool:
        targets = engine.world.targets
        if frame.kind == "seek":
            return not targets or all(t.discovered for t in targets)
        if frame.kind == "recon":
            known = [t for t in targets if t.discovered]
            return not known or all(t.completed for t in known)
        if frame.kind == "patrol":
            # A spent watcher charges and goes back out, so only losing the
            # whole swarm ends the watch. Otherwise it runs until aborted.
            return not any(d.body.alive for d in engine.drones)
        return False

    def progress(self, engine: HiveEngine) -> float | None:
        if not self.active:
            return None
        targets = engine.world.targets
        if self.active.kind == "seek":
            if not targets:
                return 1.0
            return sum(1 for t in targets if t.discovered) / len(targets)
        if self.active.kind == "recon":
            known = [t for t in targets if t.discovered]
            if not known:
                return 1.0
            return sum(t.coverage_frac for t in known) / len(known)
        return None

    def to_dict(self, engine: HiveEngine) -> dict:
        return {
            "active": None if self.active is None else self.active.kind,
            "stack": [f.kind for f in self.stack],
            "label": LABELS[self.kind],
            "progress": self.progress(engine),
        }


def assigned_target(drone_id: int, known: list[Target], assignments: dict[int, int] | None = None) -> Target | None:
    if not known:
        return None
    if assignments and drone_id in assignments:
        tid = assignments[drone_id]
        for tgt in known:
            if tgt.target_id == tid:
                return tgt
    return min(known, key=lambda t: t.target_id)
