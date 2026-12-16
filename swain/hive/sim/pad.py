from __future__ import annotations

import numpy as np

# How far off its berth a drone is allowed to set down. The deck is sized to
# cover the berths plus this, so anything that lands where it is allowed to land
# is on charge — a drone parked just off the deck would sit there and flatten.
BERTH_SLOP_M = 0.6


class LaunchPad:
    """The apron at the ground station: it charges what lands and launches what is ready.

    Everything with a full pack goes out together, so a mission always starts at
    full strength. Keeping somebody up once it is flying is the rotation's job
    instead. Each airframe holds a slot in the turn order, and the higher the
    slot the sooner it breaks off its first sortie; a short sortie needs a short
    charge, so that drone is back up while the others are still out. Spreading
    those head starts around the cycle leaves the swarm evenly out of step, with
    part of it in the air whenever the rest is plugged in.
    """

    def __init__(
        self,
        center,
        radius_m: float,
        floor_battery: float = 0.15,
        launch_battery: float = 0.9,
    ) -> None:
        self.center = np.asarray(center, dtype=float)[:2].copy()
        self.radius_m = max(float(radius_m), 1.0)
        self.floor_battery = float(floor_battery)
        self.launch_battery = float(launch_battery)
        self.slots = 1
        self.aloft = 0

    def retune(self, center, radius_m: float, slots: int) -> None:
        self.center = np.asarray(center, dtype=float)[:2].copy()
        self.radius_m = max(float(radius_m), 1.0)
        self.slots = max(int(slots), 1)

    def holds(self, pos) -> bool:
        """Is this spot on the apron, near enough the deck to be charging."""
        here = np.asarray(pos, dtype=float)[:2]
        return float(np.linalg.norm(here - self.center)) <= self.radius_m

    def ready(self, body) -> bool:
        return (
            body.alive
            and not body.airborne
            and body.battery >= self.launch_battery
            and self.holds(body.position)
        )

    def rotation_battery(self, drone_id: int, sortie: int = 0) -> float:
        """Pack level at which this drone hands in for its turn in the charge cycle.

        Slot zero on this sortie flies its pack out; everyone else breaks off
        progressively earlier so returns stay spread across the cycle. The slot
        rotates each sortie so the same drone is not always last home.
        """
        slots = max(self.slots, 1)
        slot = (int(drone_id) + int(sortie)) % slots
        if slot == 0 or self.aloft <= 1:
            return 0.0
        return self.floor_battery + (slot / slots) * (1.0 - self.floor_battery)

    def shift_battery(self, drone_id: int) -> float:
        """First-sortie threshold — kept for tests that pin slot zero."""
        return self.rotation_battery(drone_id, 0)

    def tick(self, bodies: list, dt: float, hover: float, launching: bool) -> list[int]:
        """Charge whatever is parked, then send up everything holding a full pack."""
        self.aloft = sum(1 for b in bodies if b.alive and b.airborne)
        for body in bodies:
            if body.alive and not body.airborne:
                body.rest(dt, self.holds(body.position))
        if not launching:
            return []
        sent = []
        for body in bodies:
            if self.ready(body):
                body.takeoff(float(hover))
                sent.append(body.drone_id)
        self.aloft += len(sent)
        return sent
