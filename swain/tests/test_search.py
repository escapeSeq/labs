import math

from hive.mind.search import ChainSweep, LawnmowerSearch, fit_search_lane, rect_ray_m


def test_drones_own_different_lanes():
    a = LawnmowerSearch(0, 4, (160.0, 160.0), 8.0, 0.8, 6.0)
    b = LawnmowerSearch(1, 4, (160.0, 160.0), 8.0, 0.8, 6.0)
    pa = a.waypoint([])
    pb = b.waypoint([])
    assert abs(pa[1] - pb[1]) == 8.0
    assert pa[0] > 100.0


def test_skips_cleared_disk():
    mower = LawnmowerSearch(0, 1, (160.0, 160.0), 8.0, 0.8, 6.0)
    mower.x = 40.0
    mower.row = 5
    y = mower._y()
    wp = mower.waypoint([(mower.x, y, 20.0)])
    assert (wp[0] - 40.0) ** 2 + (wp[1] - y) ** 2 > 20.0**2


def test_small_floor_gives_each_drone_a_lane():
    n = 8
    side = 20.0
    lane = fit_search_lane(side, n, 8.0)
    ys = [LawnmowerSearch(i, n, (side, side), lane, 0.8, 6.0).waypoint([])[1] for i in range(n)]
    assert len({round(y, 3) for y in ys}) == n


def test_empty_pass_reverses_and_keeps_a_far_goal():
    mower = LawnmowerSearch(0, 1, (20.0, 20.0), 4.0, 0.8, 3.0)
    start = mower.waypoint([])
    mower.advance()
    nxt = mower.waypoint([])
    assert (nxt[0] - start[0]) ** 2 + (nxt[1] - start[1]) ** 2 > 36.0


def _chain(n=8, side=50.0, radio=8.0):
    return ChainSweep(n, (side, side), (0.0, 0.0), 0.8, radio, 4.0)


def test_ray_stops_at_the_wall():
    assert rect_ray_m(0.0, 0.0, 20.0, 20.0, 0.0) == 20.0
    assert rect_ray_m(10.0, 10.0, 20.0, 20.0, math.pi) == 10.0
    assert rect_ray_m(0.0, 0.0, 20.0, 20.0, math.pi) == 0.0


def test_chain_slots_hold_a_link_back_to_base():
    radio = 8.0
    chain = _chain(radio=radio)
    slots = [chain.waypoint(i) for i in range(8)]
    hops = [math.hypot(slots[0][0], slots[0][1])]
    for a, b in zip(slots, slots[1:]):
        hops.append(math.hypot(b[0] - a[0], b[1] - a[1]))
    assert max(hops) < radio
    assert math.hypot(slots[-1][0], slots[-1][1]) > 20.0


def test_chain_slots_leave_no_sensor_gap():
    chain = _chain()
    assert chain.spacing <= 4.0 * 1.8 + 1e-6


def test_chain_sweeps_a_wedge_over_the_floor():
    chain = _chain(side=20.0)
    assert chain.span > math.pi / 4.0
    assert chain.span < math.pi + 1e-6


def test_chain_holds_still_until_the_spoke_is_formed():
    chain = _chain(n=4, side=20.0)
    adrift = [(i, [1.0, 1.0, 0.8]) for i in range(4)]
    for _ in range(20):
        chain.tick(adrift, 0.05)
    assert chain.u == 0.0
    on_slot = [(i, list(chain.waypoint(i))) for i in range(4)]
    for _ in range(20):
        chain.tick(on_slot, 0.05)
    assert chain.u > 0.0


def test_chain_reaches_further_after_an_empty_sweep():
    chain = _chain(n=4, side=30.0)
    tight = chain.spacing
    reach = chain.tip_m()
    for _ in range(2000):
        chain.tick([(i, list(chain.waypoint(i))) for i in range(4)], 0.05)
    assert chain.passes >= 1
    assert chain.spacing > tight
    assert chain.tip_m() > reach
    assert chain.spacing <= 8.0 * 0.85 + 1e-6


def test_spare_drones_open_more_spokes_instead_of_one_long_line():
    lean = _chain(n=4, side=20.0)
    crowd = _chain(n=12, side=20.0)
    assert lean.spokes == 1
    assert crowd.spokes > lean.spokes
    assert crowd.per >= math.ceil(crowd.mid_ray / crowd.spacing)
    assert crowd.sector < lean.sector
    seats = {crowd.seat(i)[0] for i in range(12)}
    assert len(seats) == crowd.spokes
    assert crowd.bearing(1) - crowd.bearing(0) == crowd.sector


def test_chain_turns_one_way_then_reverses_at_the_edge():
    chain = _chain(n=4, side=20.0)
    seen = []
    for _ in range(520):
        chain.tick([(i, list(chain.waypoint(i))) for i in range(4)], 0.05)
        seen.append(chain.u)
    assert max(seen) >= chain.sector - 1e-6
    assert seen[-1] < max(seen)
    steps = [b - a for a, b in zip(seen, seen[1:]) if abs(b - a) > 1e-9]
    flips = sum(1 for a, b in zip(steps, steps[1:]) if (a > 0) != (b > 0))
    assert flips == 1
