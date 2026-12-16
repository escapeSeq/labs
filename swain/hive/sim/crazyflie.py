from __future__ import annotations

import math

import numpy as np

from hive.config import Config

# Avionics and radio keep drawing with the rotors stopped.
IDLE_DRAW = 0.15


class Crazyflie21:
    """Point-mass + first-order velocity tracker parameterized as Crazyflie 2.1.

    Matches the high-level commander interface used on firmware (set a velocity
    setpoint; the onboard PID cascade tracks it). Mass, endurance, and size come
    from the Bitcraze 2.1 datasheet.
    """

    def __init__(self, cfg: Config, drone_id: int, position: np.ndarray) -> None:
        cf = cfg.raw["crazyflie"]
        self.drone_id = drone_id
        self.mass = float(cf["mass_kg"])
        self.max_speed = float(cf["max_speed_mps"])
        self.max_accel = float(cf["max_accel_mps2"])
        self.tau = float(cf["vel_tau_s"])
        self.collision_r = float(cf["collision_radius_m"])
        self.flight_time = float(cf["flight_time_s"])
        self.charge_time = float(cf.get("charge_time_s", cf["flight_time_s"]))
        self.payload_frac = 0.35 + 0.05 * (drone_id % 5)
        self.position = np.asarray(position, dtype=float)
        self.velocity = np.zeros(3, dtype=float)
        self.yaw = 0.0
        self.battery = 1.0
        self.alive = True
        self.airborne = False
        self.crashed = False

    def apply_accel(self, accel: np.ndarray, dt: float, wind: np.ndarray) -> None:
        if not self.alive:
            return
        a = np.asarray(accel, dtype=float) + wind
        if not np.all(np.isfinite(a)):
            a = np.zeros(3)
        n = float(np.linalg.norm(a))
        if not math.isfinite(n):
            a = np.zeros(3)
            n = 0.0
        if n > self.max_accel:
            a = a * (self.max_accel / n)
            n = self.max_accel
        v_cmd = self.velocity + a * dt
        speed = float(np.linalg.norm(v_cmd))
        if speed > self.max_speed:
            v_cmd = v_cmd * (self.max_speed / speed)
        alpha = dt / max(self.tau, 1e-3)
        self.velocity = self.velocity + alpha * (v_cmd - self.velocity)
        self.position = self.position + self.velocity * dt
        if float(np.linalg.norm(self.velocity[:2])) > 0.05:
            self.yaw = math.atan2(self.velocity[1], self.velocity[0])
        # 250 mAh is ~7 min of hover. Induced power dominates; a clean
        # cruise costs about the same. Extra draw is leftover fight energy.
        hover = 1.0 if self.airborne else IDLE_DRAW
        effort = hover + 0.10 * (speed / max(self.max_speed, 1e-3)) ** 2 + 0.08 * (n / self.max_accel)
        self.battery = max(0.0, self.battery - effort * dt / self.flight_time)
        if self.battery <= 0.0:
            self.alive = False
            self.airborne = False
            self.velocity[:] = 0.0

    def rest(self, dt: float, charging: bool) -> None:
        """Sit still on the ground: filling the pack on a pad, draining off one."""
        if not self.alive:
            return
        self.velocity[:] = 0.0
        if charging:
            self.battery = min(1.0, self.battery + dt / max(self.charge_time, 1e-3))
            return
        self.battery = max(0.0, self.battery - IDLE_DRAW * dt / self.flight_time)
        if self.battery <= 0.0:
            self.alive = False

    def takeoff(self, z: float) -> None:
        if self.alive:
            self.airborne = True
            self.position[2] = max(self.position[2], z)

    def land(self) -> None:
        self.airborne = False
        self.velocity[:] = 0.0
        self.position[2] = 0.02

    def fail(self) -> None:
        self.alive = False
        self.airborne = False
        self.crashed = True
        self.velocity[:] = 0.0
