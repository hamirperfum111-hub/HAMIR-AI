from types import SimpleNamespace

import pytest

from hamir_ai.backtest import _chronological_segments


def make_trade(timestamp, outcome="TP", net_return=0.25, symbol="BTCUSDT"):
    return SimpleNamespace(
        signal_time=timestamp,
        symbol=symbol,
        tp1_outcome=outcome,
        tp1_net_return_pct=net_return,
        tp2_outcome=outcome,
        tp2_net_return_pct=net_return,
        tp3_outcome=outcome,
        tp3_net_return_pct=net_return,
    )


def test_chronological_segments_preserve_order_and_report_each_calendar_slice():
    trades = [
        make_trade(timestamp, net_return=(0.5 if timestamp % 2 == 0 else -0.25))
        for timestamp in range(9)
    ]

    report = _chronological_segments(trades, folds=3)

    assert report["trade_count"] == 9
    assert report["method"] == "equal_duration_calendar_slices_frozen_parameters"
    assert [segment["signals"] for segment in report["segments"]] == [3, 3, 3]
    assert [segment["start_signal_time"] for segment in report["segments"]] == [0, 3, 6]
    assert [segment["end_signal_time"] for segment in report["segments"]] == [2, 5, 8]


def test_chronological_segments_keep_censored_count_visible():
    report = _chronological_segments([
        make_trade(1, outcome="CENSORED", net_return=0.0),
        make_trade(2, outcome="SL", net_return=-0.8),
    ], folds=2)

    assert sum(segment["censored_tp1"] for segment in report["segments"]) == 1
    assert sum(segment["signals"] for segment in report["segments"]) == 2


def test_chronological_segments_report_empty_folds_instead_of_dropping_them():
    report = _chronological_segments([], folds=3)

    assert report["trade_count"] == 0
    assert [segment["signals"] for segment in report["segments"]] == [0, 0, 0]


def test_chronological_segments_require_multiple_folds():
    with pytest.raises(ValueError):
        _chronological_segments([], folds=1)
