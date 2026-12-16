from hive.mind.intent import IntentBoard, sector_name
from hive.types import Intent


def test_lower_id_yields_on_same_waypoint():
    board = IntentBoard(expire_s=3.0, yield_margin_m=0.8)
    a = Intent(0, (5.0, 5.0, 1.0), "C2:0", 2.0, 1.0, 3.0)
    b = Intent(3, (5.1, 5.0, 1.0), "C2:0", 2.0, 1.1, 3.0)
    board.publish(a)
    board.publish(b)
    assert board.should_yield(a)
    assert not board.should_yield(b)


def test_intent_expires():
    board = IntentBoard(expire_s=3.0, yield_margin_m=0.8)
    board.publish(Intent(1, (1, 1, 1), "A0:0", 2.0, 1.0, 3.0))
    board.expire(5.0)
    assert board.intents == {}


def test_sector_name_is_stable():
    assert sector_name((4.0, 2.0, 0.0), 2.0) == sector_name((4.1, 2.2, 0.2), 2.0)
