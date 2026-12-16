from __future__ import annotations

from hive.types import Claim


class DistributedAuction:
    """Consensus-free target assignment: publish score, lowest score claims."""

    def __init__(
        self,
        w_distance: float,
        w_battery: float,
        w_payload: float,
        claim_hold_s: float,
    ) -> None:
        self.w_distance = w_distance
        self.w_battery = w_battery
        self.w_payload = w_payload
        self.claim_hold_s = claim_hold_s
        self.scores: dict[tuple[int, int], tuple[float, float]] = {}
        self.claims: dict[int, Claim] = {}

    def score(self, distance: float, battery: float, payload_frac: float) -> float:
        return (
            self.w_distance * distance
            + self.w_battery * (1.0 - battery)
            + self.w_payload * (1.0 - payload_frac)
        )

    def publish_score(self, drone_id: int, target_id: int, value: float, ts: float) -> None:
        key = (drone_id, target_id)
        prev = self.scores.get(key)
        if prev is None or ts >= prev[1]:
            self.scores[key] = (value, ts)

    def publish_claim(self, claim: Claim) -> None:
        existing = self.claims.get(claim.target_id)
        if existing is None or claim.ts >= existing.ts:
            if existing and existing.drone_id != claim.drone_id and existing.score < claim.score:
                return
            self.claims[claim.target_id] = claim

    def expire(self, now: float) -> None:
        self.claims = {
            k: v for k, v in self.claims.items() if now - v.ts <= self.claim_hold_s
        }

    def best_unclaimed(self, drone_id: int, now: float) -> tuple[int, float] | None:
        best: tuple[int, float] | None = None
        for (did, tid), (value, ts) in self.scores.items():
            if did != drone_id:
                continue
            if now - ts > self.claim_hold_s:
                continue
            claim = self.claims.get(tid)
            if claim and claim.drone_id != drone_id:
                continue
            if best is None or value < best[1]:
                best = (tid, value)
        return best

    def i_should_claim(self, drone_id: int, target_id: int) -> bool:
        mine = None
        lowest = None
        for (did, tid), (value, _ts) in self.scores.items():
            if tid != target_id:
                continue
            if did == drone_id:
                mine = value
            if lowest is None or value < lowest[1] or (value == lowest[1] and did < lowest[0]):
                lowest = (did, value)
        if mine is None or lowest is None:
            return False
        return lowest[0] == drone_id

    def claimed_by_other(self, drone_id: int, target_id: int) -> bool:
        claim = self.claims.get(target_id)
        return bool(claim and claim.drone_id != drone_id)
