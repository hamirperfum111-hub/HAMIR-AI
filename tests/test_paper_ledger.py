from types import SimpleNamespace

import pytest

from hamir_ai.paper_ledger import PaperLedger


def candle(ts, o, h, l, c):
    return SimpleNamespace(timestamp=ts, open=o, high=h, low=l, close=c)


def ledger(tmp_path):
    return PaperLedger(tmp_path / "paper.sqlite3")


def test_signal_is_deduplicated_and_persisted(tmp_path):
    db = ledger(tmp_path)
    args = dict(symbol="BTCUSDT", side="LONG", setup_type="SWEEP_FVG",
                signal_time=900, entry=100, stop=99, targets=(101.5, 102.5, 103.5))
    assert db.record_signal(**args) is True
    assert db.record_signal(**args) is False
    assert db.report()["open"] == 1


def test_stop_first_on_same_bar_and_gap_is_recorded(tmp_path):
    db = ledger(tmp_path)
    db.record_signal(symbol="BTCUSDT", side="LONG", setup_type="SWEEP_FVG",
                     signal_time=900, entry=100, stop=99, targets=(101, 102, 103))
    changed = db.process_candles("BTCUSDT", [candle(1800, 98.8, 101.2, 98.5, 100)])
    report = db.report()
    assert changed == 1
    assert report["sl"] == 1
    assert report["stop_gaps"] == 1
    assert report["same_bar_collisions"] == 1
    stop = db.export_records()[0]
    assert stop["stop_reason"] == "STOP_GAP"
    assert stop["max_favorable_r"] == pytest.approx(1.2)
    assert stop["max_adverse_r"] == pytest.approx(1.5)


def test_no_timeout_before_tp1_and_two_hour_window_closes_at_last_target(tmp_path):
    db = ledger(tmp_path)
    db.record_signal(symbol="ETHUSDT", side="LONG", setup_type="SWEEP_FVG",
                     signal_time=900, entry=100, stop=98, targets=(101, 102, 103))
    db.process_candles("ETHUSDT", [candle(1800,100,101.2,99.8,101.1)])
    row = db.export_records()[0]
    assert row["status"] == "OPEN"
    assert row["target_stage"] == 1
    assert db.report()["tp"] == 0

    db.record_signal(symbol="SOLUSDT", side="LONG", setup_type="SWEEP_FVG",
                     signal_time=900, entry=100, stop=98, targets=(105, 106, 107))
    bars = [candle(1800,100,100.5,99.5,100.2), candle(2700,100.2,100.7,99.8,100.4),
            candle(3600,100.4,100.8,100.0,100.6), candle(4500,100.6,100.9,100.1,100.8)]
    db.process_candles("SOLUSDT", bars)
    report = db.report()
    assert report["open"] == 2
    assert "time" not in report

    # After TP1, a full two-hour window without TP2 closes at TP1.
    timeout_bars = [candle(1800 + i * 900, 101, 101.5, 100.5, 101.1) for i in range(1, 9)]
    assert db.process_candles("ETHUSDT", timeout_bars) == 1
    row = next(x for x in db.export_records() if x["symbol"] == "ETHUSDT")
    assert row["status"] == "TP"
    assert row["target_stage"] == 1
    assert row["exit_price"] == 101


def test_candles_are_not_processed_twice(tmp_path):
    db = ledger(tmp_path)
    db.record_signal(symbol="XRPUSDT", side="SHORT", setup_type="SWEEP_FVG",
                     signal_time=900, entry=100, stop=102, targets=(99, 98, 97))
    bars = [candle(1800,100,100.5,99.5,100.2)]
    assert db.process_candles("XRPUSDT", bars) == 0
    assert db.process_candles("XRPUSDT", bars) == 0
    assert db.report()["open"] == 1


def test_invalid_levels_rejected(tmp_path):
    db = ledger(tmp_path)
    with pytest.raises(ValueError):
        db.record_signal(symbol="BTCUSDT", side="LONG", setup_type="X",
                         signal_time=900, entry=100, stop=101, targets=(102,103,104))



