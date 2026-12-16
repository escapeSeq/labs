from hive.mind.election import BullyElection, Role


def test_highest_id_becomes_leader():
    now = 10.0
    low = BullyElection(1, 0.5)
    high = BullyElection(9, 0.5)
    low.note_alive(9, now)
    high.note_alive(1, now)
    msg = high.tick(now, True)
    assert msg["kind"] == "election"
    high.tick(now + 0.6, True)
    assert high.role == Role.LEADER
    assert high.leader_id == 9
    low.on_coordinator(9, now + 0.6)
    assert low.leader_id == 9
    assert low.role == Role.FOLLOWER


def test_reelects_after_leader_silence():
    node = BullyElection(4, 0.4)
    node.on_coordinator(7, 1.0)
    node.alive_ids.discard(7)
    msg = node.tick(2.0, True)
    assert msg["kind"] == "election"
