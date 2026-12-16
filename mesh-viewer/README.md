# mesh-viewer

A web service to view and simplify 3D meshes in the browser. Drop `.glb` / `.gltf` files into a local `models/` folder, open the app, and explore them with automatic **Level of Detail (LOD)** switching, custom triangle reduction, and export.

Before any mesh reaches the browser it is run through [`gltfpack`](https://github.com/zeux/meshoptimizer), which simplifies and quantizes geometry into self-contained `.glb` files that Three.js loads natively (no extra decoder).

## Screenshots

![Mesh Viewer — sidebar with LOD levels, display toggles, and triangle reduction](./screenshots/Screenshot%202026-06-03%20185619.png)

The viewer showing a loaded model with automatic LOD switching (HUD: active level, triangle count, camera distance), per-level stats and downloads, wireframe/texture toggles, and custom triangle reduction.

## Features

- **Automatic LOD** — five pre-generated detail levels (100% → 50% → 20% → 5% → 1%); the viewer swaps levels based on camera distance.
- **Custom reduction** — enter a target triangle count, preview the result, and download it.
- **Aggressive simplification** — optional mode that ignores mesh seams to reach very low triangle counts (needed for targets well below ~5% on dense meshes).
- **Download** — export any LOD level or custom reduction as `.glb`.
- **Display toggles** — wireframe and show/hide textures.

## Architecture

```
Browser (React + Three.js)              Container
┌────────────────────────────┐         ┌─────────────────────────────────────────┐
│  THREE.LOD                  │  HTTP  │  FastAPI (Python)                        │
│   ├─ LOD0  100%             │◄───────┤   GET /api/models                        │
│   ├─ LOD1   50%             │        │   GET /api/models/{id}/manifest          │
│   ├─ LOD2   20%             │        │   GET /api/models/{id}/lod/{level}       │
│   ├─ LOD3    5%             │        │   GET /api/models/{id}/custom            │
│   └─ LOD4    1%             │        │   GET /api/models/{id}/custom/file       │
└────────────────────────────┘         │                                          │
                                       │  gltfpack ─ simplify + quantize ──► cache │
                                       │                                          │
                                       │  ./models (bind-mount, read-only)         │
                                       └─────────────────────────────────────────┘
```

| Part | Role |
|------|------|
| `backend/` | FastAPI app: discovers meshes, runs `gltfpack`, caches LOD/custom outputs keyed by file size + mtime. |
| `backend/app/lod.py` | LOD pipeline and custom simplification (`-si` ratio, `-slb` or `-sa`). |
| `frontend/` | React + Vite + Three.js viewer with orbit controls, LOD HUD, and sidebar controls. |
| `models/` | Source meshes (gitignored; create locally and mount into the container). |
| `docker-compose.yml` | Single service; mounts `./models` and a named volume for the LOD cache. |

## Quick start

```bash
mkdir -p models
# copy your .glb / .gltf files into models/
docker compose up --build
```

Open <http://localhost:8000>, pick a model in the sidebar, and orbit with the mouse. The first load for a large mesh triggers LOD generation (cached afterwards). Zoom out to see detail levels drop, or click **LOD 0…4** to force one.

### Reduce triangles

1. Enter a **target triangle count** (or use the slider).
2. For low targets (e.g. hundreds of triangles on a multi-million-triangle mesh), enable **Aggressive**.
3. Click **Reduce & preview**, then **Download .glb** if you want the file.

The result panel shows achieved vs. requested counts. Border-locked simplification (default) preserves silhouettes and UV seams but may stop above your target; aggressive mode (`-sa`) can go much lower at some quality cost.

## Adding models

Copy `.glb` or self-contained `.gltf` files into `models/` and refresh the page — no image rebuild needed.

> **`.gltf` with external assets:** files that reference a separate `scene.bin` or textures must include those files next to the `.gltf`. Otherwise `gltfpack` cannot read the mesh and the API returns 422. `.glb` files are self-contained and always work.

The `models/` directory is listed in `.gitignore` so large assets are not committed. Each clone needs its own local `models/` folder.

## API

| Endpoint | Description |
|----------|-------------|
| `GET /api/health` | Health check |
| `GET /api/models` | List discovered meshes |
| `GET /api/models/{id}/manifest` | LOD manifest (generates/caches levels on first call) |
| `GET /api/models/{id}/lod/{level}` | Stream LOD `.glb` (`?download=true` for attachment) |
| `GET /api/models/{id}/custom?ratio=&aggressive=` | Custom simplification metadata |
| `GET /api/models/{id}/custom/file?ratio=&aggressive=` | Stream custom `.glb` (`?download=true`) |

`ratio` is the fraction of triangles to keep (0.00001–1.0). For a target count `T` and full mesh count `F`, use `ratio = T / F`.

## Local development (without Docker)

**Backend** (requires [`gltfpack`](https://github.com/zeux/meshoptimizer/releases) on `PATH`):

```bash
cd backend
pip install -r requirements.txt
mkdir -p ../models ../.cache
MODELS_DIR=../models CACHE_DIR=../.cache STATIC_DIR=../frontend/dist \
  uvicorn app.main:app --reload --port 8000
```

**Frontend** (proxies `/api` to port 8000):

```bash
cd frontend
npm install
npm run dev
```

Build the frontend before running the backend without Vite dev server:

```bash
cd frontend && npm run build
```

## Configuration

| Variable | Default | Purpose |
|----------|---------|---------|
| `MODELS_DIR` | `/app/models` | Source mesh directory |
| `CACHE_DIR` | `/app/cache` | Generated LOD / custom `.glb` cache |
| `STATIC_DIR` | `/app/static` | Built frontend (served at `/`) |

Default LOD ratios and camera switch distances are defined in `backend/app/lod.py` (`LOD_LEVELS`).

## Project layout

```
mesh-viewer/
├── backend/app/       # FastAPI + LOD pipeline
├── frontend/src/      # React viewer
├── screenshots/       # README images
├── models/            # your meshes (gitignored, not in repo)
├── docker-compose.yml
├── Dockerfile
└── README.md
```
