import numpy as np

from hive.sim.radio import keep_range_m, swarm_connected


def test_keep_range_is_inside_radio():
    assert keep_range_m(8.0, 0.55) == 4.4
    assert keep_range_m(8.0, 0.55) < 8.0


def test_swarm_connected_is_a_hop_graph():
    a = np.array([0.0, 0.0, 0.8])
    b = np.array([4.0, 0.0, 0.8])
    c = np.array([8.0, 0.0, 0.8])
    far = np.array([20.0, 0.0, 0.8])
    assert swarm_connected({0: a, 1: b, 2: c}, 8.0)
    assert not swarm_connected({0: a, 1: b, 2: far}, 8.0)
