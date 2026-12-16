from hive.mind.mesh import MeshRouter


def test_route_to_ground_station():
    r = MeshRouter(0, 0.4)
    r.on_hello(
        {"from": 1, "neighbors": [0], "battery": 0.8, "relay": True},
        hears_gs=True,
        now=1.0,
    )
    assert r.hops_to_gs is not None
    assert r.next_hop is not None


def test_reroute_when_relay_fails():
    r = MeshRouter(0, 0.4)
    r.on_hello({"from": 1, "neighbors": [0, -1], "battery": 0.9, "relay": True}, True, 1.0)
    r.on_hello({"from": 2, "neighbors": [0, -1], "battery": 0.7, "relay": True}, True, 1.0)
    r.fail_node(1)
    assert 1 not in r.neighbors
    assert r.hops_to_gs is not None or r.next_hop != 1
