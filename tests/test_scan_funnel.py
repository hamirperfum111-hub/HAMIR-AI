from hamir_ai.telegram_bot import _scan_funnel_line


def test_scan_funnel_line_reports_all_stages_in_stable_order():
    line = _scan_funnel_line({
        "contracts": 60,
        "orderbooks_ok": 58,
        "orderbook_errors": 2,
        "quote_missing": 1,
        "crossed_books": 1,
        "price_or_volume_missing": 2,
        "spread_too_wide": 3,
        "backfill_candidates_checked": 11,
        "backfill_eligible_added": 8,
        "universe_selected": 60,
        "spread_eligible": 3,
        "symbols_evaluated": 45,
        "strategy_candidates": 3,
        "strategy_rejections": 42,
        "stale_candles": 1,
        "stale_final_orderbooks": 2,
        "quote_refresh_failures": 0,
        "quote_invalid": 0,
        "wide_final_spread": 1,
        "entry_rejections": 1,
        "paper_records": 2,
    })

    assert line.startswith("contracts=60 | orderbooks_ok=58 | orderbook_errors=2")
    assert "quote_missing=1 | crossed_books=1 | price_or_volume_missing=2 | spread_too_wide=3" in line
    assert "backfill_candidates_checked=11 | backfill_eligible_added=8 | universe_selected=60 | spread_eligible=3" in line
    assert "strategy_candidates=3 | strategy_rejections=42" in line
    assert "stale_candles=1 | stale_final_orderbooks=2 | quote_refresh_failures=0" in line
    assert line.endswith("entry_rejections=1 | paper_records=2")


def test_scan_funnel_line_defaults_missing_counts_to_zero():
    assert _scan_funnel_line({}) == (
        "contracts=0 | orderbooks_ok=0 | orderbook_errors=0 | quote_missing=0 | crossed_books=0 | "
        "price_or_volume_missing=0 | spread_too_wide=0 | backfill_candidates_checked=0 | "
        "backfill_eligible_added=0 | universe_selected=0 | spread_eligible=0 | "
        "history_ready=0 | symbols_evaluated=0 | smart_batches=0 | smart_fallback_expansions=0 | "
        "smart_candidates_considered=0 | strategy_candidates=0 | strategy_rejections=0 | "
        "shadow_regime_router_candidates=0 | shadow_regime_router_rejections=0 | shadow_paper_records=0 | "
        "gold_shadow_router_candidates=0 | gold_shadow_router_rejections=0 | gold_shadow_paper_records=0 | "
        "stale_candles=0 | stale_final_orderbooks=0 | quote_refresh_failures=0 | quote_invalid=0 | "
        "wide_final_spread=0 | entry_rejections=0 | paper_records=0"
    )



def test_universe_priority_line_persists_shadow_features_without_treating_them_as_signals():
    from types import SimpleNamespace
    from hamir_ai.telegram_bot import _universe_priority_line

    ranked = [
        SimpleNamespace(
            contract=SimpleNamespace(
                market_symbol="BTCUSDT",
                book_imbalance_5=0.125,
                microprice_delta_bps=0.75,
            ),
            score=88.25,
            basis_rank_score=72.0,
        ),
    ]
    line = _universe_priority_line(ranked)
    assert "BTCUSDT:Q88.2/B72.0/OB0.125/MP0.75bp" in line
    assert "اولویت بررسی" in line


def test_universe_priority_line_is_empty_when_no_contracts():
    from hamir_ai.telegram_bot import _universe_priority_line

    assert _universe_priority_line([]) == ""


def test_smart_scan_expands_ranked_batches_until_a_valid_candidate_is_found():
    import asyncio
    from hamir_ai.telegram_bot import _evaluate_ranked_batches

    visited = []

    async def evaluate(candidate):
        visited.append(candidate)
        return "VALID" if candidate == 18 else None

    results, batches = asyncio.run(
        _evaluate_ranked_batches(list(range(35)), evaluate, batch_size=15)
    )

    assert batches == 2
    assert visited == list(range(30))
    assert results[18] == "VALID"


def test_smart_scan_checks_entire_universe_when_no_candidate_passes():
    import asyncio
    from hamir_ai.telegram_bot import _evaluate_ranked_batches

    visited = []

    async def evaluate(candidate):
        visited.append(candidate)
        return None

    results, batches = asyncio.run(
        _evaluate_ranked_batches(list(range(32)), evaluate, batch_size=15)
    )

    assert batches == 3
    assert visited == list(range(32))
    assert len(results) == 32


def test_ranked_backfill_batch_preserves_volume_order_and_skips_checked_symbols():
    from types import SimpleNamespace
    from hamir_ai.telegram_bot import _ranked_backfill_batch

    ranked = [
        SimpleNamespace(market_symbol=f"COIN{i}USDT")
        for i in range(8)
    ]
    ranked.insert(5, SimpleNamespace(market_symbol="COIN2USDT"))
    batch = _ranked_backfill_batch(
        ranked, {"COIN0USDT", "COIN1USDT", "COIN4USDT"}, batch_size=3
    )
    assert [item.market_symbol for item in batch] == [
        "COIN2USDT", "COIN3USDT", "COIN5USDT"
    ]



