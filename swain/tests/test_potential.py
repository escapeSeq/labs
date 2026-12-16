import numpy as np

from hive.mind.potential import potential_accel


def test_attraction_points_toward_goal():
    a = potential_accel(
        np.array([0.0, 0.0, 1.0]),
        np.array([3.0, 0.0, 1.0]),
        [],
        [],
        ka=1.6,
        kr=2.8,
        ks=1.4,
        kc=0.55,
        obstacle_d0=1.6,
        separate_d0=1.1,
        cohesion_radius=3.0,
        goal_saturate=3.0,
        mass=0.029,
    )
    assert a[0] > 0


def test_separation_pushes_apart():
    a = potential_accel(
        np.array([0.0, 0.0, 1.0]),
        None,
        [np.array([0.3, 0.0, 1.0])],
        [],
        ka=1.6,
        kr=2.8,
        ks=1.4,
        kc=0.0,
        obstacle_d0=1.6,
        separate_d0=1.1,
        cohesion_radius=3.0,
        goal_saturate=3.0,
        mass=0.029,
    )
    assert a[0] < 0