def test_gold_paper_trades_are_reported_separately_by_instrument(tmp_path):
    db = ledger(tmp_path)
    db.record_signal(symbol="XAUUSDT", side="LONG", setup_type="GOLD_SWEEP_FVG",
                     signal_time=900, entry=2600, stop=2590, targets=(2615, 2625, 2635))
    db.process_candles("XAUUSDT", [candle(1800, 2600, 2616, 2598, 2612)])
    report = db.report()
    assert report["tp"] == 0
    assert report["open"] == 1
    assert report["by_symbol"]["XAUUSDT"]["open"] == 1
    assert report["by_symbol"]["XAUUSDT"]["tp"] == 0
    assert report["by_symbol"]["XAUUSDT"]["sl"] == 0

def test_30m_signal_does_not_replay_15m_bar_closed_before_entry(tmp_path):
    db = ledger(tmp_path)
    # A 30m signal candle opened at 0 and closed at 1800. The 15m
    # candle at 900 is inside that signal candle and predates the entry.
    db.record_signal(
        symbol="BTCUSDT", side="LONG", setup_type="SWEEP_FVG_30M",
        signal_time=1800, entry=100, stop=99, targets=(101, 102, 103),
        timeframe="30m",
    )
    changed = db.process_candles("BTCUSDT", [
        candle(900, 100, 100.5, 98.5, 99),
        candle(1800, 100, 101.2, 99.5, 101.1),
    ], timeframe="30m")
    report = db.report()
    assert changed == 0
    assert report["open"] == 1
    assert report["tp"] == 0
    assert report["sl"] == 0
    assert db.export_records()[0]["target_stage"] == 1


def test_export_records_returns_json_safe_open_and_closed_signal_snapshots(tmp_path):
    db = ledger(tmp_path)
    db.record_signal(
        symbol="BTCUSDT", side="LONG", setup_type="SWEEP_FVG",
        signal_time=900, entry=100, stop=99, targets=(101, 102, 103),
    )
    records = db.export_records()
    assert len(records) == 1
    assert records[0]["signal_id"] == "BTCUSDT:LONG:900"
    assert records[0]["status"] == "OPEN"
    assert records[0]["entry"] == 100.0
    assert records[0]["exit_time"] is None


def test_ordinary_stop_touch_has_distinct_reason_and_excursion_metrics(tmp_path):
    db = ledger(tmp_path)
    db.record_signal(
        symbol="ETHUSDT", side="LONG", setup_type="SWEEP_FVG",
        signal_time=900, entry=100, stop=99, targets=(102, 103, 104),
    )
    db.process_candles("ETHUSDT", [candle(1800, 100, 100.4, 98.9, 99.2)])
    record = db.export_records()[0]
    assert record["status"] == "SL"
    assert record["stop_reason"] == "NO_FOLLOW_THROUGH"
    assert record["stop_gap"] == 0
    assert record["same_bar_collision"] == 0
    assert record["max_favorable_r"] == pytest.approx(0.4)
    assert record["max_adverse_r"] == pytest.approx(1.1)
    diagnostics = db.report()["stop_diagnostics"]["NO_FOLLOW_THROUGH"]
    assert diagnostics["count"] == 1
    assert diagnostics["avg_mfe_r"] == pytest.approx(0.4)
    assert diagnostics["avg_mae_r"] == pytest.approx(1.1)
    assert diagnostics["gaps"] == 0
    assert diagnostics["collisions"] == 0


