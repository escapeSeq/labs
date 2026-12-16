from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def _unit(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    if n < 1e-9:
        return np.zeros_like(v)
    return v / n


def _xy(v: np.ndarray) -> np.ndarray:
    out = np.asarray(v, dtype=float).copy()
    if out.shape[0] > 2:
        out[2] = 0.0
    return out


@dataclass
class EscapeState:
    phase: str
    until: float
    away: np.ndarray
    along: np.ndarray


def closest_obstacle(obstacles, pos: np.ndarray):
    best = None
    best_d = 1.0e9
    hit = None
    for box in obstacles:
        dist = float(box.distance(pos))
        if dist < best_d:
            best = box
            best_d = dist
            hit = box.closest_point(pos)
    if best is None:
        return None, 1.0e9, None
    return best, best_d, hit


def flock_home(
    pos: np.ndarray,
    neighbors: list[np.ndarray],
    last_peer: np.ndarray | None,
    hover: float,
    tight_m: float = 2.6,
) -> np.ndarray | None:
    if neighbors:
        close = [q for q in neighbors if float(np.linalg.norm((q - pos)[:2])) <= tight_m]
        use = close if close else neighbors
        home = sum(use) / len(use)
    elif last_peer is not None:
        home = last_peer.copy()
    else:
        return None
    home = np.asarray(home, dtype=float).copy()
    home[2] = hover
    return home


def blocked_toward(pos: np.ndarray, target: np.ndarray | None, closest: np.ndarray | None, dist: float, reach: float = 1.15) -> bool:
    if target is None or closest is None or dist > reach:
        return False
    to_t = _xy(target - pos)
    away = _xy(pos - closest)
    if float(np.linalg.norm(to_t)) < 1e-6:
        return False
    return float(np.dot(_unit(to_t), -_unit(away))) > 0.2


def peer_detour(
    pos: np.ndarray,
    goal: np.ndarray | None,
    peers: list[np.ndarray],
    blocked,
    min_gain: float = 0.8,
    max_hop: float = 6.4,
) -> np.ndarray | None:
    """Reroute through a peer: floor another drone is flying is known clear.

    Picks the cheapest peer within one hop that is reachable in a straight
    line and stands closer to the goal, so a wall gets walked around
    instead of into. Capping the hop keeps it a stepping stone rather than
    a stampede toward whoever is furthest ahead.
    """
    if goal is None or not peers or not blocked(pos, goal):
        return None
    here = _xy(pos)
    tgt = _xy(goal)
    span = float(np.linalg.norm(tgt - here))
    if span < 1e-6:
        return None
    best: tuple[float, np.ndarray] | None = None
    for peer in peers:
        at = _xy(peer)
        left = float(np.linalg.norm(tgt - at))
        if span - left < min_gain:
            continue
        step = float(np.linalg.norm(at - here))
        if step > max_hop:
            continue
        if blocked(pos, peer):
            continue
        cost = step + left
        if best is None or cost < best[0]:
            best = (cost, peer)
    if best is None:
        return None
    out = np.asarray(best[1], dtype=float).copy()
    if out.shape[0] > 2:
        out[2] = float(pos[2]) if pos.shape[0] > 2 else out[2]
    return out


def pick_along(pos: np.ndarray, away: np.ndarray, flock: np.ndarray | None, raycast) -> np.ndarray:
    tangent = np.array([-away[1], away[0], 0.0], dtype=float)
    tangent = _unit(tangent)
    side = 1.0
    if flock is not None:
        to_flock = _xy(flock - pos)
        if float(np.dot(tangent, to_flock)) < 0.0:
            side = -1.0
    left = raycast(pos, tangent)
    right = raycast(pos, -tangent)
    if min(left, right) < 1.3:
        side = 1.0 if left >= right else -1.0
    return tangent * side


def retreat_waypoint(trail: list, pos: np.ndarray, hover: float) -> np.ndarray | None:
    """One step back along the path this drone already flew."""
    if len(trail) < 2:
        return None
    here = _xy(pos)
    idx = len(trail) - 2
    while idx >= 0 and float(np.linalg.norm(_xy(trail[idx]) - here)) < 0.45:
        idx -= 1
    if idx < 0:
        return None
    wp = np.asarray(trail[idx], dtype=float).copy()
    wp[2] = hover
    return wp


def start_escape(
    pos: np.ndarray,
    closest: np.ndarray,
    now: float,
    flock: np.ndarray | None,
    raycast,
    gap: float = 0.0,
    trail_len: int = 0,
) -> EscapeState:
    away = _unit(_xy(pos - closest))
    if float(np.linalg.norm(away)) < 1e-6:
        away = np.array([1.0, 0.0, 0.0])
    along = pick_along(pos, away, flock, raycast)
    if trail_len >= 2:
        return EscapeState(phase="retreat", until=now + 14.0, away=away, along=along)
    if gap > 0.8:
        return EscapeState(phase="slide", until=now + 2.2, away=away, along=along)
    return EscapeState(phase="back", until=now + 0.75, away=away, along=along)


def step_escape(
    state: EscapeState,
    pos: np.ndarray,
    now: float,
    flock: np.ndarray | None,
    obstacle_dist: float,
    clamp,
    trail: list | None = None,
) -> tuple[EscapeState | None, np.ndarray]:
    hover = float(pos[2]) if pos.shape[0] > 2 else 0.8
    crumbs = trail if trail is not None else []
    if state.phase == "retreat":
        wp = retreat_waypoint(crumbs, pos, hover)
        if wp is None:
            state.phase = "back"
            state.until = now + 0.75
            wp = clamp(pos + state.away * 1.8)
            wp[2] = hover
            return state, wp
        if float(np.linalg.norm(_xy(wp - pos))) < 0.55 and len(crumbs) > 1:
            crumbs.pop()
        return state, clamp(wp)
    if state.phase == "back" and (now >= state.until or obstacle_dist > 1.05):
        state.phase = "slide"
        state.until = now + 2.2
    if state.phase == "back":
        wp = clamp(pos + state.away * 1.8)
        wp[2] = hover
        return state, wp
    if state.phase == "slide" and now >= state.until:
        state.phase = "rejoin"
        state.until = now + 3.0
    if state.phase == "slide":
        wp = clamp(pos + state.along * 2.4 + state.away * 0.5)
        wp[2] = hover
        return state, wp
    home = flock if flock is not None else pos
    wp = np.asarray(home, dtype=float).copy()
    wp[2] = hover
    near = float(np.linalg.norm(_xy(wp - pos))) < 1.5
    if near:
        return None, wp
    if now >= state.until:
        state.phase = "slide"
        state.until = now + 2.2
        slide = clamp(pos + state.along * 2.4 + state.away * 0.5)
        slide[2] = hover
        return state, slide
    return state, wp


