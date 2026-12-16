from __future__ import annotations

import math

import numpy as np

from hive.config import Config
from hive.mind.auction import DistributedAuction
from hive.mind.coverage import frontier_waypoint
from hive.mind.escape import (
    EscapeState,
    blocked_toward,
    closest_obstacle,
    flock_home,
    peer_detour,
    start_escape,
    step_escape,
)
from hive.mind.mission import assigned_target
from hive.mind.patrol import ring_omega, rtb_needed
from hive.mind.rendezvous import Meet, made_good_mps, ring_point, turnaround_s
from hive.mind.scout import WallAlert, behind, scout_gate, toward_xy, trail_toward
from hive.mind.recon import trail_station
from hive.mind.search import LawnmowerSearch, fit_search_lane
from hive.mind.election import BullyElection, Role
from hive.mind.intent import IntentBoard, sector_name
from hive.mind.lanes import Lane, LaneBoard
from hive.mind.merkle import deserialize_patch
from hive.mind.mesh import MeshRouter
from hive.mind.occupancy import OccupancyGrid
from hive.mind.potential import potential_accel
from hive.mind.slam import LandmarkCatalog
from hive.mind.vision import blocks_path, camera_sweep, look_yaw
from hive.sim.crazyflie import Crazyflie21
from hive.sim.pad import BERTH_SLOP_M
from hive.sim.radio import RadioChannel, keep_range_m, largest_group
from hive.sim.world import World
from hive.types import Claim, DroneState, Intent, RadioMsg, VoxelState


