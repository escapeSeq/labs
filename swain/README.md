# Hive — Crazyflie 2.1 hive-mind simulation

Leaderless swarm simulation for **Bitcraze Crazyflie 2.1** (SKU 114991551). Each agent is a 29 g nano-quad with Multi-ranger + Flow sensing, a 250 mAh / 7-minute battery, and a range-limited 2.4 GHz radio. The hive mind is fully decentralized: no central planner, no global map bus.

Swarm size is **3–100** drones. The dashboard binds to **8090** so it does not collide with other local apps on 8080.

The stack runs in Docker.

```bash
cd hive
docker compose up --build
```

Open [http://localhost:8090](http://localhost:8090).

```bash
# 3 drones
HIVE_N=3 docker compose up --build

# 100 drones
HIVE_N=100 docker compose up --build

# Headless timing / metrics
HIVE_N=24 docker compose --profile bench run --rm bench
```

## What the hive actually does

| # | Mechanism | How it stays leaderless |
|---|-----------|-------------------------|
| 1 | **Shared occupancy grid** | Sparse 3D voxels (`Empty / Unknown / Obstacle / Drone-ID`). CRDT merge: Obstacle beats Unknown; newer timestamp wins for drone cells. Empty cells stay local; a wall is shouted down the mesh the same tick it is seen, and the drone that finds a way around keeps broadcasting that via so the rest of the pack fly the same lane. |
| 2 | **Intent broadcast** | Each drone publishes “I will be in sector X in ~2 s”. Last-writer-wins reservation with expiry. Same-waypoint conflict → **lower ID yields**. |
| 3 | **Consensus-free auction** | Score = distance + (1−battery) + (1−payload). Gossip the score. Lowest score claims; others withdraw when they hear the claim. |
| 4 | **Virtual potential fields** | Attraction to goal, repulsion from obstacles, separation from neighbors, cohesion to the local centroid. Acceleration is the sum — flocking without a formation solver. |
| 5 | **Bully election (fallback)** | Highest ID becomes a temporary comms-relay coordinator. Re-elects on heartbeat timeout. Not used for tasking. |
| 6 | **Distributed SLAM** | Noisy landmark observations, inverse-variance fuse on contact, loop closures when two drones share a landmark. No central map server. |
| 7 | **Relay mesh** | OLSR-style HELLO / 2-hop MPR + Dijkstra toward the ground station. High-battery drones volunteer as relays; failed relays drop out and the graph re-routes. A link expires unless HELLOs keep proving it, so “no route home” is a state the swarm can actually reach — and work in. |

## Platform model

Values from the [Crazyflie 2.1 datasheet](https://www.bitcraze.io/documentation/hardware/crazyflie_2_1/crazyflie_2_1-datasheet.pdf):

| Spec | Value |
|------|--------|
| Mass | 29 g |
| Size | 92 × 92 × 29 mm |
| Battery | 250 mAh LiPo, ~7 min |
| Recharge | ~7 min on the pad, so a sortie costs its own turnaround |
| Max payload | 15 g |
| Radio | 2.4 GHz ISM (Crazyradio PA > 1 km LOS; indoor default 8 m) |
| MCU | STM32F405 + nRF51822 |
| IMU | BMI088 + BMP388 |

Dynamics follow the firmware **high-level commander**: velocity setpoints tracked by a first-order lag, clamped to 2 m/s and 4 m/s² (indoor Flow-deck envelope). Sensing is a Multi-ranger (4 m, F/B/L/R/U) plus downward ToF.

A mission starts with the whole apron lifting off at once, and the swarm keeps somebody up from there by staggering its charges instead of its launches. Each airframe holds a slot in the turn order that **rotates every sortie**: on each cycle one drone flies its pack out while the others break off progressively earlier, charge, and relaunch — so returns stay spread and roughly half the swarm is airborne at any moment. Nobody is held back to maintain a radio link home; drones turn for the pad when their rotation slot says it is time, while they still have pack to get there.

## Perimeter watch

The watch does not lean on the ground station. No drone is held back to carry a signal home, and a ring only joins the watch when its own watchers can hear the ring beside it, so every airframe out there is walking a perimeter and the swarm is free to work well past radio reach of base.

That leaves the charge cycle to solve, since a drone on the deck is deaf and cannot be told where the swarm drifted to. So the arrangement is made before it goes: the ring it was walking, and the bearing that ring will have turned to by the time it is back, priced from the flight home, the charge that flight leaves it needing, and the flight back out. The booking sits in shared memory, and both sides hold to it without another word. The drone flies to that spot off charge and waits there.

From the hour it is due, the swarm owes it company. If the watch is still on that ring the pickup is free — the arc comes round. If the watch has moved on, the nearest few watchers string themselves out toward it at radio spacing so it has someone to talk to when it arrives, and the ring they left closes up behind them; the whole swarm never has to show up, but nobody in the line is ever out of earshot of the next. A drone stranded beyond the reach of such a line turns the entire watch around.

One process steps every Crazyflie concurrently. That is the only way 100 units stay interactive — one Webots/Gazebo instance per airframe will not. For a handful of vehicles with official meshes, Bitcraze’s [crazyflie-simulation](https://github.com/bitcraze/crazyflie-simulation) Webots worlds and [Crazyswarm2](https://imrclab.github.io/crazyswarm2/) SITL remain the hardware-faithful next step.

## Dashboard

The page at `:8090` is a top-down live view:

- occupancy patches, radio mesh, intent lines, SLAM landmarks
- N slider 3–100, scenario switch, pause, fail-a-random-drone
- live metrics: mapped voxels, claims, GS connectivity, biggest in-touch group, relays, battery, current leader

Scenarios: `mixed` (default), `warehouse`, `search`, `flock`, `relay`.

## API

| Method | Path | |
|--------|------|---|
| GET | `/state` | full snapshot |
| GET | `/health` | liveness |
| WS | `/stream` | ~8 Hz snapshots |
| POST | `/resize` | `{"n": 24}` |
| POST | `/reset` | `{"scenario":"relay","seed":2,"n":12}` |
| POST | `/pause` | toggle |
| POST | `/fail/{id}` | kill one airframe (mesh + election recover) |

## Local (no Docker)

```bash
pip install -r requirements.txt
python -m hive.cli serve
python -m hive.cli bench --n 12 --seconds 15
pytest
```

## Layout

```
hive/           plant + hive-mind + API
mind/           occupancy, merkle, intent, auction, fields, election, slam, mesh
sim/            Crazyflie 2.1 body, world, radio, engine
web/            dashboard
configs/        default.yaml
```