def test_legacy_paper_database_is_migrated_without_losing_rows(tmp_path):
    import sqlite3

    path = tmp_path / "legacy.sqlite3"
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE paper_trades (
            id INTEGER PRIMARY KEY, symbol TEXT NOT NULL, side TEXT NOT NULL,
            setup_type TEXT NOT NULL, signal_time INTEGER NOT NULL, entry REAL NOT NULL,
            stop REAL NOT NULL, tp1 REAL NOT NULL, tp2 REAL NOT NULL, tp3 REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'OPEN', exit_time INTEGER, exit_price REAL,
            net_return_pct REAL, bars_held INTEGER NOT NULL DEFAULT 0,
            last_processed_time INTEGER NOT NULL DEFAULT 0,
            stop_gap INTEGER NOT NULL DEFAULT 0, same_bar_collision INTEGER NOT NULL DEFAULT 0,
            UNIQUE(symbol, side, signal_time)
        );
        INSERT INTO paper_trades
        (symbol,side,setup_type,signal_time,entry,stop,tp1,tp2,tp3)
        VALUES ('BTCUSDT','LONG','OLD',900,100,99,101,102,103);
    """)
    db.commit()
    db.close()

    migrated = PaperLedger(path)
    record = migrated.export_records()[0]
    assert record["symbol"] == "BTCUSDT"
    assert record["max_favorable_r"] == 0
    assert record["max_adverse_r"] == 0
    assert record["stop_reason"] is None


def test_stop_audit_classifies_immediate_and_favorable_then_reversal(tmp_path):
    immediate = ledger(tmp_path / "immediate")
    immediate.record_signal(
        symbol="AAAUSDT", side="LONG", setup_type="SWEEP_FVG",
        signal_time=900, entry=100, stop=99, targets=(102, 103, 104),
    )
    immediate.process_candles("AAAUSDT", [candle(1800, 100, 100.1, 98.9, 99)])
    assert immediate.export_records()[0]["stop_reason"] == "IMMEDIATE_ADVERSE_INVALIDATION"

    reversal = ledger(tmp_path / "reversal")
    reversal.record_signal(
        symbol="BBBUSDT", side="LONG", setup_type="SWEEP_FVG",
        signal_time=900, entry=100, stop=99, targets=(102, 103, 104),
    )
    reversal.process_candles("BBBUSDT", [candle(1800, 100, 100.7, 98.9, 99.2)])
    assert reversal.export_records()[0]["stop_reason"] == "FAVORABLE_THEN_REVERSAL"


def test_d1_restore_is_idempotent_and_resumes_after_last_processed_bar(tmp_path):
    db = ledger(tmp_path)
    record = {
        "signal_id": "BTCUSDT:LONG:900",
        "symbol": "BTCUSDT", "side": "LONG", "setup_type": "SWEEP_FVG",
        "signal_time": 900, "entry": 100, "stop": 99,
        "tp1": 101, "tp2": 102, "tp3": 103, "status": "OPEN",
        "exit_time": None, "exit_price": None, "net_return_pct": None,
        "bars_held": 2, "last_processed_time": 1800,
        "stop_gap": 0, "same_bar_collision": 0,
        "max_favorable_r": 0.4, "max_adverse_r": 0.2, "stop_reason": None,
    }
    assert db.import_records([record]) == 1
    assert db.import_records([record]) == 0
    exported = db.export_records()[0]
    assert exported["last_processed_time"] == 1800
    # The previously processed candle is ignored; two new 15m candles close
    # the existing four-bar paper position without replaying old history.
    changed = db.process_candles("BTCUSDT", [
        candle(1800, 100, 100.2, 99.8, 100.1),
        candle(2700, 100.1, 100.3, 99.9, 100.2),
        candle(3600, 100.2, 100.4, 100.0, 100.3),
    ])
    assert changed == 0
    assert db.report()["open"] == 1


def test_d1_restore_does_not_downgrade_a_newer_local_closed_record(tmp_path):
    db = ledger(tmp_path)
    db.record_signal(
        symbol="ETHUSDT", side="LONG", setup_type="SWEEP_FVG",
        signal_time=900, entry=100, stop=99, targets=(101, 102, 103),
    )
    db.process_candles("ETHUSDT", [candle(1800, 100, 101.2, 99.8, 101.1)])
    stale_d1 = {
        "symbol": "ETHUSDT", "side": "LONG", "setup_type": "SWEEP_FVG",
        "signal_time": 900, "entry": 100, "stop": 99,
        "tp1": 101, "tp2": 102, "tp3": 103, "status": "OPEN",
        "bars_held": 0, "last_processed_time": 899,
    }
    assert db.import_records([stale_d1]) == 0
    assert db.export_records()[0]["status"] == "OPEN"
    assert db.export_records()[0]["target_stage"] == 1


def test_forward_paper_report_keeps_scan_diagnostics(tmp_path, monkeypatch):
    import asyncio
    import json

    import hamir_ai.paper_monitor as paper_monitor

    async def fake_scan():
        return ["BTCUSDT | LONG"], "نمادهای بررسی‌شده: 50 | دلایل اصلی رد سیگنال: NO_SWEEP=50"

    async def fake_risky_scan():
        return [], "Super-Risky research cycle completed"

    monkeypatch.setattr(paper_monitor, "_scan_market", fake_scan)
    monkeypatch.setattr(paper_monitor, "_scan_super_risky_market", fake_risky_scan)
    monkeypatch.setenv("HAMIR_PAPER_DB_PATH", str(tmp_path / "paper.sqlite3"))
    monkeypatch.chdir(tmp_path)

    report = asyncio.run(paper_monitor.run_once())
    saved = json.loads((tmp_path / "reports" / "latest-paper-report.json").read_text())

    assert report["scan"]["candidate_signals"] == 1
    assert "NO_SWEEP=50" in report["scan"]["summary"]
    assert saved["scan"] == report["scan"]


def test_report_groups_paper_outcomes_by_strategy_engine(tmp_path):
    ledger = PaperLedger(tmp_path / "strategy-groups.sqlite3")
    assert ledger.record_signal(
        symbol="BTCUSDT", side="LONG", setup_type="LIQUIDITY_SWEEP",
        signal_time=100, entry=100, stop=99, targets=(102, 103, 104),
    )
    assert ledger.record_signal(
        symbol="XAUUSDT", side="SHORT", setup_type="GOLD_15M_SWEEP_RECLAIM",
        signal_time=101, entry=100, stop=101, targets=(98, 97, 96),
    )
    assert ledger.record_signal(
        symbol="DOGEUSDT", side="LONG", setup_type="M5_EMA200_SWEEP_RECLAIM",
        signal_time=102, entry=100, stop=99, targets=(101.5, 102.0, 102.5),
    )
    assert ledger.record_signal(
        symbol="SOLUSDT", side="SHORT", setup_type="MAGIC_CAT_SHADOW_TREND_EMA20_PULLBACK_RECLAIM",
        signal_time=103, entry=100, stop=101, targets=(99, 98, 97),
    )
    report = ledger.report()
    assert report["by_strategy"]["live"]["open"] == 1
    assert report["by_strategy"]["gold"]["open"] == 1
    assert report["by_strategy"]["super_risky"]["open"] == 1
    assert report["by_strategy"]["gold"]["tp"] == 0
    assert report["by_strategy"]["super_risky"]["sl"] == 0
    assert report["by_strategy"]["magic_cat_shadow"]["open"] == 1


def test_paper_report_text_separates_magic_cat_gold_risky_and_shadow_engines(tmp_path):
    from hamir_ai.telegram_bot import _paper_report_text

    ledger = PaperLedger(tmp_path / "report-engines.sqlite3")
    ledger.record_signal(
        symbol="BTCUSDT", side="LONG", setup_type="LIQUIDITY_SWEEP",
        signal_time=100, entry=100, stop=99, targets=(102, 103, 104),
    )
    ledger.record_signal(
        symbol="XAUUSDT", side="SHORT", setup_type="GOLD_15M_SWEEP_RECLAIM",
        signal_time=101, entry=100, stop=101, targets=(98, 97, 96),
    )
    ledger.record_signal(
        symbol="DOGEUSDT", side="LONG", setup_type="M5_EMA200_SWEEP_RECLAIM",
        signal_time=102, entry=100, stop=99, targets=(101.5, 102, 102.5),
    )
    ledger.record_signal(
        symbol="SOLUSDT", side="SHORT", setup_type="MAGIC_CAT_SHADOW_TREND_PULLBACK",
        signal_time=103, entry=100, stop=101, targets=(99, 98, 97),
    )

    report_text = _paper_report_text(ledger.report())

    assert "کت جادویی:" in report_text
    assert "طلا:" in report_text
    assert "سوپرریسکی" in report_text
    assert "موتور جایگزین پژوهشی" in report_text


def test_push_scans_restore_and_persist_forward_paper_ledger():
    from pathlib import Path

    workflow = Path(".github/workflows/hamir-scan.yml").read_text(encoding="utf-8")
    assert "if: github.event_name == 'schedule' || github.event_name == 'push' || github.event_name == 'workflow_dispatch'" in workflow
    assert "if: always() && (github.event_name == 'schedule' || github.event_name == 'push' || (github.event_name == 'workflow_dispatch' && inputs.request_id == ''))" in workflow
    assert "if: always() && (github.event_name == 'schedule' || github.event_name == 'push' || github.event_name == 'workflow_dispatch')" in workflow


def test_gold_shadow_engine_is_classified_separately(tmp_path):
    ledger = PaperLedger(tmp_path / "gold-shadow.sqlite3")
    assert ledger.record_signal(
        symbol="XAUUSDT", side="LONG", setup_type="GOLD_SHADOW_TREND_EMA20_PULLBACK_RECLAIM_RESEARCH",
        signal_time=1_800_000_000, entry=100, stop=99, targets=(102, 103, 104),
    )
    report = ledger.report()
    assert report["by_strategy"]["gold_shadow"]["open"] == 1


def test_paper_report_includes_gold_shadow_engine_label():
    from pathlib import Path

    source = Path("src/hamir_ai/telegram_bot.py").read_text(encoding="utf-8")
    assert '("gold_shadow", "طلا · موتور جایگزین پژوهشی")' in source


def test_30m_paper_trade_advances_only_on_30m_candles(tmp_path):
    from hamir_ai.exchange.models import Candle
    from hamir_ai.paper_ledger import PaperLedger

    ledger = PaperLedger(tmp_path / "timeframe.sqlite3")
    signal_time = 1_800_000_000
    assert ledger.record_signal(
        symbol="BTCUSDT", side="LONG", setup_type="TEST_30M",
        signal_time=signal_time, entry=100, stop=99,
        targets=(102, 103, 104), timeframe="30m",
    )

    bars15 = [
        Candle(timestamp=signal_time + i * 900, open=100.1, high=100.4,
               low=99.9, close=100.2, volume=10)
        for i in range(4)
    ]
    assert ledger.process_candles("BTCUSDT", bars15, timeframe="15m") == 0
    assert ledger.report()["open"] == 1
    assert ledger.export_records()[0]["timeframe"] == "30m"

    bars30 = [
        Candle(timestamp=signal_time + i * 1800, open=100.1, high=100.4,
               low=99.9, close=100.2, volume=10)
        for i in range(4)
    ]
    assert ledger.process_candles("BTCUSDT", bars30, timeframe="30m") == 0
    report = ledger.report()
    assert report["open"] == 1


def test_import_legacy_30m_setup_infers_timeframe(tmp_path):
    from hamir_ai.paper_ledger import PaperLedger

    ledger = PaperLedger(tmp_path / "legacy-timeframe.sqlite3")
    imported = ledger.import_records([{
        "symbol": "ETHUSDT", "side": "LONG",
        "setup_type": "MAGIC_CAT_SHADOW_TEST_30M",
        "signal_time": 1_800_000_000, "entry": 100, "stop": 99,
        "tp1": 102, "tp2": 103, "tp3": 104, "status": "OPEN",
        "bars_held": 0, "last_processed_time": 1_799_999_999,
    }])
    assert imported == 1
    assert ledger.export_records()[0]["timeframe"] == "30m"


def test_same_symbol_side_and_boundary_can_store_distinct_timeframes(tmp_path):
    from hamir_ai.paper_ledger import PaperLedger

    ledger = PaperLedger(tmp_path / "distinct-timeframes.sqlite3")
    base = dict(
        symbol="BTCUSDT", side="LONG", signal_time=1_800_000_000,
        entry=100, stop=99, targets=(102, 103, 104),
    )
    assert ledger.record_signal(setup_type="SETUP_15M", timeframe="15m", **base)
    assert ledger.record_signal(setup_type="SETUP_30M", timeframe="30m", **base)
    assert not ledger.record_signal(setup_type="DUPLICATE_15M", timeframe="15m", **base)
    rows = ledger.export_records()
    assert {row["timeframe"] for row in rows} == {"15m", "30m"}
    assert len({row["signal_id"] for row in rows}) == 2


def test_legacy_ledger_migrates_unique_key_without_losing_records(tmp_path):
    import sqlite3
    from hamir_ai.paper_ledger import PaperLedger

    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE paper_trades (
                id INTEGER PRIMARY KEY,
                symbol TEXT NOT NULL,
                side TEXT NOT NULL CHECK(side IN ('LONG','SHORT')),
                setup_type TEXT NOT NULL,
                signal_time INTEGER NOT NULL,
                entry REAL NOT NULL,
                stop REAL NOT NULL,
                tp1 REAL NOT NULL,
                tp2 REAL NOT NULL,
                tp3 REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN','TP','SL','TIME')),
                exit_time INTEGER,
                exit_price REAL,
                net_return_pct REAL,
                bars_held INTEGER NOT NULL DEFAULT 0,
                last_processed_time INTEGER NOT NULL DEFAULT 0,
                stop_gap INTEGER NOT NULL DEFAULT 0,
                same_bar_collision INTEGER NOT NULL DEFAULT 0,
                UNIQUE(symbol, side, signal_time)
            );
            INSERT INTO paper_trades
                (symbol,side,setup_type,signal_time,entry,stop,tp1,tp2,tp3,status,
                 exit_time,exit_price,net_return_pct,bars_held,last_processed_time)
            VALUES ('BTCUSDT','LONG','OLD_30M',1800000000,100,99,102,103,104,
                    'TIME',1800007200,99.5,-0.5,4,1800006300);
        """)

    ledger = PaperLedger(path)
    legacy = ledger.export_records()[0]
    assert legacy["timeframe"] == "30m"
    assert legacy["status"] == "OPEN"
    assert legacy["bars_held"] == 0
    assert legacy["net_return_pct"] is None
    assert ledger.record_signal(
        symbol="BTCUSDT", side="LONG", setup_type="NEW_15M",
        signal_time=1_800_000_000, entry=100, stop=99,
        targets=(102, 103, 104), timeframe="15m",
    )
    assert len(ledger.export_records()) == 2


