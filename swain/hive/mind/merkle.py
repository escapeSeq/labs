from __future__ import annotations

import hashlib
from dataclasses import dataclass

from hive.mind.occupancy import OccupancyGrid
from hive.types import Cell, VoxelState


def _cell_bytes(key: tuple[int, int, int], cell: Cell) -> bytes:
    return f"{key[0]},{key[1]},{key[2]}:{int(cell.state)}:{cell.drone_id}:{cell.ts:.3f}".encode()


def patch_origin(key: tuple[int, int, int], patch_voxels: int) -> tuple[int, int, int]:
    p = patch_voxels
    return (key[0] // p * p, key[1] // p * p, key[2] // p * p)


@dataclass(slots=True)
class PatchDigest:
    origin: tuple[int, int, int]
    digest: str
    cells: dict[tuple[int, int, int], Cell]


class MerkleStore:
    """Spatial Merkle-delta: exchange only patches whose hashes disagree."""

    def __init__(self, patch_voxels: int = 4) -> None:
        self.patch_voxels = patch_voxels

    def digest_patches(
        self, grid: OccupancyGrid, pos: tuple[float, float, float], radius: float
    ) -> dict[tuple[int, int, int], PatchDigest]:
        grouped: dict[tuple[int, int, int], dict[tuple[int, int, int], Cell]] = {}
        for key, cell in grid.export_patch(pos, radius).items():
            origin = patch_origin(key, self.patch_voxels)
            grouped.setdefault(origin, {})[key] = cell
        out: dict[tuple[int, int, int], PatchDigest] = {}
        for origin, cells in grouped.items():
            h = hashlib.sha256()
            for key in sorted(cells):
                h.update(_cell_bytes(key, cells[key]))
            out[origin] = PatchDigest(origin, h.hexdigest()[:16], cells)
        return out

    def deltas(
        self,
        mine: dict[tuple[int, int, int], PatchDigest],
        theirs: dict[tuple[int, int, int], str],
    ) -> list[PatchDigest]:
        send: list[PatchDigest] = []
        for origin, patch in mine.items():
            if theirs.get(origin) != patch.digest:
                send.append(patch)
        return send


def serialize_patch(patch: PatchDigest) -> dict:
    return {
        "origin": list(patch.origin),
        "digest": patch.digest,
        "cells": [
            {
                "k": list(k),
                "s": int(c.state),
                "ts": c.ts,
                "id": c.drone_id,
            }
            for k, c in patch.cells.items()
        ],
    }


def deserialize_patch(data: dict) -> dict[tuple[int, int, int], Cell]:
    out: dict[tuple[int, int, int], Cell] = {}
    for item in data.get("cells", []):
        key = tuple(item["k"])
        out[key] = Cell(VoxelState(item["s"]), float(item["ts"]), int(item["id"]))
    return out
