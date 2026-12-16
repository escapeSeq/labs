from __future__ import annotations

import math
from typing import TYPE_CHECKING

import numpy as np

from hive.mind.rendezvous import Meet, made_good_mps, ring_point

if TYPE_CHECKING:
    from hive.sim.world import Target

RING_BINS = 16

# Close enough to a promised spot to count as standing on it and waiting.
ON_SPOT_M = 1.0


def hop_m(radio_m: float) -> float:
    return max(2.0, float(radio_m) * 0.7)


def ring_omega(radius: float) -> float:
    """How fast a ring turns — wide perimeters crawl so watchers keep up."""
    return min(0.9, 2.2 / max(float(radius), 1.0))


def rtb_needed(
    battery: float,
    pos: np.ndarray,
    gs: np.ndarray,
    max_speed: float,
    flight_time_s: float,
    land_frac: float,
    margin: float = 0.06,
) -> bool:
    """Turn for home when remaining pack cannot cover the flight back."""
    dist = float(np.linalg.norm(np.asarray(pos[:2], dtype=float) - np.asarray(gs[:2], dtype=float)))
    time_home = dist / made_good_mps(max_speed)
    need = time_home / max(float(flight_time_s), 1.0) + float(land_frac) + float(margin)
    return float(battery) <= max(need, float(land_frac) + 0.02)


def _xy(target: Target) -> np.ndarray:
    return np.asarray(target.position[:2], dtype=float)


def ring_gap(a: Target, b: Target, radius: float) -> float:
    """Floor between two perimeters, which is what the watchers have to shout across."""
    return float(np.linalg.norm(_xy(a) - _xy(b))) - 2.0 * float(radius)


def rings_link(tgt: Target, others: list[Target], hop: float, radius: float) -> bool:
    return any(ring_gap(tgt, other, radius) <= hop for other in others)


def cover_ids(
    known: list[Target],
    n: int,
    hop: float,
    radius: float,
    anchor_id: int | None,
    exclude: set[int] | None = None,
) -> list[int]:
    """Rings the swarm can hold at once, each in earshot of one beside it.

    Nobody is parked between perimeters to carry a signal and nobody is held
    back to reach the ground station: a ring only joins the watch when its own
    watchers can hear the ring next door, so every airframe out there is walking
    a perimeter.
    """
    skip = exclude or set()
    pool = [t for t in known if t.target_id not in skip]
    if not pool or n < 1:
        return []
    by_id = {t.target_id: t for t in pool}
    if anchor_id is None or anchor_id not in by_id:
        anchor_id = min(pool, key=lambda t: t.target_id).target_id
    covered = [anchor_id]
    while len(covered) < n:
        best_id = None
        best_dist = 1.0e9
        for tgt in pool:
            if tgt.target_id in covered:
                continue
            dmin = min(ring_gap(tgt, by_id[cid], radius) for cid in covered)
            if dmin <= hop and dmin < best_dist:
                best_id = tgt.target_id
                best_dist = dmin
        if best_id is None:
            break
        covered.append(best_id)
    return covered


def nearest_uncovered(known: list[Target], covered: list[int], origin: np.ndarray) -> Target | None:
    rest = [t for t in known if t.target_id not in covered]
    if not rest:
        return None
    o = np.asarray(origin[:2], dtype=float)
    return min(rest, key=lambda t: float(np.linalg.norm(_xy(t) - o)))


def assign_watchers(drone_ids: list[int], covered: list[int]) -> dict[int, int]:
    if not covered or not drone_ids:
        return {}
    out: dict[int, int] = {}
    for i, did in enumerate(sorted(drone_ids)):
        out[did] = covered[i % len(covered)]
    return out