def test_restore_keeps_timeframe_suffixed_d1_30m_outcome(tmp_path):
    from hamir_ai.paper_ledger import PaperLedger

    ledger = PaperLedger(tmp_path / "restore-30m.sqlite3")
    imported = ledger.import_records([{
        "signal_id": "ETHUSDT:LONG:1800000000:30m",
        "symbol": "ETHUSDT", "side": "LONG",
        "setup_type": "MAGIC_CAT_30M",
        "signal_time": 1_800_000_000, "entry": 100, "stop": 99,
        "tp1": 102, "tp2": 103, "tp3": 104, "status": "TIME",
        "exit_time": 1_800_007_200, "exit_price": 100.2,
        "net_return_pct": 0.08, "bars_held": 4,
        "last_processed_time": 1_800_007_200,
    }])
    assert imported == 1
    row = ledger.export_records()[0]
    assert row["timeframe"] == "30m"
    assert row["status"] == "OPEN"
    assert row["bars_held"] == 4
    assert row["net_return_pct"] is None


def test_super_risky_single_structural_target_is_valid_in_paper_ledger(tmp_path):
    from hamir_ai.exchange.models import Candle
    from hamir_ai.paper_ledger import PaperLedger

    ledger = PaperLedger(tmp_path / "super-risky-single-target.sqlite3")
    signal_time = 1_800_000_000
    assert ledger.record_signal(
        symbol="BTCUSDT", side="LONG", setup_type="M5_EMA200_SWEEP_RECLAIM",
        signal_time=signal_time, entry=100, stop=99,
        targets=(101.5, 101.5, 101.5), timeframe="5m",
    )
    candles = [
        Candle(timestamp=signal_time + i * 300, open=100.1, high=100.2, low=100.0, close=100.1, volume=10)
        for i in range(1, 4)
    ]
    candles[0] = candles[0].model_copy(update={"high": 101.6})
    assert ledger.process_candles("BTCUSDT", candles, timeframe="5m") == 1
    row = ledger.export_records()[0]
    assert row["status"] == "TP"
    assert row["timeframe"] == "5m"
    assert row["tp1"] == row["tp2"] == row["tp3"] == 101.5



