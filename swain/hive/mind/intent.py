from __future__ import annotations

from hive.mind.occupancy import voxel_key
from hive.types import Intent


def sector_name(pos: tuple[float, float, float], res: float = 2.0) -> str:
    ix, iy, iz = voxel_key(*pos, res)
    return f"{chr(65 + (ix % 26))}{iy}:{iz}"


class IntentBoard:
    """Last-writer-wins waypoint reservations with a time-window expiry."""

    def __init__(self, expire_s: float, yield_margin_m: float) -> None:
        self.expire_s = expire_s
        self.yield_margin_m = yield_margin_m
        self.intents: dict[int, Intent] = {}

    def publish(self, intent: Intent) -> None:
        prev = self.intents.get(intent.drone_id)
        if prev is None or intent.ts >= prev.ts:
            self.intents[intent.drone_id] = intent

    def expire(self, now: float) -> None:
        self.intents = {
            k: v for k, v in self.intents.items() if v.ts + v.expire_s >= now
        }

    def conflict(self, mine: Intent) -> Intent | None:
        mx, my, mz = mine.waypoint
        for other in self.intents.values():
            if other.drone_id == mine.drone_id:
                continue
            dx = other.waypoint[0] - mx
            dy = other.waypoint[1] - my
            dz = other.waypoint[2] - mz
            if dx * dx + dy * dy + dz * dz <= self.yield_margin_m**2:
                overlap = abs((mine.ts + mine.eta_s) - (other.ts + other.eta_s)) < 1.5
                if overlap:
                    return other
        return None

    def should_yield(self, mine: Intent) -> bool:
        other = self.conflict(mine)
        if other is None:
            return False
        # Lower ID yields — deterministic, no negotiation round-trip.
        return mine.drone_id < other.drone_id