def arc_waypoint(
    center: np.ndarray,
    heading: float,
    slot: int,
    n_here: int,
    radius: float,
    hover: float,
    keep_m: float,
) -> tuple[float, float, float]:
    """A radio-safe slot on the ring at a shared heading — never the center."""
    n_here = max(int(n_here), 1)
    spacing = min(2.0 * math.pi / n_here, float(keep_m) / max(radius, 0.5))
    ang = float(heading) + (int(slot) - (n_here - 1) / 2.0) * spacing
    return ring_point(center, ang, radius, hover)


def angle_bin(pos: np.ndarray, center: np.ndarray) -> int:
    delta = np.asarray(pos[:2], dtype=float) - np.asarray(center[:2], dtype=float)
    ang = math.atan2(float(delta[1]), float(delta[0]))
    return int((ang + math.pi) / (2.0 * math.pi) * RING_BINS) % RING_BINS


class PatrolWatch:
    """Circulate each ring, then take the next reachable target and drop a finished one if needed.

    The watch works off its own radios and nothing else: no drone is parked to
    hold a line back to the ground station, and rings are only taken on when the
    watchers can hear each other across them. What it does keep is a book of
    promises to the drones it sends home to charge, since those spend their
    charge deaf and have to be met somewhere afterwards.
    """

    def __init__(self) -> None:
        self.anchor_id: int | None = None
        self.cover: list[int] = []
        self.migrating_to: int | None = None
        self.assignments: dict[int, int] = {}
        self.bins: dict[int, set[int]] = {}
        self.circled: set[int] = set()
        self.heading: dict[int, float] = {}
        self.travelled: dict[int, float] = {}
        self.meets: dict[int, Meet] = {}
        self.posts: dict[int, tuple[float, float, float]] = {}

    def reset(self) -> None:
        self.anchor_id = None
        self.cover = []
        self.migrating_to = None
        self.assignments = {}
        self.bins = {}
        self.circled = set()
        self.heading = {}
        self.travelled = {}
        self.meets = {}
        self.posts = {}

    def ring_done(self, target_id: int) -> bool:
        return target_id in self.circled

    def book(self, meet: Meet) -> None:
        """Write down where a drone heading off to charge will be picked up."""
        self.meets[meet.drone_id] = meet

    def meet_of(self, drone_id: int) -> Meet | None:
        return self.meets.get(int(drone_id))

    def post_of(self, drone_id: int) -> tuple[float, float, float] | None:
        """A spot to hold instead of a ring slot: a promised meeting or a link in a pickup line."""
        return self.posts.get(int(drone_id))

    def waypoint(
        self,
        drone_id: int,
        center: np.ndarray,
        radius: float,
        hover: float,
        keep_m: float,
    ) -> tuple[float, float, float]:
        tid = self.assignments.get(drone_id)
        same = [did for did, assigned in self.assignments.items() if assigned == tid]
        same.sort()
        slot = same.index(drone_id) if drone_id in same else 0
        heading = self.heading.get(tid, 0.0) if tid is not None else 0.0
        return arc_waypoint(center, heading, slot, max(len(same), 1), radius, hover, keep_m)

    def _seed_heading(self, tgt: Target, by_id: dict[int, Target], angs: list[float]) -> float:
        """Start a ring's arc on the side that faces the ring next door.

        Rings turn in step, so two of them keep whatever gap their packs start
        with. Pointing each pack at its neighbour from the outset is what keeps a
        two-ring watch one swarm that can hear itself instead of two that cannot.
        """
        near = [by_id[tid] for tid in self.cover if tid != tgt.target_id and tid in by_id]
        if near:
            other = min(near, key=lambda t: float(np.linalg.norm(_xy(t) - _xy(tgt))))
            delta = _xy(other) - _xy(tgt)
            return math.atan2(float(delta[1]), float(delta[0]))
        return float(np.median(angs)) if angs else 0.0

    def _advance_heading(
        self,
        known: list[Target],
        positions: dict[int, np.ndarray],
        radius: float,
        dt: float,
    ) -> None:
        by_id = {t.target_id: t for t in known}
        slop = max(1.0, 0.2 * radius)
        omega = ring_omega(radius)
        for tid in self.cover:
            tgt = by_id.get(tid)
            if tgt is None:
                continue
            watchers = [did for did, assigned in self.assignments.items() if assigned == tid]
            dists: list[float] = []
            angs: list[float] = []
            for did in watchers:
                if did not in positions:
                    continue
                delta = positions[did][:2] - _xy(tgt)
                dist = float(np.linalg.norm(delta))
                dists.append(dist)
                if dist > 0.35:
                    angs.append(math.atan2(float(delta[1]), float(delta[0])))
            if tid not in self.heading:
                self.heading[tid] = self._seed_heading(tgt, by_id, angs)
                self.travelled.setdefault(tid, 0.0)
            on = sum(1 for dist in dists if abs(dist - radius) <= slop)
            if on < max(1, (len(dists) + 1) // 2):
                continue
            step = omega * max(dt, 0.0)
            self.heading[tid] = self.heading.get(tid, 0.0) + step
            self.travelled[tid] = self.travelled.get(tid, 0.0) + step
            if self.travelled[tid] >= 2.0 * math.pi - 0.15:
                self.circled.add(tid)

    def _pickups(
        self,
        known: list[Target],
        live_ids: list[int],
        positions: dict[int, np.ndarray],
        now: float,
        hop: float,
        radius: float,
    ) -> list[int]:
        """Hold up the swarm's end of the promises it made to drones going home.

        A drone with a booking is off the ring either way — on its way to the
        deck or on its way back to the spot it was promised — so the rings share
        themselves out without it. The watch only owes it company from the hour
        it said it would be there: if the arc is still on that ring the pickup
        costs nothing, and if the watch has moved on the nearest few string
        themselves out at radio spacing until it has someone to talk to.
        """
        self.posts = {}
        flying = [int(did) for did in live_ids]
        booked = [self.meets[did] for did in sorted(self.meets) if did in set(flying)]
        if not booked:
            return list(live_ids)
        by_id = {t.target_id: t for t in known}
        body = [did for did in flying if did not in {m.drone_id for m in booked}]
        for meet in booked:
            self.posts[meet.drone_id] = meet.point
            here = positions.get(meet.drone_id)
            standing = (
                here is not None
                and float(np.linalg.norm(here[:2] - np.asarray(meet.point[:2]))) <= ON_SPOT_M
            )
            if now < meet.at_s and not standing:
                # Still on its way to the deck, or on charge: it is nobody's
                # business until it is standing on the spot or the hour comes.
                continue
            heard = [
                float(np.linalg.norm((positions[did] - here)[:2]))
                for did in flying
                if did != meet.drone_id and did in positions and here is not None
            ]
            if heard and min(heard) <= hop:
                # Back in earshot; the promise is settled and it rejoins the ring.
                self.meets.pop(meet.drone_id, None)
                self.posts.pop(meet.drone_id, None)
                continue
            party = self._bridge(meet, body, positions, hop, radius, by_id, len(flying))
            body = [did for did in body if did not in party]
        return [did for did in live_ids if did not in self.posts]

    def _bridge(
        self,
        meet: Meet,
        body: list[int],
        positions: dict[int, np.ndarray],
        hop: float,
        radius: float,
        by_id: dict[int, Target],
        crew: int,
    ) -> set[int]:
        """String watchers out from the nearest ring toward a waiting drone."""
        point = np.asarray(meet.point[:2], dtype=float)
        rings = [by_id[tid] for tid in self.cover if tid in by_id] or list(by_id.values())
        if not rings:
            return set()
        ring = min(rings, key=lambda t: float(np.linalg.norm(_xy(t) - point)))
        span = float(np.linalg.norm(_xy(ring) - point))
        gap = span - float(radius)
        needed = max(0, int(math.ceil(gap / max(hop, 0.5))) - 1)
        if needed <= 0 or span < 1e-6:
            # The ring itself is close enough; waiting for the arc is the pickup.
            return set()
        if needed > max(1, crew // 2):
            # Too far to reach by stringing out a few: the watch itself goes back.
            if meet.target_id in by_id:
                self.migrating_to = meet.target_id
            return set()
        along = (_xy(ring) - point) / span
        order = sorted(
            (did for did in body if did in positions),
            key=lambda did: float(np.linalg.norm((positions[did][:2] - point))),
        )
        party = order[:needed]
        for step, did in enumerate(party, start=1):
            spot = point + along * (hop * step)
            self.posts[did] = (float(spot[0]), float(spot[1]), float(meet.point[2]))
        return set(party)

    def _adopt_cover(self, covered: list[int]) -> None:
        fresh = set(covered) - set(self.cover)
        for tid in fresh:
            self.bins[tid] = set()
            self.circled.discard(tid)
            self.heading.pop(tid, None)
            self.travelled[tid] = 0.0
        self.cover = covered

    def tick(
        self,
        known: list[Target],
        live_ids: list[int],
        centroid: np.ndarray,
        now: float,
        radio_m: float,
        radius: float,
        dt: float,
        positions: dict[int, np.ndarray] | None = None,
    ) -> None:
        if not known or not live_ids:
            self.reset()
            return
        hop = hop_m(radio_m)
        known_ids = {t.target_id for t in known}
        self.circled &= known_ids
        self.bins = {k: v for k, v in self.bins.items() if k in known_ids}
        self.heading = {k: v for k, v in self.heading.items() if k in known_ids}
        self.travelled = {k: v for k, v in self.travelled.items() if k in known_ids}
        # Drones out collecting somebody are off the roster until they are done,
        # so the rings share themselves out among whoever is left.
        watchers = self._pickups(known, live_ids, positions or {}, now, hop, radius)
        n = len(watchers)
        if not watchers:
            self.assignments = {}
            return

        if self.anchor_id is None or self.anchor_id not in known_ids:
            nearest = min(known, key=lambda t: float(np.linalg.norm(_xy(t) - centroid[:2])))
            self.anchor_id = nearest.target_id
            self.migrating_to = None

        if self.migrating_to is not None:
            dest = next((t for t in known if t.target_id == self.migrating_to), None)
            if dest is None:
                self.migrating_to = None
            elif float(np.linalg.norm(centroid[:2] - _xy(dest))) < max(radius, 2.0) + 3.0:
                self.anchor_id = dest.target_id
                self.migrating_to = None
                self._adopt_cover([dest.target_id])
                self.assignments = assign_watchers(watchers, self.cover)
            else:
                self._adopt_cover([self.migrating_to])
                self.assignments = assign_watchers(watchers, self.cover)
        else:
            keep = cover_ids(known, n, hop, radius, self.anchor_id)
            nxt = nearest_uncovered(known, keep, centroid)
            if nxt is not None:
                unfinished = [tid for tid in keep if not self.ring_done(tid)]
                by_id = {t.target_id: t for t in known}
                held = [by_id[tid] for tid in unfinished if tid in by_id]
                if held and len(held) < n and rings_link(nxt, held, hop, radius):
                    self._adopt_cover(unfinished + [nxt.target_id])
                    self.assignments = assign_watchers(watchers, self.cover)
                elif not held:
                    self.migrating_to = nxt.target_id
                    self._adopt_cover([nxt.target_id])
                    self.assignments = assign_watchers(watchers, self.cover)
                else:
                    self._adopt_cover(keep)
                    self.assignments = assign_watchers(watchers, self.cover or [self.anchor_id])
            else:
                if known_ids <= self.circled:
                    self.circled.clear()
                    self.bins = {tid: set() for tid in keep}
                    for tid in keep:
                        self.travelled[tid] = 0.0
                self._adopt_cover(keep)
                self.assignments = assign_watchers(watchers, self.cover or [self.anchor_id])
        if positions:
            self._advance_heading(known, positions, radius, dt)
