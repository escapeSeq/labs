from __future__ import annotations

import argparse
import json
import time

import uvicorn

from hive.config import Config
from hive.sim.engine import HiveEngine


def bench(n: int, seconds: float, scenario: str, seed: int) -> dict:
    cfg = Config()
    cfg.raw["swarm"]["n"] = n
    cfg.raw["swarm"]["seed"] = seed
    cfg.raw["scenario"] = scenario
    engine = HiveEngine(cfg)
    engine.start_mission("seek")
    ticks = int(seconds / engine.dt)
    t0 = time.perf_counter()
    for _ in range(ticks):
        engine.step()
    elapsed = time.perf_counter() - t0
    out = {
        "n": n,
        "scenario": scenario,
        "sim_seconds": engine.time,
        "wall_seconds": round(elapsed, 3),
        "realtime_factor": round(engine.time / max(elapsed, 1e-6), 2),
        "metrics": engine.metrics(),
    }
    print(json.dumps(out, indent=2))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Crazyflie 2.1 hive-mind simulator")
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="run the dashboard API")
    serve.add_argument("--host", default="0.0.0.0")
    serve.add_argument("--port", type=int, default=8090)
    b = sub.add_parser("bench", help="headless swarm benchmark")
    b.add_argument("--n", type=int, default=12)
    b.add_argument("--seconds", type=float, default=15.0)
    b.add_argument("--scenario", default="mixed")
    b.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    if args.cmd == "serve":
        uvicorn.run("hive.api:app", host=args.host, port=args.port, log_level="info")
    else:
        if args.n < 3 or args.n > 100:
            raise SystemExit("n must be 3..100")
        bench(args.n, args.seconds, args.scenario, args.seed)


if __name__ == "__main__":
    main()