def test_super_risky_remains_open_beyond_three_candles_until_target_or_stop(tmp_path):
    from hamir_ai.exchange.models import Candle
    from hamir_ai.paper_ledger import PaperLedger

    ledger = PaperLedger(tmp_path / "super-risky-no-time-exit.sqlite3")
    signal_time = 1_800_000_000
    ledger.record_signal(
        symbol="BTCUSDT", side="LONG", setup_type="M5_EMA200_SWEEP_RECLAIM",
        signal_time=signal_time, entry=100, stop=99,
        targets=(101.5, 101.5, 101.5), timeframe="5m",
    )
    bars = [
        Candle(timestamp=signal_time + i * 300, open=100.1, high=100.8, low=99.8, close=100.2, volume=10)
        for i in range(1, 10)
    ]
    assert ledger.process_candles("BTCUSDT", bars, timeframe="5m") == 0
    row = ledger.export_records()[0]
    assert row["status"] == "OPEN"
    assert row["target_stage"] == 0
    assert row["exit_time"] is None


def test_import_accepts_only_m5_single_target_for_equal_target_levels(tmp_path):
    from hamir_ai.paper_ledger import PaperLedger

    ledger = PaperLedger(tmp_path / "super-risky-import.sqlite3")
    imported = ledger.import_records([{
        "signal_id": "BTCUSDT:LONG:1800000000:5m",
        "symbol": "BTCUSDT", "side": "LONG",
        "setup_type": "M5_EMA200_SWEEP_RECLAIM",
        "timeframe": "5m", "signal_time": 1_800_000_000,
        "entry": 100, "stop": 99, "tp1": 101.5, "tp2": 101.5, "tp3": 101.5,
        "status": "OPEN", "bars_held": 0,
    }])
    assert imported == 1
    assert ledger.export_records()[0]["timeframe"] == "5m"


