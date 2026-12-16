from __future__ import annotations

from dataclasses import asdict

import numpy as np

from hive.config import Config
from hive.drone import HiveDrone
from hive.mind.coverage import union_mapped_fraction
from hive.mind.occupancy import voxel_center
from hive.sim.crazyflie import Crazyflie21
from hive.sim.radio import RadioChannel, largest_group
from hive.sim.world import World
from hive.types import VoxelState


class HiveEngine:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.world = World(cfg)
        self.radio = RadioChannel(float(cfg.get("radio.range_m")))
        self.rng = np.random.default_rng(cfg.seed)
        self.drones: list[HiveDrone] = []
        self.time = 0.0
        self.dt = 0.05
        self.hive_stride = 2
        self.paused = False
        self.ticks = 0
        self._spawn()

    def _spawn(self) -> None:
        self.drones.clear()
        for i, pos in enumerate(self.world.spawn_positions(self.cfg.n)):
            body = Crazyflie21(self.cfg, i, pos)
            self.drones.append(HiveDrone(self.cfg, body, self.world, self.rng))
        self.world.retune_pad(self.cfg.n)
        self.time = 0.0
        self.ticks = 0

    def resize(self, n: int) -> None:
        if n < 3 or n > 100:
            raise ValueError("n must be 3..100")
        old = len(self.drones)
        self.cfg.raw["swarm"]["n"] = n
        if n == old:
            return
        if n < old:
            for d in self.drones[n:]:
                self.fail(d.drone_id)
            self.drones = self.drones[:n]
        else:
            occupied = [d.body.position.copy() for d in self.drones]
            extras = self.world.spawn_extra(n - old, occupied)
            for i, pos in enumerate(extras, start=old):
                body = Crazyflie21(self.cfg, i, pos)
                self.drones.append(HiveDrone(self.cfg, body, self.world, self.rng))
        for d in self.drones:
            d.retune_swarm_size(n)
        self.world.retune_sweep()
        self.world.retune_pad(n)

    def configure_world(
        self,
        n_targets: int | None = None,
        n_obstacles: int | None = None,
        target_radius_m: float | None = None,
        area_m2: float | None = None,
    ) -> None:
        world_cfg = self.cfg.raw.setdefault("world", {})
        mission_cfg = self.cfg.raw.setdefault("mission", {})
        if n_targets is not None:
            if n_targets < 1 or n_targets > 16:
                raise ValueError("n_targets must be 1..16")
            world_cfg["n_targets"] = int(n_targets)
        if n_obstacles is not None:
            if n_obstacles < 0 or n_obstacles > 80:
                raise ValueError("n_obstacles must be 0..80")
            world_cfg["n_obstacles"] = int(n_obstacles)
        if target_radius_m is not None:
            if target_radius_m < 1.0 or target_radius_m > 80.0:
                raise ValueError("target_radius_m must be 1..80")
            mission_cfg["complete_radius_m"] = float(target_radius_m)
        if area_m2 is not None:
            if area_m2 < 100.0 or area_m2 > 2500.0:
                raise ValueError("area_m2 must be 100..2500")
            world_cfg["area_m2"] = float(area_m2)
        scale = self.world.apply_layout(n_targets, n_obstacles, target_radius_m, area_m2)
        if abs(scale - 1.0) > 1e-9:
            for d in self.drones:
                d.body.position[0] *= scale
                d.body.position[1] *= scale
                d.body.position = self.world.clamp(d.body.position)
                d.retune_world_size(scale)

    def reset(self, scenario: str | None = None, seed: int | None = None) -> None:
        if scenario:
            self.cfg.raw["scenario"] = scenario
        if seed is not None:
            self.cfg.raw["swarm"]["seed"] = seed
            self.rng = np.random.default_rng(seed)
        self.world = World(self.cfg)
        self._spawn()

    def fail(self, drone_id: int) -> None:
        for d in self.drones:
            if d.drone_id == drone_id:
                d.body.fail()
            else:
                d.mesh.fail_node(drone_id)
                d.election.alive_ids.discard(drone_id)
                if d.election.leader_id == drone_id:
                    d.election.leader_id = None

    def step(self) -> None:
        if self.paused:
            return
        now = self.time
        hive = self.ticks % self.hive_stride == 0
        positions = {d.drone_id: d.body.position.copy() for d in self.drones if d.body.alive}
        if hive:
            for d in self.drones:
                d.sense(now)
                d.gossip_out(self.radio, positions, now)
            # Wall and lane shouts hop the mesh this tick, so a crate seen at
            # the front of the pack is in everyone else's map before they fly.
            for _ in range(4):
                heard = False
                for d in self.drones:
                    msgs = self.radio.drain(d.drone_id)
                    if not msgs:
                        continue
                    heard = True
                    d.ingest(msgs, now, self.radio, positions)
                if not heard:
                    break
            for d in self.drones:
                d.election_tick(now, self.radio, positions)
        self.world.pad.tick(
            [d.body for d in self.drones],
            self.dt,
            float(self.cfg.get("crazyflie.hover_z_m")),
            self.world.mission.kind != "idle",
        )
        # Only what is in the air counts toward a plan; a drone still on the
        # apron cannot hold a station.
        flying = [d for d in self.drones if d.body.alive and d.body.airborne]
        if self.world.mission.kind == "seek":
            self.world.sweep.tick([(d.drone_id, d.body.position) for d in flying], self.dt)
        if self.world.mission.kind == "recon" and flying:
            self.world.recon.tick(
                self.world.targets,
                [d.drone_id for d in flying],
                {d.drone_id: d.body.position.copy() for d in flying},
                self.world.ground_station,
                float(self.cfg.get("radio.range_m", 8.0)) * 0.8,
                float(self.cfg.get("mission.complete_radius_m", 1.0)),
            )
        if self.world.mission.kind == "patrol" and flying:
            centroid = np.mean([d.body.position for d in flying], axis=0)
            self.world.patrol.tick(
                [t for t in self.world.targets if t.discovered],
                [d.drone_id for d in flying],
                centroid,
                now,
                float(self.cfg.get("radio.range_m", 8.0)),
                float(self.cfg.get("mission.complete_radius_m", 1.0)),
                self.dt,
                {d.drone_id: d.body.position.copy() for d in flying},
            )
        for d in self.drones:
            if not d.body.alive or not d.body.airborne:
                continue
            nearby = []
            radio_r = self.radio.range_m
            for o in self.drones:
                if o.drone_id == d.drone_id or not o.body.alive:
                    continue
                dist = float(np.linalg.norm(o.body.position - d.body.position))
                if dist <= radio_r:
                    nearby.append((dist, o.body.position.copy()))
            nearby.sort(key=lambda item: item[0])
            nbrs = [p for _, p in nearby[:12]]
            accel = d.decide(now, nbrs)
            wind = self.rng.normal(0.0, 0.02, size=3)
            d.body.apply_accel(accel, self.dt, wind)
            ejected = self.world.eject(d.body.position)
            if ejected is not d.body.position and not np.allclose(ejected, d.body.position):
                d.body.position = ejected
                d.body.velocity *= 0.25
            d.body.position = self.world.clamp(d.body.position)
            if d.body.position[2] < 0.15 and d.body.airborne:
                d.body.position[2] = float(self.cfg.get("crazyflie.hover_z_m")) * 0.5
        self._soft_collisions()
        self._tag_relays()
        self._update_coverage()
        self.world.mission.tick(self)
        self.time += self.dt
        self.ticks += 1

    def start_mission(self, kind: str) -> dict:
        self.world.mission.start(kind, self)
        return self.world.mission.to_dict(self)

    def suspend_mission(self) -> dict:
        self.world.mission.suspend(self)
        return self.world.mission.to_dict(self)

    def resume_mission(self) -> dict:
        self.world.mission.resume(self)
        return self.world.mission.to_dict(self)

    def abort_mission(self) -> dict:
        self.world.mission.abort(self)
        return self.world.mission.to_dict(self)

    def _update_coverage(self) -> None:
        res = self.world.coverage_res
        need = float(self.cfg.get("mission.complete_frac", 1.0))
        grids = [d.grid for d in self.drones if d.body.alive]
        for tgt in self.world.targets:
            if not tgt.discovered:
                tgt.coverage_frac = 0.0
                continue
            if not tgt.coverage_keys:
                tgt.coverage_frac = 0.0
                continue
            if tgt.completed:
                tgt.coverage_frac = 1.0
                continue
            frac = union_mapped_fraction(grids, tgt.coverage_keys, res)
            tgt.coverage_frac = frac
            if frac >= need:
                tgt.completed = True
                tgt.coverage_frac = 1.0
                self.world.begin_border_search(tgt)
                if self.world.mission.kind != "seek":
                    for d in self.drones:
                        d.reset_search()

    def _tag_relays(self) -> None:
        """Only drones another node routes through are relays — never parked for base."""
        used: set[int] = set()
        for d in self.drones:
            hop = d.mesh.next_hop
            if hop is not None and hop >= 0:
                used.add(hop)
        for d in self.drones:
            d.mesh.i_am_relay = d.body.alive and d.drone_id in used

    def _soft_collisions(self) -> None:
        alive = [d for d in self.drones if d.body.alive]
        for i, a in enumerate(alive):
            for b in alive[i + 1 :]:
                delta = a.body.position - b.body.position
                dist = float(np.linalg.norm(delta))
                min_d = a.body.collision_r + b.body.collision_r + 0.06
                if dist < min_d and dist > 1e-6:
                    push = (min_d - dist) * 0.5 * (delta / dist)
                    a.body.position += push
                    b.body.position -= push

    def snapshot(self, inspect_id: int | None = None) -> dict:
        drones = []
        for d in self.drones:
            hears = self.radio.in_range(d.body.position, self.world.ground_station)
            row = asdict(d.snapshot(hears_gs=hears))
            row["ranger"] = d.ranger_hits
            row["vision"] = d.vision_hits
            drones.append(row)
        display_res = float(self.cfg.get("occupancy.display_res_m", 1.0))
        occupancy = self._global_ground_map(display_res)
        occupancy_source = "global"
        links = []
        for d in self.drones:
            if not d.body.alive:
                continue
            for n in d.mesh.neighbors:
                if d.drone_id < n:
                    links.append([d.drone_id, n])
            if d.mesh.hops_to_gs == 1:
                links.append([d.drone_id, -1])
        lanes = []
        seen_lanes: set[tuple] = set()
        for d in self.drones:
            if not d.body.alive:
                continue
            for row in d.lanes.snapshot(self.time):
                key = (round(row["via"][0], 1), round(row["via"][1], 1), row["src"])
                if key in seen_lanes:
                    continue
                seen_lanes.add(key)
                lanes.append(row)
        leader = next((d.drone_id for d in self.drones if d.election.leader_id == d.drone_id), None)
        return {
            "time": self.time,
            "ticks": self.ticks,
            "paused": self.paused,
            "n": self.cfg.n,
            "scenario": self.cfg.scenario,
            "platform": self.cfg.get("crazyflie.model"),
            "world": self.world.to_snapshot(),
            "drones": drones,
            "occupancy": occupancy,
            "occupancy_source": occupancy_source,
            "occupancy_resolution": display_res,
            "links": links,
            "lanes": lanes,
            "leader": leader,
            "metrics": self.metrics(),
            "mission": self.world.mission.to_dict(self),
        }

    def inspect(self, drone_id: int) -> dict:
        if drone_id < 0 or drone_id >= len(self.drones):
            raise KeyError(drone_id)
        d = self.drones[drone_id]
        hears = self.radio.in_range(d.body.position, self.world.ground_station)
        out = asdict(d.snapshot(hears_gs=hears))
        out["occupancy"] = d.grid.occupied_snapshot()
        out["occupancy_source"] = f"drone {drone_id} local"
        out["slam"] = [
            {
                "id": lm.lm_id,
                "position": list(lm.position),
                "observers": sorted(lm.observers),
                "variance": lm.variance,
            }
            for lm in d.slam.landmarks.values()
        ]
        out["mesh"] = d.mesh.snapshot()
        out["intents"] = [
            {
                "drone_id": intent.drone_id,
                "sector": intent.sector,
                "waypoint": list(intent.waypoint),
                "eta_s": intent.eta_s,
            }
            for intent in d.intents.intents.values()
        ]
        return out

    def _global_ground_map(self, display_res: float, limit: int = 24000) -> list[dict]:
        """Collapse every local 3D grid onto a 2D floor map for the dashboard."""
        floor: dict[tuple[int, int], int] = {}
        src_res = float(self.cfg.get("occupancy.resolution_m"))
        for d in self.drones:
            for key, cell in d.grid.cells.items():
                if cell.state == VoxelState.UNKNOWN:
                    continue
                x, y, _z = voxel_center(key, src_res)
                ix = int(round(x / display_res))
                iy = int(round(y / display_res))
                rank = 2 if cell.state == VoxelState.OBSTACLE else 1
                prev = floor.get((ix, iy), 0)
                if rank > prev:
                    floor[(ix, iy)] = rank
        items = []
        for (ix, iy), state in floor.items():
            items.append({"k": [ix, iy], "s": state})
            if len(items) >= limit:
                break
        return items

    def metrics(self) -> dict:
        alive = [d for d in self.drones if d.body.alive]
        union_known = 0
        seen: set[tuple[int, int, int]] = set()
        for d in self.drones:
            for key, cell in d.grid.cells.items():
                if cell.state != VoxelState.UNKNOWN:
                    seen.add(key)
        union_known = len(seen)
        mapped = max((d.grid.known_count() for d in self.drones), default=0)
        slam = max((len(d.slam.landmarks) for d in self.drones), default=0)
        claimed = sum(1 for t in self.world.targets if t.claimed_by is not None)
        done = sum(1 for t in self.world.targets if t.completed)
        connected = sum(1 for d in alive if d.mesh.hops_to_gs is not None)
        relays = sum(1 for d in alive if d.mesh.i_am_relay)
        on_pad = sum(1 for d in alive if not d.body.airborne)
        flying = {d.drone_id: d.body.position for d in alive if d.body.airborne}
        return {
            "alive": len(alive),
            "on_pad": on_pad,
            "mapped_voxels": union_known,
            "largest_local_map": mapped,
            "slam_landmarks": slam,
            "targets_claimed": claimed,
            "targets_done": done,
            "targets_found": sum(1 for t in self.world.targets if t.discovered),
            "targets_total": len(self.world.targets),
            "active_target": None if self.world.active_target() is None else self.world.active_target().target_id,
            "searching": self.world.mission.kind == "seek",
            "returning_to_base": False,
            "connected_to_gs": connected,
            "largest_group": largest_group(flying, self.radio.range_m),
            "relays": relays,
            "mean_battery": float(np.mean([d.body.battery for d in alive])) if alive else 0.0,
        }
