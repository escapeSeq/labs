from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any


class VoxelState(IntEnum):
    EMPTY = 0
    UNKNOWN = 1
    OBSTACLE = 2
    DRONE = 3


@dataclass(slots=True)
class Cell:
    state: VoxelState = VoxelState.UNKNOWN
    ts: float = 0.0
    drone_id: int = -1


@dataclass(slots=True)
class Intent:
    drone_id: int
    waypoint: tuple[float, float, float]
    sector: str
    eta_s: float
    ts: float
    expire_s: float


@dataclass(slots=True)
class Claim:
    target_id: int
    drone_id: int
    score: float
    ts: float


@dataclass(slots=True)
class Landmark:
    lm_id: int
    position: tuple[float, float, float]
    variance: float
    observers: set[int] = field(default_factory=set)
    ts: float = 0.0


@dataclass(slots=True)
class RadioMsg:
    kind: str
    src: int
    payload: dict[str, Any]
    ttl: int = 4
    hops: int = 0


@dataclass(slots=True)
class DroneState:
    drone_id: int
    position: tuple[float, float, float]
    velocity: tuple[float, float, float]
    yaw: float
    battery: float
    payload_frac: float
    alive: bool
    airborne: bool
    goal: tuple[float, float, float] | None
    claimed_target: int | None
    is_leader: bool
    is_relay: bool
    hops_to_gs: int | None
    next_hop: int | None
    intent_sector: str
    neighbors: list[int]
    hears_gs: bool
    slam_count: int
    voxels_known: int
    role: str
