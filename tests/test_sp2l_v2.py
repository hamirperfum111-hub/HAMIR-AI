from hamir_ai.exchange.models import Candle


def _bars(rows, step=900):
    return [Candle(timestamp=1_700_000_000 + i * step, open=o, high=h, low=l, close=c, volume=100)
            for i, (o, h, l, c) in enumerate(rows)]


def test_sp2l_v2_requires_pressure_gap_and_second_leg():
    from hamir_ai.sp2l_v2 import evaluate_sp2l_v2_research

    rows = [(100, 100.02, 99.98, 100)] * 55
    rows += [
        (100.00, 100.02, 99.98, 100.00),  # pre-spike
        (100.02, 100.18, 100.02, 100.17),  # directional spike
        (100.19, 100.22, 100.18, 100.21),  # gap completion
        (100.20, 100.21, 100.12, 100.14),  # first pullback
        (100.15, 100.25, 100.14, 100.22),  # second-leg break
    ]
    candidate = evaluate_sp2l_v2_research(_bars(rows))
    assert candidate is not None
    assert candidate.side == "LONG"
    assert candidate.setup_type.startswith("SP2L_V2_GAP_SECOND_LEG")
    assert candidate.stop < candidate.entry_reference < candidate.targets[0]


def test_sp2l_v2_rejects_missing_gap():
    from hamir_ai.sp2l_v2 import evaluate_sp2l_v2_research

    rows = [(100, 100.02, 99.98, 100)] * 55
    rows += [
        (100.00, 100.02, 99.98, 100.00),
        (100.02, 100.18, 100.00, 100.17),
        (100.15, 100.22, 100.10, 100.21),  # overlaps pre-spike: no gap
        (100.20, 100.21, 100.12, 100.14),
        (100.15, 100.25, 100.14, 100.24),
    ]
    assert evaluate_sp2l_v2_research(_bars(rows)) is None
