from hamir_ai.telegram_bot import _scan_funnel_line


def test_scan_funnel_line_reports_all_stages_in_stable_order():
    line = _scan_funnel_line({
        "contracts": 60,
        "orderbooks_ok": 58,
        "orderbook_errors": 2,
        "spread_eligible": 45,
        "symbols_evaluated": 45,
        "strategy_candidates": 3,
        "strategy_rejections": 42,
        "stale_candles": 1,
        "quote_refresh_failures": 0,
        "quote_invalid": 0,
        "wide_final_spread": 1,
        "entry_rejections": 1,
        "paper_records": 2,
    })

    assert line.startswith("contracts=60 | orderbooks_ok=58 | orderbook_errors=2")
    assert "strategy_candidates=3 | strategy_rejections=42" in line
    assert line.endswith("entry_rejections=1 | paper_records=2")


def test_scan_funnel_line_defaults_missing_counts_to_zero():
    assert _scan_funnel_line({}) == (
        "contracts=0 | orderbooks_ok=0 | orderbook_errors=0 | spread_eligible=0 | "
        "symbols_evaluated=0 | strategy_candidates=0 | strategy_rejections=0 | "
        "stale_candles=0 | quote_refresh_failures=0 | quote_invalid=0 | "
        "wide_final_spread=0 | entry_rejections=0 | paper_records=0"
    )
