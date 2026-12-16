"""LOD (Level of Detail) generation pipeline.

Each source mesh (``.glb`` / ``.gltf``) is run through ``gltfpack`` (from
meshoptimizer) several times with different simplification ratios. Every pass
produces a self-contained, quantized ``.glb`` that Three.js can load natively
(via the ``KHR_mesh_quantization`` extension) without any extra decoder.

The resulting per-level files are cached on disk and keyed by the source file's
size + modification time, so regenerating is cheap on subsequent requests.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import struct
import subprocess
import threading
from dataclasses import dataclass, asdict
from pathlib import Path

GLTFPACK = shutil.which("gltfpack") or "gltfpack"

# Each level keeps `ratio` of the original triangles. Level 0 is "full detail"
# (still optimized/quantized by gltfpack, just not simplified). The `distance`
# is the camera distance (in the viewer's normalized world units) at which the
# level becomes active inside a THREE.LOD object.
LOD_LEVELS: list[dict] = [
    {"level": 0, "ratio": 1.0, "distance": 0.0},
    {"level": 1, "ratio": 0.5, "distance": 6.0},
    {"level": 2, "ratio": 0.2, "distance": 12.0},
    {"level": 3, "ratio": 0.05, "distance": 25.0},
    {"level": 4, "ratio": 0.01, "distance": 40.0},
]


@dataclass
class LodFile:
    level: int
    ratio: float
    distance: float
    filename: str
    triangles: int
    bytes: int


# Per-source-key locks so concurrent requests don't build the same model twice.
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(key: str) -> threading.Lock:
    with _locks_guard:
        lock = _locks.get(key)
        if lock is None:
            lock = threading.Lock()
            _locks[key] = lock
        return lock


def source_key(source: Path) -> str:
    """Stable cache key based on path + size + mtime."""
    st = source.stat()
    raw = f"{source.name}:{st.st_size}:{int(st.st_mtime)}"
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def count_triangles(glb_path: Path) -> int:
    """Best-effort triangle count by parsing the GLB JSON chunk."""
    try:
        data = glb_path.read_bytes()
        if data[:4] != b"glTF":
            return 0
        # GLB header: magic(4) version(4) length(4), then chunks.
        offset = 12
        json_len = struct.unpack_from("<I", data, offset)[0]
        offset += 8  # skip chunk length + type
        gltf = json.loads(data[offset : offset + json_len].decode("utf-8"))
        accessors = gltf.get("accessors", [])
        total = 0
        for mesh in gltf.get("meshes", []):
            for prim in mesh.get("primitives", []):
                mode = prim.get("mode", 4)  # 4 == TRIANGLES
                if mode != 4:
                    continue
                idx = prim.get("indices")
                if idx is not None and idx < len(accessors):
                    total += accessors[idx].get("count", 0) // 3
                else:
                    pos = prim.get("attributes", {}).get("POSITION")
                    if pos is not None and pos < len(accessors):
                        total += accessors[pos].get("count", 0) // 3
        return total
    except Exception:
        return 0


def _run_gltfpack(source: Path, out: Path, ratio: float, aggressive: bool = False) -> None:
    cmd = [GLTFPACK, "-i", str(source), "-o", str(out)]
    if ratio < 1.0:
        # -si simplifies to the given triangle ratio. In normal mode -slb locks
        # mesh borders so silhouettes stay intact; aggressive mode (-sa) ignores
        # borders/seams and can reach much lower triangle counts at some quality
        # cost.
        cmd += ["-si", f"{ratio:g}"]
        cmd += ["-sa"] if aggressive else ["-slb"]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if proc.returncode != 0 or not out.exists():
        raise RuntimeError(
            f"gltfpack failed for {source.name} (ratio={ratio}): "
            f"{proc.stderr.strip() or proc.stdout.strip()}"
        )


def build_lods(source: Path, cache_dir: Path) -> list[LodFile]:
    """Generate (or load cached) LOD files for a source mesh.

    Returns the list of produced levels. Raises on failure (e.g. a glTF that
    references missing external buffers/textures).
    """
    key = source_key(source)
    lock = _lock_for(key)
    with lock:
        out_dir = cache_dir / key
        manifest_path = out_dir / "lods.json"
        if manifest_path.exists():
            try:
                cached = json.loads(manifest_path.read_text())
                if all((out_dir / f["filename"]).exists() for f in cached):
                    return [LodFile(**f) for f in cached]
            except Exception:
                pass  # rebuild on any inconsistency

        out_dir.mkdir(parents=True, exist_ok=True)
        results: list[LodFile] = []
        for spec in LOD_LEVELS:
            out_file = out_dir / f"lod{spec['level']}.glb"
            _run_gltfpack(source, out_file, spec["ratio"])
            results.append(
                LodFile(
                    level=spec["level"],
                    ratio=spec["ratio"],
                    distance=spec["distance"],
                    filename=out_file.name,
                    triangles=count_triangles(out_file),
                    bytes=out_file.stat().st_size,
                )
            )

        manifest_path.write_text(json.dumps([asdict(r) for r in results], indent=2))
        return results


def cached_lod_dir(source: Path, cache_dir: Path) -> Path:
    return cache_dir / source_key(source)


def build_custom(
    source: Path, cache_dir: Path, ratio: float, aggressive: bool = False
) -> dict:
    """Generate (or load cached) a single custom-simplified ``.glb``.

    ``ratio`` is the fraction of triangles to keep (0.005 .. 1.0). Results are
    cached per ratio + mode so repeated requests are instant.
    """
    ratio = max(0.00001, min(1.0, float(ratio)))
    key = source_key(source)
    tag = f"r{int(round(ratio * 1_000_000)):07d}" + ("a" if aggressive else "")
    lock = _lock_for(f"{key}:custom:{tag}")
    with lock:
        out_dir = cache_dir / key / "custom"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / f"{tag}.glb"
        if not out_file.exists():
            _run_gltfpack(source, out_file, ratio, aggressive=aggressive)
        return {
            "ratio": ratio,
            "aggressive": aggressive,
            "triangles": count_triangles(out_file),
            "bytes": out_file.stat().st_size,
            "path": out_file,
        }
