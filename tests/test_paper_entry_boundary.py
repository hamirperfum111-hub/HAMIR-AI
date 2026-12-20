from types import SimpleNamespace

from hamir_ai.telegram_bot import _paper_entry_boundary


def test_30m_setup_paper_entry_uses_actual_latest_15m_decision_boundary():
    # The 30m setup closed at 1800, but the live scan was evaluated after
    # the 15m candle opened at 1800 had also closed at 2700.
    candles_15m = [SimpleNamespace(timestamp=1800)]
    assert _paper_entry_boundary(candles_15m) == 2700
