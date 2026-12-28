from hamir_ai.stop_audit import build_stop_audit, classify_stop


def stop(symbol, *, risk, mae, mfe, bars, gap=False, collision=False):
    return {
        "symbol": symbol,
        "side": "SHORT",
        "signal_time": 100,
        "entry_time": 200,
        "tp1_outcome": "SL",
        "stop_distance_pct": risk,
        "mae_before_exit_pct": mae,
        "mfe_before_exit_pct": mfe,
        "bars_to_exit": bars,
        "stop_gap": gap,
        "same_bar_stop_target_collision": collision,
    }


def test_immediate_stop_with_no_follow_through_is_flagged():
    result = classify_stop(stop("ETHUSDT", risk=0.2045, mae=0.5062, mfe=0.0439, bars=1))
    assert result["category"] == "IMMEDIATE_ADVERSE_INVALIDATION"
    assert result["mfe_r"] < 0.25
    assert result["root_cause_status"] == "PROVISIONAL_REQUIRES_CANDLE_LEVEL_REVIEW"
    assert any("TIGHT_STOP_REVIEW" in flag for flag in result["review_flags"])


def test_favorable_move_then_reversal_is_separated():
    result = classify_stop(stop("DOGEUSDT", risk=0.6166, mae=1.094, mfe=0.5365, bars=4))
    assert result["category"] == "FAVORABLE_THEN_REVERSAL"
    assert result["mfe_r"] > 0.5


def test_gap_and_same_bar_collision_take_priority():
    gap = classify_stop(stop("A", risk=1, mae=1, mfe=0, bars=1, gap=True))
    collision = classify_stop(stop("B", risk=1, mae=1, mfe=1, bars=1, collision=True))
    assert gap["category"] == "STOP_GAP"
    assert collision["category"] == "SAME_BAR_AMBIGUITY"


def test_report_audits_each_stop_but_never_auto_changes_strategy():
    report = {
        "generated_at_utc": "2026-12-18T00:00:00Z",
        "trades": [
            stop("ETHUSDT", risk=0.2045, mae=0.5062, mfe=0.0439, bars=1),
            stop("DOGEUSDT", risk=0.6166, mae=1.094, mfe=0.5365, bars=4),
            {"symbol": "BTCUSDT", "tp1_outcome": "TIME"},
        ],
    }
    audit = build_stop_audit(report)
    assert audit["signals"] == 3
    assert audit["stops"] == 2
    assert audit["categories"] == {
        "IMMEDIATE_ADVERSE_INVALIDATION": 1,
        "FAVORABLE_THEN_REVERSAL": 1,
    }
    assert "No single stop causes a parameter rewrite" in audit["policy"]



def test_candle_level_context_is_preserved_in_stop_audit():
    trade = stop("BTCUSDT", risk=1.0, mae=1.4, mfe=0.2, bars=4)
    context = [
        {"timestamp": 100, "role": "signal", "open": 100, "high": 101,
         "low": 99, "close": 100.5, "volume": 10}
    ]
    trade["candle_context"] = context
    result = classify_stop(trade)
    assert result["candle_context"] == context



def test_stop_audit_reports_execution_timeframe():
    trade = stop("BTCUSDT", risk=1.0, mae=1.4, mfe=0.2, bars=4)
    trade["timeframe"] = "30m"
    result = classify_stop(trade)
    assert result["timeframe"] == "30m"


def test_report_audits_research_stops_and_keeps_source_labels():
    report = {
        "generated_at_utc": "2026-12-21T00:00:00Z",
        "trades": [stop("BTCUSDT", risk=1, mae=1.2, mfe=0.1, bars=1)],
        "research_5m": {
            "trades": [stop("ETHUSDT", risk=1, mae=1.1, mfe=0.1, bars=2)]
        },
        "research_structure_pullback": {
            "trades": [
                stop("DOGEUSDT", risk=1, mae=1.2, mfe=0.7, bars=3),
                {"symbol": "XRPUSDT", "tp1_outcome": "TIME"},
            ]
        },
    }

    audit = build_stop_audit(report)

    assert audit["signals"] == 4
    assert audit["production_signals"] == 1
    assert audit["research_signals"] == 3
    assert audit["stops"] == 3
    assert audit["stops_by_source"] == {
        "production": 1,
        "research_5m": 1,
        "research_structure_pullback": 1,
    }
    assert {case["source"] for case in audit["cases"]} == {
        "production", "research_5m", "research_structure_pullback"
    }


def test_super_risky_stops_are_not_omitted_and_negative_setup_is_held_out():
    report = {
        "generated_at_utc": "2026-12-28T00:00:00Z",
        "trades": [],
        "super_risky_5m": {
            "trades": [
                {
                    **stop("UNIUSDT", risk=0.62, mae=0.88, mfe=0.10, bars=2),
                    "setup_type": "M5_EMA200_SWEEP_RECLAIM",
                    "timeframe": "5m",
                    "tp1_net_return_pct": -1.1,
                }
                for _ in range(40)
            ]
        },
    }
    audit = build_stop_audit(report)
    assert audit["stops"] == 40
    assert audit["stops_by_source"]["super_risky_5m"] == 40
    assert audit["stop_reason_counts"]["PLAIN_STOP_TOUCH"] == 40
    action = audit["strategy_health_actions"][0]
    assert action["trades"] == 40
    assert action["automatic_release_action"] == "HOLD_OUT_OF_LIVE_RELEASE_NEGATIVE_EXPECTANCY"


def test_two_bar_stop_without_progress_has_specific_entry_quality_classification():
    trade = stop("UNIUSDT", risk=0.62, mae=0.88, mfe=0.10, bars=2)
    result = classify_stop(trade)
    assert result["category"] == "EARLY_ENTRY_NO_FOLLOW_THROUGH"
    assert result["stop_reason"] == "PLAIN_STOP_TOUCH"
