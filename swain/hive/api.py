from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from hive.config import Config
from hive.mind.mission import KINDS
from hive.sim.engine import HiveEngine

WEB = Path(__file__).resolve().parent.parent / "web"
engine = HiveEngine(Config())
_lock = asyncio.Lock()


class ResizeBody(BaseModel):
    n: int = Field(ge=3, le=100)


class ResetBody(BaseModel):
    scenario: str | None = None
    seed: int | None = None
    n: int | None = Field(default=None, ge=3, le=100)
    n_targets: int | None = Field(default=None, ge=1, le=16)
    n_obstacles: int | None = Field(default=None, ge=0, le=80)
    target_radius_m: float | None = Field(default=None, ge=1, le=80)
    area_m2: float | None = Field(default=None, ge=100, le=2500)


class WorldBody(BaseModel):
    n_targets: int | None = Field(default=None, ge=1, le=16)
    n_obstacles: int | None = Field(default=None, ge=0, le=80)
    target_radius_m: float | None = Field(default=None, ge=1, le=80)
    area_m2: float | None = Field(default=None, ge=100, le=2500)


class MissionBody(BaseModel):
    kind: str


@asynccontextmanager
async def lifespan(_app: FastAPI):
    task = asyncio.create_task(_run_loop())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="Hive", version="0.1.0", lifespan=lifespan)
if WEB.exists():
    app.mount("/static", StaticFiles(directory=WEB), name="static")


async def _run_loop() -> None:
    while True:
        async with _lock:
            engine.step()
        await asyncio.sleep(engine.dt)


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(WEB / "index.html")


@app.get("/health")
async def health() -> dict:
    return {"ok": True, "n": engine.cfg.n, "time": engine.time}


@app.get("/state")
async def state() -> dict:
    async with _lock:
        return engine.snapshot()


@app.get("/drones/{drone_id}")
async def inspect_drone(drone_id: int) -> dict:
    if drone_id < 0 or drone_id >= engine.cfg.n:
        raise HTTPException(404, "unknown drone")
    async with _lock:
        return engine.inspect(drone_id)


@app.post("/pause")
async def pause() -> dict:
    engine.paused = not engine.paused
    return {"paused": engine.paused}


@app.post("/resize")
async def resize(body: ResizeBody) -> dict:
    async with _lock:
        engine.resize(body.n)
    return engine.snapshot()


@app.post("/reset")
async def reset(body: ResetBody) -> dict:
    async with _lock:
        if body.n is not None:
            engine.cfg.raw["swarm"]["n"] = body.n
        if body.n_targets is not None:
            engine.cfg.raw.setdefault("world", {})["n_targets"] = body.n_targets
        if body.n_obstacles is not None:
            engine.cfg.raw.setdefault("world", {})["n_obstacles"] = body.n_obstacles
        if body.target_radius_m is not None:
            engine.cfg.raw.setdefault("mission", {})["complete_radius_m"] = body.target_radius_m
        if body.area_m2 is not None:
            engine.cfg.raw.setdefault("world", {})["area_m2"] = body.area_m2
            engine.cfg.sync_square_world()
        engine.reset(body.scenario, body.seed)
    return engine.snapshot()


@app.post("/world")
async def configure_world(body: WorldBody) -> dict:
    async with _lock:
        engine.configure_world(body.n_targets, body.n_obstacles, body.target_radius_m, body.area_m2)
    return engine.snapshot()


@app.post("/mission/start")
async def mission_start(body: MissionBody) -> dict:
    kind = body.kind.strip().lower()
    if kind not in KINDS:
        raise HTTPException(400, f"kind must be one of {', '.join(KINDS)}")
    async with _lock:
        engine.start_mission(kind)
        return engine.snapshot()


@app.post("/mission/suspend")
async def mission_suspend() -> dict:
    async with _lock:
        engine.suspend_mission()
        return engine.snapshot()


@app.post("/mission/resume")
async def mission_resume() -> dict:
    async with _lock:
        engine.resume_mission()
        return engine.snapshot()


@app.post("/mission/abort")
async def mission_abort() -> dict:
    async with _lock:
        engine.abort_mission()
        return engine.snapshot()


@app.post("/fail/{drone_id}")
async def fail(drone_id: int) -> dict:
    if drone_id < 0 or drone_id >= engine.cfg.n:
        raise HTTPException(404, "unknown drone")
    async with _lock:
        engine.fail(drone_id)
    return engine.snapshot()


@app.websocket("/stream")
async def stream(ws: WebSocket) -> None:
    await ws.accept()
    try:
        while True:
            async with _lock:
                snap = engine.snapshot()
            await ws.send_json(snap)
            await asyncio.sleep(0.12)
    except WebSocketDisconnect:
        return