def test_discovery_component_line_exposes_nonoverlapping_score_roles():
    from types import SimpleNamespace
    from hamir_ai.telegram_bot import _discovery_components_line

    item = SimpleNamespace(
        contract=SimpleNamespace(market_symbol="BTCUSDT"),
        score=82.0,
        direction="LONG",
        coverage=1.0,
        components={
            "trend_persistence": 80.0,
            "relative_strength_6h": 75.0,
            "impulse_15m": 90.0,
            "market_quality": 82.0,
        },
    )
    line = _discovery_components_line([item])
    assert "BTCUSDT:T80.0/RS675.0/IMP1590.0/MQ82.0/C100%" in line


def test_unique_discovery_candidates_keeps_best_direction_once_per_symbol():
    from types import SimpleNamespace
    from hamir_ai.telegram_bot import _unique_discovery_candidates

    def item(symbol, score, direction):
        return SimpleNamespace(
            contract=SimpleNamespace(market_symbol=symbol),
            score=score,
            direction=direction,
        )

    ranked = [
        item("BTCUSDT", 91.0, "LONG"),
        item("ETHUSDT", 88.0, "SHORT"),
        item("BTCUSDT", 84.0, "SHORT"),
        item("XRPUSDT", 82.0, "LONG"),
    ]
    unique = _unique_discovery_candidates(ranked)
    assert [(x.contract.market_symbol, x.direction) for x in unique] == [
        ("BTCUSDT", "LONG"), ("ETHUSDT", "SHORT"), ("XRPUSDT", "LONG")
    ]


def test_scan_funnel_exposes_isolated_shadow_paper_records():
    line = _scan_funnel_line({
        "shadow_regime_router_candidates": 1,
        "shadow_paper_records": 1,
    })
    assert "shadow_regime_router_candidates=1" in line
    assert "shadow_paper_records=1" in line


def test_gold_scan_uses_short_context_validation_not_crypto_ema200_requirement():
    from pathlib import Path

    source = Path("src/hamir_ai/telegram_bot.py").read_text(encoding="utf-8")
    assert 'hourly_minimum = 3 if contract.market_symbol in {"XAUUSDT", "PAXGUSDT"} else 200' in source


def test_paper_entry_boundary_uses_candidate_timeframe():
    from types import SimpleNamespace
    from hamir_ai.exchange.models import Candle
    from hamir_ai.telegram_bot import _candidate_entry_boundary

    c15 = [Candle(timestamp=1_800_000_000, open=1, high=2, low=1, close=2, volume=1)]
    c30 = [Candle(timestamp=1_800_001_800, open=1, high=2, low=1, close=2, volume=1)]
    assert _candidate_entry_boundary(SimpleNamespace(timeframe="15m"), c15, c30) == 1_800_000_900
    assert _candidate_entry_boundary(SimpleNamespace(timeframe="30m"), c15, c30) == 1_800_003_600


def test_loss_making_shadow_router_is_disabled_in_production_even_if_env_is_set(monkeypatch):
    from hamir_ai.telegram_bot import _shadow_router_enabled

    monkeypatch.delenv("HAMIR_ENABLE_SHADOW_ROUTER", raising=False)
    assert _shadow_router_enabled() is False
    monkeypatch.setenv("HAMIR_ENABLE_SHADOW_ROUTER", "true")
    assert _shadow_router_enabled() is False


def test_30m_history_is_aggregated_only_from_contiguous_aligned_15m_bars():
    from hamir_ai.exchange.models import Candle
    from hamir_ai.telegram_bot import _aggregate_15m_to_30m

    start = 1_800_000_000
    bars = [
        Candle(timestamp=start, open=100, high=101, low=99, close=100.5, volume=10),
        Candle(timestamp=start + 900, open=100.5, high=102, low=100, close=101.5, volume=12),
        Candle(timestamp=start + 1800, open=101.5, high=103, low=101, close=102.5, volume=14),
        Candle(timestamp=start + 2700, open=102.5, high=104, low=102, close=103.5, volume=16),
    ]
    aggregated = _aggregate_15m_to_30m(bars)
    assert len(aggregated) == 2
    assert aggregated[0].timestamp == start
    assert (aggregated[0].open, aggregated[0].high, aggregated[0].low,
            aggregated[0].close, aggregated[0].volume) == (100, 102, 99, 101.5, 22)
    assert aggregated[1].timestamp == start + 1800


def test_30m_aggregation_skips_pairs_with_missing_15m_candles():
    from hamir_ai.exchange.models import Candle
    from hamir_ai.telegram_bot import _aggregate_15m_to_30m

    start = 1_800_000_000
    bars = [
        Candle(timestamp=start, open=100, high=101, low=99, close=100, volume=1),
        Candle(timestamp=start + 1800, open=100, high=101, low=99, close=100, volume=1),
    ]
    assert _aggregate_15m_to_30m(bars) == []
