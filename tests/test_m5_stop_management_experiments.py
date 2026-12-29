from types import SimpleNamespace

from hamir_ai.paper_ledger import PaperLedger


def candle(ts, o, h, l, c):
    return SimpleNamespace(timestamp=ts, open=o, high=h, low=l, close=c)


def test_m5_no_follow_through_policy_exits_weak_trade_early(tmp_path):
    db = PaperLedger(tmp_path / "paper.sqlite3")
    db.record_signal(
        symbol="BTCUSDT", side="LONG", setup_type="M5_EMA200_SWEEP_RECLAIM",
        signal_time=900, entry=100, stop=98, targets=(105, 106, 107), timeframe="5m",
    )
    changed = db.process_candles(
        "BTCUSDT",
        [
            candle(1200, 100, 100.2, 99.8, 100.05),
            candle(1500, 100.05, 100.15, 99.85, 100.02),
            candle(1800, 100.02, 100.1, 99.9, 99.98),
        ],
        timeframe="5m",
        no_follow_through_bars=3,
        no_follow_through_mfe_r=0.25,
    )
    record = db.export_records()[0]
    assert changed == 1
    assert record["status"] == "EXIT"
    assert record["stop_reason"] == "NO_FOLLOW_THROUGH_EARLY_EXIT"
    assert record["bars_held"] == 3


def test_m5_profit_protection_moves_stop_only_after_confirmed_close(tmp_path):
    db = PaperLedger(tmp_path / "paper.sqlite3")
    db.record_signal(
        symbol="ETHUSDT", side="LONG", setup_type="M5_EMA200_SWEEP_RECLAIM",
        signal_time=900, entry=100, stop=98, targets=(110, 112, 115), timeframe="5m",
    )
    db.process_candles(
        "ETHUSDT", [candle(1200, 100, 101.9, 100.3, 101.7)],
        timeframe="5m", protect_profit_after_r=0.75,
    )
    record = db.export_records()[0]
    assert record["status"] == "OPEN"
    assert record["stop"] > 100
    assert record["stop"] < 101.7


def test_m5_protected_stop_exits_reversal_with_positive_net_return(tmp_path):
    db = PaperLedger(tmp_path / "paper.sqlite3")
    db.record_signal(
        symbol="SOLUSDT", side="LONG", setup_type="M5_EMA200_SWEEP_RECLAIM",
        signal_time=900, entry=100, stop=98, targets=(110, 112, 115), timeframe="5m",
    )
    db.process_candles(
        "SOLUSDT", [candle(1200, 100, 101.9, 100.3, 101.7)],
        timeframe="5m", protect_profit_after_r=0.75,
    )
    db.process_candles(
        "SOLUSDT", [candle(1500, 101.7, 101.8, 100.0, 100.2)],
        timeframe="5m", protect_profit_after_r=0.75,
    )
    record = db.export_records()[0]
    assert record["status"] == "SL"
    assert record["stop_reason"] == "FAVORABLE_THEN_REVERSAL"
    assert record["net_return_pct"] > 0
