from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any

import yaml


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "configs" / "default.yaml"


def _deep_get(data: dict[str, Any], dotted: str, default: Any = None) -> Any:
    cur: Any = data
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


class Config:
    """YAML config with environment overrides (HIVE_N, HIVE_SCENARIO, HIVE_SEED)."""

    def __init__(self, path: Path | None = None) -> None:
        cfg_path = path or Path(os.environ.get("HIVE_CONFIG", DEFAULT_CONFIG))
        with cfg_path.open("r", encoding="utf-8") as fh:
            self.raw: dict[str, Any] = yaml.safe_load(fh) or {}
        self.raw.setdefault("swarm", {})
        self.raw["swarm"]["n"] = int(os.environ.get("HIVE_N", self.raw["swarm"].get("n", 8)))
        if "HIVE_SCENARIO" in os.environ:
            self.raw["scenario"] = os.environ["HIVE_SCENARIO"]
        if "HIVE_SEED" in os.environ:
            self.raw["swarm"]["seed"] = int(os.environ["HIVE_SEED"])
        n = int(self.raw["swarm"]["n"])
        if n < 3 or n > 100:
            raise ValueError("HIVE_N must be between 3 and 100")
        self.sync_square_world()

    def sync_square_world(self) -> None:
        world = self.raw.setdefault("world", {})
        raw_size = world.get("size_m", [20.0, 20.0, 4.0])
        height = float(raw_size[2]) if len(raw_size) > 2 else 4.0
        if "area_m2" in world:
            area = float(world["area_m2"])
        else:
            area = float(raw_size[0]) * float(raw_size[0])
        area = min(max(area, 100.0), 2500.0)
        side = math.sqrt(area)
        world["area_m2"] = area
        world["size_m"] = [side, side, height]

    def get(self, dotted: str, default: Any = None) -> Any:
        return _deep_get(self.raw, dotted, default)

    @property
    def n(self) -> int:
        return int(self.raw["swarm"]["n"])

    @property
    def seed(self) -> int:
        return int(self.raw["swarm"].get("seed", 1))

    @property
    def scenario(self) -> str:
        return str(self.raw.get("scenario", "mixed"))