def test_trade_has_no_timeout_before_tp1_and_closes_after_two_hours_without_tp2(tmp_path):
    from hamir_ai.exchange.models import Candle
    from hamir_ai.paper_ledger import PaperLedger

    ledger = PaperLedger(tmp_path / "staged-targets.sqlite3")
    signal_time = 1_800_000_000
    assert ledger.record_signal(
        symbol="ETHUSDT", side="LONG", setup_type="MAGIC_CAT_15M",
        signal_time=signal_time, entry=100, stop=98,
        targets=(102, 104, 106), timeframe="15m",
    )
    before_tp1 = [
        Candle(timestamp=signal_time + i * 900, open=100, high=101, low=99, close=100, volume=10)
        for i in range(1, 13)
    ]
    assert ledger.process_candles("ETHUSDT", before_tp1, timeframe="15m") == 0
    row = ledger.export_records()[0]
    assert row["status"] == "OPEN"
    assert row["target_stage"] == 0

    tp1_bar = Candle(timestamp=signal_time + 13 * 900, open=100, high=102.2, low=99.5, close=101.8, volume=10)
    assert ledger.process_candles("ETHUSDT", [tp1_bar], timeframe="15m") == 0
    row = ledger.export_records()[0]
    assert row["status"] == "OPEN"
    assert row["target_stage"] == 1
    assert row["target_stage_time"] == tp1_bar.timestamp

    wait_bars = [
        Candle(timestamp=tp1_bar.timestamp + i * 900, open=101, high=101.5, low=100.5, close=101, volume=10)
        for i in range(1, 9)
    ]
    assert ledger.process_candles("ETHUSDT", wait_bars, timeframe="15m") == 1
    row = ledger.export_records()[0]
    assert row["status"] == "TP"
    assert row["target_stage"] == 1
    assert row["exit_price"] == 102



