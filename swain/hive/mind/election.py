from __future__ import annotations

from enum import Enum


class Role(Enum):
    FOLLOWER = "follower"
    CANDIDATE = "candidate"
    LEADER = "leader"


class BullyElection:
    """Golembiewski/Bully over gossip. Highest ID wins. Emergency scaffolding only."""

    def __init__(self, drone_id: int, timeout_s: float) -> None:
        self.drone_id = drone_id
        self.timeout_s = timeout_s
        self.role = Role.FOLLOWER
        self.leader_id: int | None = None
        self.election_ts: float = -1.0
        self.last_heartbeat: float = -1.0
        self.alive_ids: set[int] = {drone_id}

    def note_alive(self, other_id: int, now: float) -> None:
        self.alive_ids.add(other_id)
        if self.leader_id == other_id:
            self.last_heartbeat = now

    def start_election(self, now: float) -> dict:
        self.role = Role.CANDIDATE
        self.election_ts = now
        self.leader_id = None
        higher = [i for i in self.alive_ids if i > self.drone_id]
        return {"kind": "election", "from": self.drone_id, "higher": higher, "ts": now}

    def on_election(self, src: int, now: float) -> dict | None:
        self.note_alive(src, now)
        if src < self.drone_id:
            return {"kind": "ok", "from": self.drone_id, "to": src, "ts": now}
        return None

    def on_ok(self, src: int, now: float) -> None:
        if src > self.drone_id and self.role == Role.CANDIDATE:
            self.role = Role.FOLLOWER
            self.election_ts = now

    def on_coordinator(self, src: int, now: float) -> None:
        self.leader_id = src
        self.last_heartbeat = now
        self.role = Role.LEADER if src == self.drone_id else Role.FOLLOWER

    def tick(self, now: float, need_leader: bool) -> dict | None:
        if not need_leader:
            return None
        stale = self.leader_id is None or (now - self.last_heartbeat) > self.timeout_s
        if stale and self.role != Role.CANDIDATE:
            return self.start_election(now)
        if self.role == Role.CANDIDATE and (now - self.election_ts) > self.timeout_s:
            higher_alive = any(i > self.drone_id for i in self.alive_ids)
            if not higher_alive:
                self.role = Role.LEADER
                self.leader_id = self.drone_id
                self.last_heartbeat = now
                return {"kind": "coordinator", "from": self.drone_id, "ts": now}
            return self.start_election(now)
        if self.role == Role.LEADER:
            return {"kind": "heartbeat", "from": self.drone_id, "ts": now}
        return None
