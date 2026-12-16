from hive.mind.auction import DistributedAuction
from hive.types import Claim


def test_lowest_score_claims():
    auc = DistributedAuction(1.0, 2.5, 0.4, 8.0)
    auc.publish_score(1, 0, 4.0, 1.0)
    auc.publish_score(2, 0, 2.0, 1.0)
    auc.publish_score(3, 0, 3.0, 1.0)
    assert auc.i_should_claim(2, 0)
    assert not auc.i_should_claim(1, 0)


def test_worse_claim_does_not_overwrite():
    auc = DistributedAuction(1.0, 2.5, 0.4, 8.0)
    auc.publish_claim(Claim(0, 2, 1.5, 1.0))
    auc.publish_claim(Claim(0, 4, 9.0, 2.0))
    assert auc.claims[0].drone_id == 2


def test_observers_withdraw_when_other_claims():
    auc = DistributedAuction(1.0, 2.5, 0.4, 8.0)
    auc.publish_claim(Claim(1, 8, 1.0, 1.0))
    assert auc.claimed_by_other(3, 1)
    assert not auc.claimed_by_other(8, 1)