def test_tp2_touch_after_two_hour_deadline_closes_at_tp1(tmp_path):
    from hamir_ai.exchange.models import Candle
    from hamir_ai.paper_ledger import PaperLedger

    ledger = PaperLedger(tmp_path / "late-tp2.sqlite3")
    signal_time = 1_800_000_000
    ledger.record_signal(symbol="ETHUSDT", side="LONG", setup_type="MAGIC_CAT_15M",
                         signal_time=signal_time, entry=100, stop=98,
                         targets=(102, 104, 106), timeframe="15m")
    tp1 = Candle(timestamp=signal_time + 900, open=100, high=102.2, low=99.5, close=102, volume=10)
    assert ledger.process_candles("ETHUSDT", [tp1], timeframe="15m") == 0
    late_tp2 = Candle(timestamp=tp1.timestamp + 7200, open=102, high=104.2, low=101.5, close=104, volume=10)
    assert ledger.process_candles("ETHUSDT", [late_tp2], timeframe="15m") == 1
    row = ledger.export_records()[0]
    assert row["status"] == "TP"
    assert row["target_stage"] == 1
    assert row["exit_price"] == 102




def test_tp3_touch_after_two_hour_deadline_closes_at_tp2(tmp_path):
    from hamir_ai.exchange.models import Candle
    from hamir_ai.paper_ledger import PaperLedger

    ledger = PaperLedger(tmp_path / "late-tp3.sqlite3")
    signal_time = 1_800_000_000
    ledger.record_signal(symbol="ETHUSDT", side="LONG", setup_type="MAGIC_CAT_15M",
                         signal_time=signal_time, entry=100, stop=98,
                         targets=(102, 104, 106), timeframe="15m")
    tp1 = Candle(timestamp=signal_time + 900, open=100, high=102.2, low=99.5, close=102, volume=10)
    tp2 = Candle(timestamp=signal_time + 1800, open=102, high=104.2, low=101.5, close=104, volume=10)
    assert ledger.process_candles("ETHUSDT", [tp1, tp2], timeframe="15m") == 0
    late_tp3 = Candle(timestamp=tp2.timestamp + 7200, open=104, high=106.2, low=103.5, close=106, volume=10)
    assert ledger.process_candles("ETHUSDT", [late_tp3], timeframe="15m") == 1
    row = ledger.export_records()[0]
    assert row["status"] == "TP"
    assert row["target_stage"] == 2
    assert row["exit_price"] == 104


