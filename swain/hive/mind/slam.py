from __future__ import annotations

from hive.types import Landmark


class LandmarkCatalog:
    """Shared landmark catalog. Merge at contact via inverse-variance weighting."""

    def __init__(self, merge_gate_m: float) -> None:
        self.merge_gate_m = merge_gate_m
        self.landmarks: dict[int, Landmark] = {}
        self.loop_closures: list[tuple[int, int, float]] = []

    def observe(self, lm_id: int, position: tuple[float, float, float], variance: float, observer: int, ts: float) -> None:
        incoming = Landmark(lm_id, position, variance, {observer}, ts)
        existing = self.landmarks.get(lm_id)
        if existing is None:
            self.landmarks[lm_id] = incoming
            return
        self.landmarks[lm_id] = self._fuse(existing, incoming)

    def merge_from(self, other: dict[int, Landmark], contact_a: int, contact_b: int) -> int:
        merged = 0
        for lm_id, incoming in other.items():
            prev = self.landmarks.get(lm_id)
            if prev is None:
                self.landmarks[lm_id] = Landmark(
                    incoming.lm_id,
                    incoming.position,
                    incoming.variance,
                    set(incoming.observers),
                    incoming.ts,
                )
                merged += 1
                continue
            fused = self._fuse(prev, incoming)
            if fused.position != prev.position:
                merged += 1
            self.landmarks[lm_id] = fused
            if contact_a in fused.observers and contact_b in fused.observers:
                self.loop_closures.append((contact_a, contact_b, incoming.ts))
        return merged

    def _fuse(self, a: Landmark, b: Landmark) -> Landmark:
        w_a = 1.0 / max(a.variance, 1e-6)
        w_b = 1.0 / max(b.variance, 1e-6)
        pos = tuple((w_a * a.position[i] + w_b * b.position[i]) / (w_a + w_b) for i in range(3))
        var = 1.0 / (w_a + w_b)
        return Landmark(
            a.lm_id,
            pos,
            var,
            a.observers | b.observers,
            max(a.ts, b.ts),
        )

    def export(self) -> dict:
        return {
            lm_id: {
                "p": list(lm.position),
                "v": lm.variance,
                "o": list(lm.observers),
                "ts": lm.ts,
            }
            for lm_id, lm in self.landmarks.items()
        }

    def load(self, data: dict) -> dict[int, Landmark]:
        out: dict[int, Landmark] = {}
        for k, v in data.items():
            out[int(k)] = Landmark(
                int(k),
                tuple(v["p"]),
                float(v["v"]),
                set(v["o"]),
                float(v["ts"]),
            )
        return out
