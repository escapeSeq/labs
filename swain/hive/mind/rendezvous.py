from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Meet:
    """Where and when a drone leaving to charge expects to find the watch again.

    A charge is the one stretch a drone spends beyond anyone's radio: it drops
    off the mesh on the way home and cannot be told where the swarm has drifted
    to while it sits on the deck. So the arrangement is made while it can still
    be heard and left in shared memory — this ring, this bearing, about this
    time — and both sides hold to it afterwards without another word.
    """

    drone_id: int
    target_id: int
    angle: float
    at_s: float
    point: tuple[float, float, float]


def made_good_mps(max_speed: float) -> float:
    """The pace a drone really keeps: fields, spacing and detours all cost it.

    Anything that budgets a flight — turning for home, or promising to be
    somewhere — has to price it at this rather than at the top of the envelope,
    or it books a trip the drone cannot fly.
    """
    return max(float(max_speed) * 0.6, 0.4)


def turnaround_s(
    battery: float,
    home_m: float,
    out_m: float,
    max_speed: float,
    flight_s: float,
    charge_s: float,
    launch_battery: float,
) -> float:
    """How long a drone will be gone: the flight in, the charge, the flight out.

    The charge is the long pole and depends on how little is left when it lands,
    so the trip home is priced first and spends the pack that pays for it.
    """
    speed = made_good_mps(max_speed)
    home = max(float(home_m), 0.0) / speed
    out = max(float(out_m), 0.0) / speed
    left = max(float(battery) - home / max(float(flight_s), 1.0), 0.0)
    fill = max(float(launch_battery) - left, 0.0) * max(float(charge_s), 0.0)
    return home + fill + out


def ring_point(
    center,
    angle: float,
    radius: float,
    hover: float,
) -> tuple[float, float, float]:
    """The spot on a ring at a given bearing."""
    return (
        float(center[0]) + float(radius) * math.cos(float(angle)),
        float(center[1]) + float(radius) * math.sin(float(angle)),
        float(hover),
    )
