from hive.mind.slam import LandmarkCatalog
from hive.types import Landmark


def test_inverse_variance_merge():
    cat = LandmarkCatalog(0.9)
    cat.observe(1, (0.0, 0.0, 1.0), 1.0, 0, 1.0)
    cat.observe(1, (2.0, 0.0, 1.0), 1.0, 1, 2.0)
    assert abs(cat.landmarks[1].position[0] - 1.0) < 1e-6
    assert 0 in cat.landmarks[1].observers and 1 in cat.landmarks[1].observers


def test_loop_closure_on_shared_landmark():
    a = LandmarkCatalog(0.9)
    a.observe(3, (1.0, 2.0, 1.0), 0.1, 0, 1.0)
    other = {3: Landmark(3, (1.1, 2.0, 1.0), 0.2, {5}, 1.5)}
    a.merge_from(other, 0, 5)
    assert a.loop_closures
    assert a.loop_closures[0][:2] == (0, 5)