def test_tp2_and_tp3_progression_uses_two_hour_windows(tmp_path):
    from hamir_ai.exchange.models import Candle
    from hamir_ai.paper_ledger import PaperLedger

    ledger = PaperLedger(tmp_path / "tp2-tp3.sqlite3")
    signal_time = 1_800_000_000
    ledger.record_signal(symbol="BTCUSDT", side="LONG", setup_type="MAGIC_CAT_15M",
                         signal_time=signal_time, entry=100, stop=98,
                         targets=(102, 104, 106), timeframe="15m")
    bars = [
        Candle(timestamp=signal_time + 900, open=100, high=102.1, low=99.5, close=102, volume=10),
        Candle(timestamp=signal_time + 1800, open=102, high=104.1, low=101.5, close=104, volume=10),
        Candle(timestamp=signal_time + 2700, open=104, high=106.1, low=103.5, close=106, volume=10),
    ]
    assert ledger.process_candles("BTCUSDT", bars, timeframe="15m") == 1
    row = ledger.export_records()[0]
    assert row["status"] == "TP"
    assert row["target_stage"] == 3
    assert row["exit_price"] == 106


def test_open_trades_returns_only_active_positions_for_scheduled_monitoring(tmp_path):
    db = ledger(tmp_path)
    db.record_signal(
        symbol="BTCUSDT", side="LONG", setup_type="SWEEP_FVG",
        signal_time=900, entry=100, stop=99, targets=(101, 102, 103),
    )
    db.record_signal(
        symbol="ETHUSDT", side="SHORT", setup_type="SWEEP_FVG",
        signal_time=900, entry=100, stop=101, targets=(99, 98, 97),
    )
    db.process_candles("ETHUSDT", [candle(1800, 100, 101.2, 98.8, 99.0)])
    rows = db.open_trades()
    assert [row["symbol"] for row in rows] == ["BTCUSDT"]
    assert rows[0]["status"] == "OPEN"


def test_report_includes_each_stop_case_and_negative_setup_release_action(tmp_path):
    db = ledger(tmp_path)
    for i in range(35):
        db.record_signal(
            symbol="UNIUSDT", side="SHORT", setup_type="M5_EMA200_SWEEP_RECLAIM",
            signal_time=900 + i * 900, entry=100, stop=101,
            targets=(99, 99, 99), timeframe="5m",
        )
        # One adverse 5m bar hits the original stop with little/no progress.
        db.process_candles(
            "UNIUSDT",
            [candle(1200 + i * 900, 100, 101.2, 99.95, 100.1)],
            timeframe="5m",
        )
    report = db.report()
    assert report["sl"] == 35
    assert len(report["stop_cases"]) == 35
    assert report["stop_cases"][0]["signal_id"].endswith(":5m")
    assert report["stop_cases"][0]["evidence_status"] == "OBSERVED_PER_TRADE_METRICS_NO_TICK_LEVEL_CAUSAL_CLAIM"
    action = next(x for x in report["strategy_health_actions"] if x["setup_type"] == "M5_EMA200_SWEEP_RECLAIM")
    assert action["closed"] == 35
    assert action["automatic_release_action"] == "HOLD_OUT_OF_LIVE_RELEASE_NEGATIVE_EXPECTANCY"


def test_zero_target_setup_is_quarantined_after_ten_closed_losses(tmp_path):
    db = ledger(tmp_path / "early-quarantine.sqlite3")
    for i in range(12):
        signal_time = 900 + i * 900
        db.record_signal(
            symbol="TESTUSDT", side="SHORT", setup_type="MAGIC_CAT_SHADOW_BAD_RETEST_15M",
            signal_time=signal_time, entry=100, stop=101,
            targets=(98, 97, 96), timeframe="15m",
        )
        db.process_candles(
            "TESTUSDT",
            [candle(signal_time + 900, 100, 101.2, 99.9, 100.2)],
            timeframe="15m",
        )
    action = next(
        item for item in db.report()["strategy_health_actions"]
        if item["setup_type"] == "MAGIC_CAT_SHADOW_BAD_RETEST_15M"
    )
    assert action["closed"] == 12
    assert action["targets"] == 0
    assert action["automatic_release_action"] == "HOLD_OUT_OF_LIVE_RELEASE_NEGATIVE_EXPECTANCY"