class HiveDrone:
    def __init__(self, cfg: Config, body: Crazyflie21, world: World, rng: np.random.Generator) -> None:
        self.cfg = cfg
        self.body = body
        self.world = world
        self.rng = rng
        # Where it was parked at spawn is the spot it comes home to.
        self.pad_slot = body.position.copy()
        self.grid = OccupancyGrid(
            float(cfg.get("occupancy.resolution_m")),
            float(cfg.get("occupancy.local_radius_m")),
        )
        self.intents = IntentBoard(
            float(cfg.get("intent.expire_s")),
            float(cfg.get("intent.yield_margin_m")),
        )
        self.auction = DistributedAuction(
            float(cfg.get("auction.w_distance")),
            float(cfg.get("auction.w_battery")),
            float(cfg.get("auction.w_payload")),
            float(cfg.get("auction.claim_hold_s")),
        )
        self.election = BullyElection(body.drone_id, float(cfg.get("election.timeout_s")))
        self.slam = LandmarkCatalog(float(cfg.get("slam.merge_gate_m")))
        self.mesh = MeshRouter(
            body.drone_id,
            float(cfg.get("mesh.relay_battery_min")),
            float(cfg.get("mesh.link_ttl_s", 2.0)),
        )
        self.lanes = LaneBoard(float(cfg.get("intent.expire_s", 3.0)) + 1.0)
        self.sync_radius = float(cfg.get("occupancy.sync_radius_m"))
        self.horizon = float(cfg.get("intent.horizon_s"))
        self.goal: np.ndarray | None = None
        self.claimed_target: int | None = None
        self.last_hello = -1.0
        self.ranger_hits: list[list[float]] = []
        self.vision_hits: list[list[float]] = []
        self._vision: tuple[float, np.ndarray, float] | None = None
        self._mower: LawnmowerSearch | None = None
        self._search_wp: np.ndarray | None = None
        self._hold: np.ndarray | None = None
        self._stuck_s = 0.0
        self._last_peer: np.ndarray | None = None
        self._escape: EscapeState | None = None
        self._trail: list[np.ndarray] = []
        self._rtb = False
        self._sorties = 0
        self._wall_hits: list[list[float]] = []
        self._wall_alert: WallAlert | None = None
        self._echoed: dict[tuple, float] = {}
        self.reset_search()

    @property
    def drone_id(self) -> int:
        return self.body.drone_id

    def sense(self, now: float) -> None:
        if not self.body.alive:
            return
        pos = self.body.position
        yaw = self.body.yaw
        rng_m = float(self.cfg.get("sensing.ranger_range_m"))
        dirs = [
            (math.cos(yaw), math.sin(yaw), 0.0),
            (-math.cos(yaw), -math.sin(yaw), 0.0),
            (-math.sin(yaw), math.cos(yaw), 0.0),
            (math.sin(yaw), -math.cos(yaw), 0.0),
            (0.0, 0.0, 1.0),
        ]
        res = self.grid.resolution
        self.ranger_hits = []
        self._wall_hits = []
        for d in dirs:
            hit = self.world.raycast(pos, np.array(d), rng_m)
            travel = hit if hit is not None else rng_m
            self.ranger_hits.append([float(d[0]), float(d[1]), float(d[2]), float(travel)])
            steps = max(1, int(travel / res))
            for i in range(1, steps + 1):
                t = i * res
                if t >= travel:
                    break
                p = pos + np.array(d) * t
                self.grid.mark(float(p[0]), float(p[1]), float(p[2]), VoxelState.EMPTY, now)
            if hit is not None:
                p = pos + np.array(d) * hit
                if self.world.obstacle_hit(p) is None:
                    continue
                self.grid.mark(float(p[0]), float(p[1]), float(p[2]), VoxelState.OBSTACLE, now)
                self._wall_hits.append([float(p[0]), float(p[1]), float(p[2])])
        self.grid.mark(float(pos[0]), float(pos[1]), float(pos[2]), VoxelState.DRONE, now, self.drone_id)
        cam_r = float(self.cfg.get("sensing.camera_range_m", 4.0))
        look = look_yaw(yaw, pos, self.goal)
        self._vision, self.vision_hits = camera_sweep(
            self.world.raycast,
            pos,
            look,
            cam_r,
            float(self.cfg.get("sensing.camera_fov_deg", 80.0)),
            int(self.cfg.get("sensing.camera_beams", 7)),
        )
        if self._vision is not None:
            hit = self._vision[1]
            if self.world.obstacle_hit(hit) is not None:
                self.grid.mark(float(hit[0]), float(hit[1]), float(hit[2]), VoxelState.OBSTACLE, now)
                self._wall_hits.append([float(hit[0]), float(hit[1]), float(hit[2])])
        self.world.discover_nearby(pos)
        noise = float(self.cfg.get("slam.noise_std_m"))
        for lm_id, noisy in self.world.visible_landmarks(pos, self.rng, noise):
            self.slam.observe(lm_id, tuple(float(x) for x in noisy), noise**2, self.drone_id, now)

    def gossip_out(self, radio: RadioChannel, positions: dict[int, np.ndarray], now: float) -> None:
        if not self.body.alive:
            return
        pos = tuple(float(x) for x in self.body.position)
        if self._wall_hits:
            gs = self.world.ground_station
            if self.world.mission.kind in ("seek", "patrol"):
                toward = trail_toward(self.body.position, self.goal, gs)
            else:
                toward = toward_xy(self.body.position, self.goal)
                if toward is None:
                    toward = trail_toward(self.body.position, self.goal, gs)
            payload: dict = {
                "hits": self._wall_hits,
                "ts": now,
                "from": [float(x) for x in self.body.position],
            }
            if toward is not None:
                payload["toward"] = [float(toward[0]), float(toward[1])]
            radio.broadcast(
                self.drone_id,
                positions,
                RadioMsg(
                    "wall",
                    self.drone_id,
                    payload,
                    ttl=4,
                ),
            )
            self._wall_hits = []
        dirty = self.grid.take_dirty(pos, self.sync_radius)
        if dirty:
            radio.broadcast(
                self.drone_id,
                positions,
                RadioMsg("map_delta", self.drone_id, {"cells": dirty}),
            )
        self.lanes.expire(now)
        for lane in self.lanes.payloads(now):
            radio.broadcast(
                self.drone_id,
                positions,
                RadioMsg("lane", self.drone_id, lane, ttl=4),
            )
        if self.goal is not None:
            wp = tuple(float(x) for x in self.goal)
            radio.broadcast(
                self.drone_id,
                positions,
                RadioMsg(
                    "intent",
                    self.drone_id,
                    {
                        "wp": wp,
                        "sector": sector_name(wp),
                        "eta": self.horizon,
                        "ts": now,
                    },
                ),
            )
        for target in self.world.targets:
            if target.discovered:
                radio.broadcast(
                    self.drone_id,
                    positions,
                    RadioMsg(
                        "target_spotted",
                        self.drone_id,
                        {"tid": target.target_id, "pos": target.position.tolist(), "ts": now},
                    ),
                )
            if target.discovered and target.completed:
                radio.broadcast(
                    self.drone_id,
                    positions,
                    RadioMsg("target_done", self.drone_id, {"tid": target.target_id, "ts": now}),
                )
            elif target.discovered and not target.completed:
                dist = float(np.linalg.norm(self.body.position - target.position))
                value = self.auction.score(dist, self.body.battery, self.body.payload_frac)
                self.auction.publish_score(self.drone_id, target.target_id, value, now)
                radio.broadcast(
                    self.drone_id,
                    positions,
                    RadioMsg("score", self.drone_id, {"tid": target.target_id, "score": value, "ts": now}),
                )
        if self.claimed_target is not None:
            radio.broadcast(
                self.drone_id,
                positions,
                RadioMsg(
                    "claim",
                    self.drone_id,
                    {
                        "tid": self.claimed_target,
                        "score": self.auction.scores.get((self.drone_id, self.claimed_target), (99.0, now))[0],
                        "ts": now,
                    },
                ),
            )
        hears_gs = radio.in_range(self.body.position, self.world.ground_station)
        if hears_gs:
            self.mesh.hears_base(now)
        if now - self.last_hello >= float(self.cfg.get("mesh.hello_period_s")):
            hello = self.mesh.hello(radio.neighbors(positions, self.drone_id), self.body.battery, now)
            hello["hears_gs"] = hears_gs
            radio.broadcast(self.drone_id, positions, RadioMsg("hello", self.drone_id, hello))
            radio.broadcast(
                self.drone_id,
                positions,
                RadioMsg("slam", self.drone_id, {"catalog": self.slam.export(), "ts": now}),
            )
            self.last_hello = now
            self.mesh._route()

    def ingest(
        self,
        msgs: list[RadioMsg],
        now: float,
        radio: RadioChannel | None = None,
        positions: dict[int, np.ndarray] | None = None,
    ) -> None:
        if not self.body.alive:
            return
        self._forget_echoes(now)
        for msg in msgs:
            self.election.note_alive(msg.src, now)
            kind = msg.kind
            p = msg.payload
            if kind == "map_delta":
                self.grid.merge_patch(p.get("cells", {}))
            elif kind == "wall":
                toward_raw = p.get("toward")
                from_raw = p.get("from")
                ts = float(p.get("ts", now))
                pos = self.body.position
                best_hit: tuple[float, float, float] | None = None
                best_d = 1.0e9
                for hit in p.get("hits", []):
                    if len(hit) < 2:
                        continue
                    z = float(hit[2]) if len(hit) > 2 else float(pos[2])
                    self.grid.mark(float(hit[0]), float(hit[1]), z, VoxelState.OBSTACLE, ts)
                    d = float(np.linalg.norm(np.array([float(hit[0]), float(hit[1])]) - pos[:2]))
                    if d < best_d:
                        best_d = d
                        best_hit = (float(hit[0]), float(hit[1]), z)
                if (
                    from_raw
                    and len(from_raw) >= 2
                    and best_hit is not None
                ):
                    from_pos = (
                        float(from_raw[0]),
                        float(from_raw[1]),
                        float(from_raw[2]) if len(from_raw) > 2 else float(pos[2]),
                    )
                    if toward_raw and len(toward_raw) >= 2:
                        toward = np.asarray(toward_raw, dtype=float)[:2]
                    else:
                        trail = trail_toward(from_pos, self.goal, self.world.ground_station)
                        if trail is None:
                            self._relay(msg, now, radio, positions)
                            continue
                        toward = trail
                    if behind(pos, from_pos, toward):
                        prev = self._wall_alert
                        if prev is None or ts >= prev.at_s:
                            self._wall_alert = WallAlert(
                                src=msg.src,
                                from_pos=from_pos,
                                toward=(float(toward[0]), float(toward[1])),
                                wall=best_hit,
                                at_s=ts,
                            )
                    self._relay_back(msg, now, radio, positions, toward)
                else:
                    self._relay(msg, now, radio, positions)
            elif kind == "lane":
                lane = Lane.from_payload(p)
                if lane is not None:
                    self.lanes.note(lane)
                    toward = np.array(lane.dest[:2], dtype=float) - np.array(lane.wall[:2], dtype=float)
                    self._relay_back(msg, now, radio, positions, toward)
            elif kind == "map_digests":
                incoming = {}
                for raw in p.get("patches", {}).values():
                    incoming.update(deserialize_patch(raw))
                self.grid.merge_patch(incoming)
            elif kind == "intent":
                self.intents.publish(
                    Intent(msg.src, tuple(p["wp"]), p["sector"], p["eta"], p["ts"], self.intents.expire_s)
                )
            elif kind == "score":
                self.auction.publish_score(msg.src, int(p["tid"]), float(p["score"]), float(p["ts"]))
            elif kind == "claim":
                self.auction.publish_claim(Claim(int(p["tid"]), msg.src, float(p["score"]), float(p["ts"])))
                if self.claimed_target == int(p["tid"]) and msg.src != self.drone_id:
                    if float(p["score"]) < self.auction.scores.get((self.drone_id, self.claimed_target), (99, 0))[0]:
                        self.claimed_target = None
            elif kind == "target_spotted":
                tgt = next((t for t in self.world.targets if t.target_id == int(p["tid"])), None)
                if tgt is not None:
                    tgt.discovered = True
            elif kind == "target_done":
                tgt = next((t for t in self.world.targets if t.target_id == int(p["tid"])), None)
                if tgt is not None:
                    tgt.completed = True
                    tgt.discovered = True
                    tgt.coverage_frac = 1.0
                    self.world.begin_border_search(tgt)
                    if self.world.mission.kind != "seek":
                        self.reset_search()
            elif kind == "slam":
                catalog = self.slam.load(p.get("catalog", {}))
                self.slam.merge_from(catalog, self.drone_id, msg.src)
            elif kind == "hello":
                self.mesh.on_hello(p, bool(p.get("hears_gs")), now)
            elif kind == "election":
                self.election.on_election(msg.src, now)
            elif kind == "ok":
                self.election.on_ok(msg.src, now)
            elif kind in ("coordinator", "heartbeat"):
                self.election.on_coordinator(msg.src, now)

    def _forget_echoes(self, now: float) -> None:
        if len(self._echoed) < 80:
            return
        self._echoed = {k: ts for k, ts in self._echoed.items() if now - ts < 2.0}

    def _relay_back(
        self,
        msg: RadioMsg,
        now: float,
        radio: RadioChannel | None,
        positions: dict[int, np.ndarray] | None,
        toward: np.ndarray,
    ) -> None:
        """Carry wall and lane shouts down-trail so the rear hears them first."""
        if radio is None or positions is None:
            return
        if msg.src == self.drone_id or msg.hops + 1 >= msg.ttl:
            return
        token = (msg.kind, msg.src, round(float(msg.payload.get("ts", now)), 2), "back")
        if token in self._echoed:
            return
        self._echoed[token] = now
        unit = np.asarray(toward, dtype=float)[:2]
        span = float(np.linalg.norm(unit))
        if span < 1e-6:
            self._relay(msg, now, radio, positions)
            return
        unit = unit / span
        relay = RadioMsg(msg.kind, msg.src, msg.payload, ttl=msg.ttl, hops=msg.hops + 1)
        sent = False
        for nid in radio.neighbors(positions, self.drone_id):
            if nid == msg.src:
                continue
            npos = positions.get(nid)
            if npos is None:
                continue
            if behind(npos, self.body.position, unit):
                radio.unicast(nid, relay)
                sent = True
        if not sent:
            self._relay(msg, now, radio, positions)

    def _relay(
        self,
        msg: RadioMsg,
        now: float,
        radio: RadioChannel | None,
        positions: dict[int, np.ndarray] | None,
    ) -> None:
        """One more hop, same tick, so a wall at the front of the pack is heard at the back."""
        if radio is None or positions is None:
            return
        if msg.src == self.drone_id or msg.hops + 1 >= msg.ttl:
            return
        token = (msg.kind, msg.src, round(float(msg.payload.get("ts", now)), 2))
        if token in self._echoed:
            return
        self._echoed[token] = now
        radio.broadcast(
            self.drone_id,
            positions,
            RadioMsg(msg.kind, msg.src, msg.payload, ttl=msg.ttl, hops=msg.hops + 1),
        )

    def _taking_watch(self) -> bool:
        """Break off on this sortie's rotation slot so the floor never empties.

        Each airframe takes a turn coming in early while it still has pack to
        reach the pad, charge, and relaunch — spread across sorties so the same
        drone is not always the one holding the sky.
        """
        threshold = self.world.pad.rotation_battery(self.drone_id, self._sorties)
        if threshold <= 0.0:
            return False
        return self.body.battery <= threshold

    def decide(self, now: float, neighbor_pos: list[np.ndarray]) -> np.ndarray:
        if not self.body.alive:
            return np.zeros(3)
        self.intents.expire(now)
        self.auction.expire(now)
        land = float(self.cfg.get("mesh.land_battery"))
        was_rtb = self._rtb
        self._rtb = (
            self.body.battery <= land
            or rtb_needed(
                self.body.battery,
                self.body.position,
                self.world.ground_station,
                self.body.max_speed,
                self.body.flight_time,
                land,
            )
            or self._taking_watch()
        )
        if self._rtb:
            if not was_rtb and self.world.mission.kind == "patrol":
                self._book_meet(now)
            self.claimed_target = None
            berth = float(np.linalg.norm((self.body.position - self.pad_slot)[:2]))
            reach = self.body.battery * self.body.flight_time * made_good_mps(self.body.max_speed)
            if (berth < BERTH_SLOP_M and self.world.pad.holds(self.body.position)) or (
                self.body.battery <= land and berth > reach
            ):
                # Over its own berth, or too far gone to reach it: set down. On
                # the reserve within sight of the apron it presses on, since
                # sitting down short of the deck is a flat pack either way.
                self.goal = None
                self._sorties += 1
                self._trail = []
                self.body.land()
                return np.zeros(3)
            self.goal = self.pad_slot.copy()
            self.goal[2] = float(self.cfg.get("crazyflie.hover_z_m", 0.8))
            self._take_detour(now, neighbor_pos, use_lanes=True)
            return self._field(neighbor_pos)

        if self._wall_alert is not None and not self._wall_alert.alive(now):
            self._wall_alert = None
        self._note_trail()
        self._pick_goal(now)
        kind = self.world.mission.kind
        if neighbor_pos:
            nearest = min(
                neighbor_pos,
                key=lambda q: float(np.linalg.norm((q - self.body.position)[:2])),
            )
            self._last_peer = nearest.copy()
        wanted = None if self.goal is None else self.goal.copy()
        home = (
            wanted.copy()
            if wanted is not None
            else flock_home(
                self.body.position,
                neighbor_pos,
                self._last_peer,
                float(self.cfg.get("crazyflie.hover_z_m", 0.8)),
            )
        )
        trail_help = (
            self._wall_alert is not None
            and self._wall_alert.alive(now)
            and behind(self.body.position, self._wall_alert.from_pos, self._wall_alert.toward)
        )
        self._scout_for_others(now, wanted)
        self._take_detour(now, neighbor_pos, home, use_lanes=kind not in ("seek", "recon") or trail_help)
        seen = 1.0e9 if self._vision is None else self._vision[0]
        near_wall = self._obstacle_dist() < 1.3 or seen < 1.6
        cruise = (
            self.world.mission.kind in ("seek", "patrol")
            and self._escape is None
            and not near_wall
        )
        if self.goal is not None:
            intent = Intent(
                self.drone_id,
                tuple(float(x) for x in self.goal),
                sector_name(tuple(float(x) for x in self.goal)),
                self.horizon,
                now,
                self.intents.expire_s,
            )
            self.intents.publish(intent)
        return self._field(
            neighbor_pos,
            cruise_hard=cruise,
            seek=kind in ("seek", "patrol"),
        )

    def _note_trail(self) -> None:
        """Breadcrumb path for backing out when stuck — not a link to base."""
        if not self.body.alive or not self.body.airborne:
            return
        pos = self.body.position.copy()
        if self._trail and float(np.linalg.norm((pos - self._trail[-1])[:2])) < 0.75:
            return
        self._trail.append(pos)
        if len(self._trail) > 48:
            self._trail.pop(0)

    def _flock_target(self, neighbor_pos: list[np.ndarray]) -> np.ndarray | None:
        hover = float(self.cfg.get("crazyflie.hover_z_m", 0.8))
        return flock_home(self.body.position, neighbor_pos, self._last_peer, hover)

    def _path_to_others(self, neighbor_pos: list[np.ndarray], now: float) -> bool:
        """A clear line to the pack, or a peer/lane path someone else published."""
        flock = self._flock_target(neighbor_pos)
        pos = self.body.position
        if flock is not None and not self._path_blocked(pos, flock, 10.0):
            return True
        wanted = self.goal
        if wanted is None:
            return False
        hop = float(self.cfg.get("radio.range_m", 8.0)) * 0.9
        if self.lanes.around(pos, wanted, self._path_blocked, now, max_hop=hop) is not None:
            return True
        return peer_detour(pos, wanted, neighbor_pos, self._path_blocked, max_hop=hop * 0.85) is not None

    def _radio_keep_m(self) -> float:
        return keep_range_m(
            float(self.cfg.get("radio.range_m", 8.0)),
            float(self.cfg.get("radio.keep_frac", 0.55)),
        )

    def _obstacle_dist(self) -> float:
        _box, dist, _hit = closest_obstacle(self.world.obstacles, self.body.position)
        return dist

    def _wall_point(self) -> np.ndarray | None:
        _dist, hit = self._known_wall()
        return hit

    def _known_wall(self) -> tuple[float, np.ndarray | None]:
        """Nearest wall this drone has sensed or been told about — not the whole floor."""
        pos = self.body.position
        best = 1.0e9
        hit: np.ndarray | None = None
        mapped, at = self.grid.nearest_obstacle(tuple(float(x) for x in pos), 6.0)
        if at is not None and mapped < best:
            best = mapped
            hit = np.array(at, dtype=float)
        if self._vision is not None and self._vision[0] < best:
            best = self._vision[0]
            hit = self._vision[1]
        for d in self.ranger_hits:
            travel = float(d[3])
            if travel >= best:
                continue
            p = pos + np.array([d[0], d[1], d[2]], dtype=float) * travel
            if self.world.obstacle_hit(p) is None:
                continue
            best = travel
            hit = p
        sense = float(self.cfg.get("sensing.ranger_range_m", 4.0))
        _box, dist, closest = closest_obstacle(self.world.obstacles, pos)
        if closest is not None and dist < sense and dist < best:
            best = dist
            hit = closest
        return best, hit

    def _ray_clear(self, pos: np.ndarray, direction: np.ndarray) -> float:
        hit = self.world.raycast(pos, direction, 2.6)
        return 2.6 if hit is None else float(hit)

    def _path_blocked(self, a: np.ndarray, b: np.ndarray, horizon: float = 12.0) -> bool:
        """Something solid stands in the first stretch of the straight line a→b."""
        delta = np.asarray(b, dtype=float) - np.asarray(a, dtype=float)
        dist = float(np.linalg.norm(delta[:2]))
        if dist < 0.4:
            return False
        look = min(dist, float(horizon))
        mapped = self.grid.hit_along(a, b, look)
        if mapped is not None and mapped < look - 0.3:
            return True
        hit = self.world.raycast(a, delta, look)
        return hit is not None and hit < look - 0.3

    def _scout_for_others(self, now: float, wanted: np.ndarray | None) -> None:
        """Drones behind the one that saw the wall probe flanks and publish a gate."""
        alert = self._wall_alert
        if alert is None or not alert.alive(now) or wanted is None:
            return
        if not behind(self.body.position, alert.from_pos, alert.toward):
            return
        hover = float(self.cfg.get("crazyflie.hover_z_m", 0.8))
        wall = np.array(alert.wall, dtype=float)
        gate = scout_gate(self.body.position, wanted, wall, self._path_blocked, hover)
        if gate is not None:
            self.lanes.offer(self.drone_id, self.body.position, gate, wanted, wall, now)

    def _take_detour(
        self,
        now: float,
        neighbor_pos: list[np.ndarray],
        home: np.ndarray | None = None,
        use_lanes: bool = True,
    ) -> None:
        wanted = None if self.goal is None else self.goal.copy()
        if home is None:
            home = wanted
        if self._escape is not None:
            detour = self._tick_escape(now, neighbor_pos)
        else:
            detour = None
        if detour is None:
            if use_lanes:
                detour = self.lanes.around(
                    self.body.position,
                    wanted,
                    self._path_blocked,
                    now,
                    max_hop=float(self.cfg.get("radio.range_m", 8.0)) * 0.9,
                )
            if detour is None:
                detour = self._around_wall(neighbor_pos)
            if detour is None:
                detour = self._tick_escape(now, neighbor_pos)
        if detour is None:
            return
        wall = self._wall_point()
        if wanted is not None and wall is not None:
            self.lanes.offer(self.drone_id, self.body.position, detour, wanted, wall, now)
        self.goal = detour

    def _tick_escape(self, now: float, neighbor_pos: list[np.ndarray]) -> np.ndarray | None:
        pos = self.body.position
        flock = self._flock_target(neighbor_pos)
        _box, dist, closest = closest_obstacle(self.world.obstacles, pos)
        speed = float(np.linalg.norm(self.body.velocity[:2]))
        target = self.goal
        jammed = (
            closest is not None
            and dist < 1.15
            and speed < 0.55
            and blocked_toward(pos, target, closest, dist)
        )
        if jammed:
            self._stuck_s += 0.05
        else:
            self._stuck_s = max(0.0, self._stuck_s - 0.08)
        if self._escape is not None and self._path_to_others(neighbor_pos, now):
            self._escape = None
            return None
        if (
            self._escape is not None
            and self._escape.phase not in ("back", "retreat")
            and flock is not None
            and self._stuck_s <= 0.0
            and dist > 1.3
            and not self._path_blocked(pos, flock, 6.0)
        ):
            self._escape = None
        if self._escape is None and self._vision is not None:
            vdist, vhit, _ang = self._vision
            real_hit = self.world.obstacle_hit(vhit) is not None
            close = self.world.mission.kind != "seek" or vdist < 1.4
            if real_hit and close and blocks_path(pos, target if target is not None else flock, vhit, vdist):
                self._escape = start_escape(
                    pos, vhit, now, flock, self._ray_clear, vdist, trail_len=len(self._trail)
                )
                self._stuck_s = 0.0
        if self._escape is None and self._stuck_s >= 0.35 and closest is not None:
            self._escape = start_escape(
                pos, closest, now, flock, self._ray_clear, dist, trail_len=len(self._trail)
            )
        if self._escape is None:
            return None
        nxt, wp = step_escape(
            self._escape,
            pos,
            now,
            flock,
            dist,
            self.world.clamp,
            trail=self._trail,
        )
        self._escape = nxt
        return wp

    def _around_wall(self, neighbor_pos: list[np.ndarray]) -> np.ndarray | None:
        return peer_detour(
            self.body.position,
            self.goal,
            neighbor_pos,
            self._path_blocked,
            max_hop=float(self.cfg.get("radio.range_m", 8.0)) * 0.8,
        )

    def _search_lane(self) -> float:
        side = min(float(self.world.size[0]), float(self.world.size[1]))
        radio = float(self.cfg.get("radio.range_m", 8.0))
        cap = min(float(self.cfg.get("mission.search_lane_m", 8.0)), radio * 0.65)
        return fit_search_lane(side, max(self.cfg.n, 1), cap)

    def retune_swarm_size(self, n: int) -> None:
        if self._mower is not None:
            self._mower.retune(
                n,
                (float(self.world.size[0]), float(self.world.size[1])),
                self._search_lane(),
                self.drone_id,
            )

    def retune_world_size(self, scale: float) -> None:
        if self._mower is not None:
            self._mower.x *= scale
            self._mower.retune(
                max(self.cfg.n, 1),
                (float(self.world.size[0]), float(self.world.size[1])),
                self._search_lane(),
                self.drone_id,
            )
        if self._search_wp is not None:
            self._search_wp[0] *= scale
            self._search_wp[1] *= scale
        if self.goal is not None:
            self.goal[0] *= scale
            self.goal[1] *= scale
        if self._hold is not None:
            self._hold[0] *= scale
            self._hold[1] *= scale
        self.pad_slot[0] *= scale
        self.pad_slot[1] *= scale
        self.grid.scale_xy(scale)

    def reset_search(self) -> None:
        hover = float(self.cfg.get("crazyflie.hover_z_m", 0.8))
        lane = self._search_lane()
        self._mower = LawnmowerSearch(
            self.drone_id,
            max(self.cfg.n, 1),
            (float(self.world.size[0]), float(self.world.size[1])),
            lane,
            hover,
            min(float(self.cfg.get("mission.search_step_m", 6.0)), max(1.5, lane)),
        )
        disks = [] if self.world.mission.kind == "seek" else self.world.cleared_disks
        if disks:
            cx, cy, radius = disks[-1]
            self._mower.start_on_border(cx, cy, radius)
        self._search_wp = np.array(self._mower.waypoint(disks), dtype=float)

    def _clear_station(self, slot: np.ndarray) -> np.ndarray:
        """A station inside a crate slides along its trail, not into the wall."""
        if self.world.obstacle_hit(slot) is None:
            return slot
        home = self.world.clamp(self.world.ground_station.copy())
        pivot = np.array([home[0], home[1], float(slot[2])], dtype=float)
        radial = slot - pivot
        span = float(np.linalg.norm(radial[:2]))
        if span < 1e-6:
            return slot
        along = radial / span
        for k in range(1, 6):
            for sign in (1.0, -1.0):
                reach = span + sign * k * 0.8
                if reach < 0.8:
                    continue
                trial = self.world.clamp(pivot + along * reach)
                trial[2] = float(slot[2])
                if self.world.obstacle_hit(trial) is None:
                    return trial
        return slot

    def _search_disks(self) -> list[tuple[float, float, float]]:
        return [] if self.world.mission.kind == "seek" else self.world.cleared_disks

    def _search_waypoint(self) -> np.ndarray:
        if self.world.mission.kind == "seek":
            return self._clear_station(
                np.array(self.world.sweep.waypoint(self.drone_id), dtype=float)
            )
        if self._mower is None:
            self.reset_search()
        assert self._mower is not None
        disks = self._search_disks()
        if self._search_wp is None:
            self._search_wp = np.array(self._mower.waypoint(disks), dtype=float)
        arrive = max(1.8, min(2.8, self._mower.lane))
        slot = self.body.position[:2] - self._search_wp[:2]
        if float(np.dot(slot, slot)) < arrive * arrive and self._escape is None:
            self._mower.advance()
            self._search_wp = np.array(self._mower.waypoint(disks), dtype=float)
        return self._search_wp

    def _pick_goal(self, now: float) -> None:
        kind = self.world.mission.kind
        if kind == "idle":
            self.claimed_target = None
            hover = float(self.cfg.get("crazyflie.hover_z_m", 0.8))
            if self._hold is None:
                self._hold = self.body.position.copy()
                self._hold[2] = hover
            self.goal = self._hold.copy()
            return
        self._hold = None
        if kind == "seek":
            self.claimed_target = None
            if self.world.targets and all(t.discovered for t in self.world.targets):
                self.goal = None
                return
            self.goal = self._search_waypoint()
            return
        if kind == "recon":
            self._recon_goal(now)
            return
        if kind == "patrol":
            self._escape = None
            self._patrol_goal(now)
            return
        self.goal = None

    def _recon_goal(self, now: float) -> None:
        seat = self.world.recon.seat_of(self.drone_id)
        if seat is None:
            self.goal = None
            self.claimed_target = None
            return
        squad, role, slot = seat
        tgt = next((t for t in self.world.targets if t.target_id == squad.target_id), None)
        if tgt is None or tgt.completed:
            self.goal = None
            self.claimed_target = None
            return
        self.claimed_target = tgt.target_id
        hover = float(self.cfg.get("crazyflie.hover_z_m", 0.8))
        if role == "relay":
            station = trail_station(
                self.world.ground_station,
                tgt.position,
                self.world.recon.hop,
                slot,
                hover,
            )
            self.goal = self._clear_station(np.array(station, dtype=float))
            return
        self.goal = self._crew_cell(tgt, slot, len(squad.crew), hover, now)

    def _crew_cell(self, tgt, slot: int, crew: int, hover: float, now: float) -> np.ndarray:
        """The next unmapped cell of a disk that no crewmate has already called."""
        wp = tgt.position.copy()
        for bump in range(max(crew, 1)):
            cell = frontier_waypoint(
                self.grid,
                tgt.coverage_keys,
                self.world.coverage_res,
                tuple(float(x) for x in self.body.position),
                slot + bump,
                crew,
            )
            if cell is None:
                return tgt.position.copy()
            wp = np.array([cell[0], cell[1], hover], dtype=float)
            bid = Intent(
                self.drone_id,
                (float(wp[0]), float(wp[1]), float(wp[2])),
                sector_name((float(wp[0]), float(wp[1]), float(wp[2]))),
                self.horizon,
                now,
                self.intents.expire_s,
            )
            if not self.intents.should_yield(bid):
                return wp
        return wp

    def _book_meet(self, now: float) -> None:
        """Agree on a place to rejoin the watch before dropping off the mesh.

        A charge is spent deaf, so where to come back to has to be settled while
        the swarm can still hear it: the ring it was walking, and the bearing
        that ring should have turned to by the time it is back on station. The
        estimate prices the trip home, the charge that trip leaves it needing,
        and the flight back out, then reads the ring forward by that long.
        """
        known = [t for t in self.world.targets if t.discovered]
        plan = self.world.patrol
        tgt = assigned_target(self.drone_id, known, plan.assignments)
        if tgt is None:
            return
        radius = float(self.cfg.get("mission.complete_radius_m", 50.0))
        hover = float(self.cfg.get("crazyflie.hover_z_m", 0.8))
        launch = float(self.cfg.get("mesh.launch_battery", 0.9))
        gs = self.world.ground_station
        home_m = float(np.linalg.norm((self.body.position - gs)[:2]))
        heading = plan.heading.get(tgt.target_id, 0.0)
        omega = ring_omega(radius)
        # The flight back out depends on where the ring will have turned to,
        # which depends on how long the whole trip takes: price it against the
        # ring centre first, then against the spot that comes out of it.
        out_m = float(np.linalg.norm((tgt.position - gs)[:2]))
        angle = heading
        point = ring_point(tgt.position, angle, radius, hover)
        away = 0.0
        for _ in range(2):
            away = turnaround_s(
                self.body.battery,
                home_m,
                out_m,
                self.body.max_speed,
                self.body.flight_time,
                self.body.charge_time,
                launch,
            )
            angle = heading + omega * away
            point = ring_point(tgt.position, angle, radius, hover)
            out_m = float(np.linalg.norm(np.asarray(point[:2]) - gs[:2]))
        plan.book(Meet(self.drone_id, tgt.target_id, angle, now + away, point))

    def _patrol_goal(self, _now: float) -> None:
        known = [t for t in self.world.targets if t.discovered]
        hover = float(self.cfg.get("crazyflie.hover_z_m", 0.8))
        radius = float(self.cfg.get("mission.complete_radius_m", 50.0))
        plan = self.world.patrol
        post = plan.post_of(self.drone_id)
        if post is not None:
            # Either the spot promised before this drone went for a charge, or a
            # link in the line the watch is stringing out to collect somebody.
            self.claimed_target = None
            self.goal = np.array(post, dtype=float)
            return
        tgt = assigned_target(self.drone_id, known, plan.assignments)
        if tgt is None:
            self.goal = None
            self.claimed_target = None
            return
        self.claimed_target = tgt.target_id
        dest = tgt.position
        if plan.migrating_to is not None:
            moving = next((t for t in known if t.target_id == plan.migrating_to), tgt)
            dest = moving.position
            self.claimed_target = moving.target_id
        self.goal = np.array(
            plan.waypoint(self.drone_id, dest, radius, hover, self._radio_keep_m()),
            dtype=float,
        )

    def _field(self, neighbor_pos: list[np.ndarray], cruise_hard: bool = False, seek: bool = False) -> np.ndarray:
        pot = self.cfg.raw["potential"]
        obs_pts: list[np.ndarray] = []
        for box in self.world.obstacles:
            if box.distance(self.body.position) < float(pot["obstacle_d0_m"]) + 0.5:
                obs_pts.append(box.closest_point(self.body.position))
        avoid = potential_accel(
            self.body.position,
            None,
            neighbor_pos,
            obs_pts,
            ka=float(pot["ka"]),
            kr=float(pot["kr"]),
            ks=float(pot["ks"]),
            kc=0.0 if seek else float(pot["kc"]),
            obstacle_d0=float(pot["obstacle_d0_m"]),
            separate_d0=float(pot["separate_d0_m"]),
            cohesion_radius=min(
                float(pot["cohesion_radius_m"]),
                float(self.cfg.get("radio.range_m", 8.0)) * 0.85,
            ),
            goal_saturate=float(pot["goal_saturate_m"]),
            mass=self.body.mass,
        )
        if self.goal is None:
            return avoid
        delta = self.goal - self.body.position
        dist = float(np.linalg.norm(delta))
        if dist < 0.25:
            return avoid
        if cruise_hard and dist > 1e-6:
            along = delta / dist
            oppose = float(np.dot(avoid, -along))
            if oppose > 0.0:
                avoid = avoid + oppose * along
        cruise = float(self.body.max_speed)
        slow = 2.0 if cruise_hard else 5.0
        if dist < slow:
            cruise = max(0.8 if cruise_hard else 0.6, cruise * dist / slow)
        v_des = delta * (cruise / dist)
        seek = (v_des - self.body.velocity) / max(self.body.tau, 0.08)
        return avoid + seek

    def election_tick(self, now: float, radio: RadioChannel, positions: dict[int, np.ndarray]) -> None:
        # Leader is emergency scaffolding when the swarm splits — not for GS reach.
        alive = {k: v for k, v in positions.items() if k >= 0}
        if len(alive) <= 1:
            return
        radio_m = float(self.cfg.get("radio.range_m", 8.0))
        fragmented = largest_group(alive, radio_m) < len(alive)
        if not fragmented:
            self.election.role = Role.FOLLOWER
            self.election.leader_id = None
            return
        msg = self.election.tick(now, need_leader=True)
        if msg:
            radio.broadcast(self.drone_id, positions, RadioMsg(msg["kind"], self.drone_id, msg))

    def snapshot(self, hears_gs: bool = False) -> DroneState:
        if not self.body.alive:
            role = "dead"
        elif self.election.leader_id == self.drone_id:
            role = "leader"
        elif self.mesh.i_am_relay:
            role = "relay"
        else:
            role = "drone"
        return DroneState(
            drone_id=self.drone_id,
            position=tuple(float(x) for x in self.body.position),
            velocity=tuple(float(x) for x in self.body.velocity),
            yaw=self.body.yaw,
            battery=self.body.battery,
            payload_frac=self.body.payload_frac,
            alive=self.body.alive,
            airborne=self.body.airborne,
            goal=tuple(float(x) for x in self.goal) if self.goal is not None else None,
            claimed_target=self.claimed_target,
            is_leader=self.election.leader_id == self.drone_id,
            is_relay=self.mesh.i_am_relay,
            hops_to_gs=self.mesh.hops_to_gs,
            next_hop=self.mesh.next_hop,
            intent_sector=sector_name(tuple(float(x) for x in self.goal)) if self.goal is not None else "",
            neighbors=list(self.mesh.neighbors),
            hears_gs=hears_gs,
            slam_count=len(self.slam.landmarks),
            voxels_known=self.grid.known_count(),
            role=role,
        )
