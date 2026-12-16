# Newton Cradle

A React-based 3D Newton's cradle with **physically faithful pendulum-chain dynamics**, **PBR chrome materials**, and optional **GPU path tracing**.

![Newton Cradle screenshot](screenshots/screenshot.png)

## Features

- **Physics**: Five pendulum balls connected by Hertzian contact springs (nonlinear `F = k·δ^1.5`) with Hunt–Crossley dissipation. Symplectic Euler integration with fixed sub-steps propagates a solitary compression wave through the row — the real “one in, one out” mechanism, not a tuned approximation.
- **Rendering**: Chrome balls and tube frame via Three.js `MeshPhysicalMaterial` with warehouse environment reflections; optional GPU path tracing for converged, ray-traced lighting once the cradle settles.
- **Classic tube frame**: Polished chrome bent-tube cradle with V-string suspension, resting on the ground.
- **Interactive**: Grab and pull any ball along its pendulum arc, release to drive the chain, orbit camera, toggle ray tracing, reset.

## Prerequisites

- [Docker](https://docs.docker.com/get-docker/) and [Docker Compose](https://docs.docker.com/compose/)

For local development without Docker: Node.js 18+.

## Getting Started

From the project root:

```bash
docker-compose up --build
```

On Windows, you can also double-click `start.bat` or run it from a terminal — it does the same thing.

Open **http://localhost:3000** in a WebGL2-capable browser.

Stop with `Ctrl+C` or:

```bash
docker-compose down
```

### Local development (no Docker)

```bash
cd frontend
npm install
npm run dev
```

## Controls

| Action | Control |
|--------|---------|
| Grab / pull a ball | Left-click + drag on a ball |
| Orbit camera | Right-click + drag |
| Zoom | Mouse wheel |
| Ray tracing | Toggle in the header (converges when the cradle is still) |
| Reset | Reset button |

## Technology Stack

- **React** + **Vite**
- **Three.js** + **React Three Fiber** + **Drei**
- **@react-three/gpu-pathtracer** — optional GPU path tracing
- Custom pendulum-chain integrator with Hertzian contacts (see `NewtonCradle.jsx`)

## Project Structure

```
newtons-cradle/
├── docker-compose.yml
├── start.bat              # Windows shortcut for docker-compose up --build
├── README.md
└── frontend/
    ├── Dockerfile         # Production (nginx)
    ├── Dockerfile.dev     # Development (Vite HMR)
    ├── src/
    │   ├── components/    # Scene3D, NewtonCradle, Frame
    │   ├── constants.js   # Physics + frame parameters
    │   └── App.jsx        # HUD, ray-tracing toggle
    └── ...
```

## Production Build

Switch `docker-compose.yml` to use `Dockerfile` instead of `Dockerfile.dev`, update the port mapping to `"8080:80"` (or similar), then:

```bash
docker-compose up --build
```

Or build locally:

```bash
cd frontend
npm run build
npm run preview
```

## Troubleshooting

- **Port in use**: Change `"3000:3000"` in `docker-compose.yml`
- **Black screen**: Ensure WebGL2 is enabled in your browser
- **Physics tuning**: Contact stiffness, dissipation, air damping, and frame dimensions live in `frontend/src/constants.js`
- **Ray tracing slow or noisy**: Path tracing accumulates samples while the cradle is still; let it settle after a swing

## License

MIT
