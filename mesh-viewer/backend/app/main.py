"""Mesh viewer backend.

Serves a small REST API that:
  * lists meshes found in the mounted models directory,
  * lazily generates multi-LOD ``.glb`` variants for each mesh (via gltfpack),
  * streams the generated LOD files to the Three.js frontend.

It also serves the built React frontend as static files.
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import lod, registry

MODELS_DIR = Path(os.environ.get("MODELS_DIR", "/app/models"))
CACHE_DIR = Path(os.environ.get("CACHE_DIR", "/app/cache"))
STATIC_DIR = Path(os.environ.get("STATIC_DIR", "/app/static"))

CACHE_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Mesh Viewer", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _resolve(model_id: str) -> Path:
    source = registry.discover(MODELS_DIR).get(model_id)
    if source is None:
        raise HTTPException(status_code=404, detail=f"Unknown model '{model_id}'")
    return source


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "models_dir": str(MODELS_DIR)}


@app.get("/api/models")
def list_models() -> list[dict]:
    models = registry.discover(MODELS_DIR)
    return [
        {
            "id": model_id,
            "name": source.stem.replace("_", " ").title(),
            "filename": source.name,
            "format": source.suffix.lstrip(".").lower(),
            "bytes": source.stat().st_size,
        }
        for model_id, source in models.items()
    ]


@app.get("/api/models/{model_id}/manifest")
def model_manifest(model_id: str) -> dict:
    source = _resolve(model_id)
    try:
        lods = lod.build_lods(source, CACHE_DIR)
    except Exception as exc:  # noqa: BLE001 - surface a useful message
        raise HTTPException(
            status_code=422,
            detail=f"Could not process '{source.name}': {exc}",
        )
    return {
        "id": model_id,
        "name": source.stem.replace("_", " ").title(),
        "filename": source.name,
        "lods": [
            {
                "level": l.level,
                "ratio": l.ratio,
                "distance": l.distance,
                "triangles": l.triangles,
                "bytes": l.bytes,
                "url": f"/api/models/{model_id}/lod/{l.level}",
            }
            for l in lods
        ],
    }


def _glb_response(path: Path, download_name: str, download: bool) -> FileResponse:
    return FileResponse(
        path,
        media_type="model/gltf-binary",
        filename=download_name if download else None,
        content_disposition_type="attachment" if download else "inline",
    )


@app.get("/api/models/{model_id}/lod/{level}")
def model_lod(model_id: str, level: int, download: bool = False) -> FileResponse:
    source = _resolve(model_id)
    try:
        lods = lod.build_lods(source, CACHE_DIR)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=str(exc))

    match = next((l for l in lods if l.level == level), None)
    if match is None:
        raise HTTPException(status_code=404, detail=f"No LOD level {level}")

    path = lod.cached_lod_dir(source, CACHE_DIR) / match.filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="LOD file missing")
    return _glb_response(path, f"{model_id}_lod{level}.glb", download)


@app.get("/api/models/{model_id}/custom")
def model_custom(
    model_id: str,
    ratio: float = Query(0.5, ge=0.00001, le=1.0),
    aggressive: bool = False,
) -> dict:
    """Generate a single mesh simplified to `ratio` of its triangles."""
    source = _resolve(model_id)
    try:
        info = lod.build_custom(source, CACHE_DIR, ratio, aggressive)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=str(exc))
    q = f"ratio={info['ratio']}&aggressive={'true' if aggressive else 'false'}"
    return {
        "ratio": info["ratio"],
        "aggressive": info["aggressive"],
        "triangles": info["triangles"],
        "bytes": info["bytes"],
        "url": f"/api/models/{model_id}/custom/file?{q}",
        "download_url": f"/api/models/{model_id}/custom/file?{q}&download=true",
    }


@app.get("/api/models/{model_id}/custom/file")
def model_custom_file(
    model_id: str,
    ratio: float = Query(..., ge=0.00001, le=1.0),
    aggressive: bool = False,
    download: bool = False,
) -> FileResponse:
    source = _resolve(model_id)
    try:
        info = lod.build_custom(source, CACHE_DIR, ratio, aggressive)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=str(exc))
    pct = int(round(info["ratio"] * 100))
    name = f"{model_id}_{pct}pct{'_aggr' if aggressive else ''}.glb"
    return _glb_response(info["path"], name, download)


# --- Static frontend -------------------------------------------------------
# Serve the built SPA last so it does not shadow the API routes above.
if STATIC_DIR.exists():
    app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
