"""Discovery of source meshes in the mounted models directory."""

from __future__ import annotations

import re
from pathlib import Path

SUPPORTED_SUFFIXES = {".glb", ".gltf"}


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", name.strip().lower()).strip("-")
    return slug or "model"


def discover(models_dir: Path) -> dict[str, Path]:
    """Map a stable model id -> source file path.

    Ids are derived from the file stem; collisions get a numeric suffix.
    """
    found: dict[str, Path] = {}
    if not models_dir.exists():
        return found
    for path in sorted(models_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_SUFFIXES:
            continue
        base = slugify(path.stem)
        model_id = base
        i = 2
        while model_id in found:
            model_id = f"{base}-{i}"
            i += 1
        found[model_id] = path
    return found
