from hamir_ai.strategy import SignalCandidate
from hamir_ai.telegram_bot import _rebase_candidate_to_orderbook


def candidate():
    return SignalCandidate(
        side="LONG",
        score=90,
        entry_reference=100.0,
        stop=99.0,
        targets=(101.9, 102.5, 103.5),
        setup_type="TEST",
        reasons=("test",),
    )


def test_net_reward_risk_includes_round_trip_spread():
    tight = _rebase_candidate_to_orderbook(candidate(), 99.99, 100.01)
    wide = _rebase_candidate_to_orderbook(candidate(), 99.925, 100.075)

    assert tight is not None
    assert wide is None
