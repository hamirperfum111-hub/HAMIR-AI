from hamir_ai.publisher import signal_key


def test_channel_event_logger_persists_publication_result(monkeypatch):
    import json
    from hamir_ai import publisher

    monkeypatch.setenv("TELEGRAM_PANEL_API_URL", "https://worker.example")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "test-secret")
    captured = {}

    class Response:
        status = 200
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return Response()

    monkeypatch.setattr(publisher.urllib.request, "urlopen", fake_urlopen)
    publisher._log_channel_event(
        event_type="signal", status="sent", signal_key_value="BTCUSDT|LONG",
        symbol="BTCUSDT", side="LONG", message_id=42,
    )
    assert captured["url"] == "https://worker.example/internal/channel-event"
    assert captured["payload"]["event_type"] == "signal"
    assert captured["payload"]["status"] == "sent"
    assert captured["payload"]["message_id"] == "42"
    assert captured["headers"]["X-hamir-internal-token"] == "test-secret"


def test_signal_key_uses_symbol_direction_and_closed_bar_timestamp():
    signal = "NOTUSDT | LONG\nEntry: 0.0004\nSignal candle: 1800000000"
    assert signal_key(signal) == "NOTUSDT | LONG|Signal candle: 1800000000"


def test_persistent_publisher_requires_explicit_strategy_approval(monkeypatch):
    from hamir_ai.telegram_bot import _strategy_approved
    monkeypatch.delenv("TELEGRAM_STRATEGY_APPROVED", raising=False)
    assert _strategy_approved() is False
    monkeypatch.setenv("TELEGRAM_STRATEGY_APPROVED", "false")
    assert _strategy_approved() is False
    # Runtime flags cannot override a source-controlled hold after a failed validation audit.
    monkeypatch.setenv("TELEGRAM_STRATEGY_APPROVED", "true")
    assert _strategy_approved() is False


def test_publisher_never_scans_or_posts_without_strategy_approval(monkeypatch):
    import asyncio
    import hamir_ai.publisher as publisher

    async def forbidden_scan():
        raise AssertionError("locked publisher must not scan or send")

    monkeypatch.setattr(publisher, "_scan_market", forbidden_scan)
    monkeypatch.setenv("TELEGRAM_STRATEGY_APPROVED", "true")
    monkeypatch.setenv("TELEGRAM_GOLD_STRATEGY_APPROVED", "true")
    assert asyncio.run(publisher.publish_once()) == 0

def test_live_entry_rebases_levels_and_rejects_stale_prices():
    from hamir_ai.strategy import SignalCandidate
    from hamir_ai.telegram_bot import _rebase_candidate_to_orderbook

    long = SignalCandidate("LONG", 90, 100.0, 99.0, (102.0, 103.0, 104.0), "TEST", ())
    result = _rebase_candidate_to_orderbook(long, 100.05, 100.10)
    assert result is not None
    entry, stop, targets = result
    assert entry == 100.10
    assert stop == 99.0
    assert targets == (102.0, 103.0, 104.0)
    assert _rebase_candidate_to_orderbook(long, 100.8, 100.9) is None


def test_live_entry_uses_bid_for_short_and_preserves_ordering():
    from hamir_ai.strategy import SignalCandidate
    from hamir_ai.telegram_bot import _rebase_candidate_to_orderbook

    short = SignalCandidate("SHORT", 90, 100.0, 101.0, (98.0, 97.0, 96.0), "TEST", ())
    result = _rebase_candidate_to_orderbook(short, 99.90, 99.95)
    assert result is not None
    entry, stop, targets = result
    assert entry == 99.90
    assert stop > entry > targets[0] > targets[1] > targets[2]
    assert stop == 101.0
    assert targets == (98.0, 97.0, 96.0)


def test_live_entry_does_not_translate_structural_levels_and_rejects_bad_net_rr():
    from hamir_ai.strategy import SignalCandidate
    from hamir_ai.telegram_bot import _rebase_candidate_to_orderbook

    candidate = SignalCandidate("LONG", 90, 100.0, 99.0, (102.0, 103.0, 104.0), "TEST", ())
    result = _rebase_candidate_to_orderbook(candidate, 100.05, 100.10)
    assert result == (100.10, 99.0, (102.0, 103.0, 104.0))

    poor_reward = SignalCandidate("LONG", 90, 100.0, 99.0, (101.0, 102.0, 103.0), "TEST", ())
    assert _rebase_candidate_to_orderbook(poor_reward, 100.05, 100.10) is None


def test_best_orderbook_quotes_ignores_zero_quantity_levels():
    from hamir_ai.exchange.models import OrderBook
    from hamir_ai.scanner import best_executable_quotes

    book = OrderBook(
        bids=[[100.0, 0.0], [99.9, 2.0], [99.8, 5.0]],
        asks=[[99.8, 0.0], [100.1, 3.0], [100.2, 4.0]],
    )
    assert best_executable_quotes(book) == (99.9, 100.1)


def test_best_orderbook_quotes_fails_closed_for_empty_or_crossed_liquidity():
    from hamir_ai.exchange.models import OrderBook
    from hamir_ai.scanner import best_executable_quotes

    empty = OrderBook(bids=[[100.0, 0.0]], asks=[[101.0, 0.0]])
    crossed = OrderBook(bids=[[101.0, 2.0]], asks=[[100.0, 2.0]])
    assert best_executable_quotes(empty) == (None, None)
    assert best_executable_quotes(crossed) == (None, None)


def test_live_entry_rejects_quote_move_that_expands_risk_above_two_percent():
    from hamir_ai.strategy import SignalCandidate
    from hamir_ai.telegram_bot import _rebase_candidate_to_orderbook

    candidate = SignalCandidate(
        "LONG", 90, 100.0, 98.01, (104.0, 105.0, 106.0), "TEST", ()
    )
    # The quote moved by less than 0.20R, but the unchanged structural stop
    # now represents more than 2% of executable entry price.
    assert _rebase_candidate_to_orderbook(candidate, 100.30, 100.35) is None


def test_live_entry_includes_round_trip_costs_in_reward_and_risk():
    from hamir_ai.strategy import SignalCandidate
    from hamir_ai.telegram_bot import _rebase_candidate_to_orderbook

    # Gross RR is above 1.2, but after fees/slippage on both winning and
    # stopped outcomes the net RR falls below the required threshold.
    candidate = SignalCandidate(
        "LONG", 90, 100.0, 99.0, (101.55, 102.5, 103.5), "TEST", ()
    )
    assert _rebase_candidate_to_orderbook(candidate, 100.0, 100.05) is None


def test_signal_candle_label_is_defined_and_uses_utc_decision_boundary():
    from datetime import datetime, timezone
    from hamir_ai.telegram_bot import _signal_candle_label
    timestamp = int(datetime(2026, 12, 20, 16, 0, tzinfo=timezone.utc).timestamp())
    assert _signal_candle_label(timestamp) == "2026-12-20 16:00 UTC"


def test_live_rejection_accounting_keeps_15m_and_30m_causes():
    from hamir_ai.telegram_bot import _record_rejection_counts
    counts = {}
    _record_rejection_counts(counts, [
        "15M_NO_LIQUIDITY_SWEEP_IN_LOOKBACK",
        "30M_FVG_WITHOUT_CURRENT_MIDPOINT_REJECTION",
    ])
    assert counts == {
        "15M_NO_LIQUIDITY_SWEEP_IN_LOOKBACK": 1,
        "30M_FVG_WITHOUT_CURRENT_MIDPOINT_REJECTION": 1,
    }


def test_live_scan_rejects_stale_or_future_15m_decision_candles():
    from hamir_ai.telegram_bot import _decision_candle_is_fresh
    # Candle opened at 10:00 and closed at 10:15; a scan at 10:25 is fresh.
    candles = [type("CandleStub", (), {"timestamp": 10 * 3600})()]
    assert _decision_candle_is_fresh(candles, 10 * 3600 + 15 * 60 + 10 * 60)
    assert not _decision_candle_is_fresh(candles, 10 * 3600 + 15 * 60 + 20 * 60 + 1)
    assert not _decision_candle_is_fresh(candles, 10 * 3600 + 15 * 60 - 1)


def test_live_scan_freshness_boundary_is_exactly_20_minutes():
    from hamir_ai.telegram_bot import _decision_candle_is_fresh
    candles = [type("CandleStub", (), {"timestamp": 10 * 3600})()]
    assert _decision_candle_is_fresh(candles, 10 * 3600 + 15 * 60 + 20 * 60)
    assert not _decision_candle_is_fresh(candles, 10 * 3600 + 15 * 60 + 20 * 60 + 1)


def test_publisher_release_gates_are_independent_for_crypto_gold_and_super_risky():
    from hamir_ai.publisher import _approved_signals

    crypto = "BTCUSDT | LONG\nSetup: SWEEP_FVG\nEntry: 100"
    gold = "XAUUSDT | SHORT\nSetup: GOLD_15M_SWEEP_RECLAIM\nEntry: 2000"
    risky = "ETHUSDT | LONG\nSetup: M5_EMA200_SWEEP_RECLAIM\nEntry: 3000"
    signals = [crypto, gold, risky]

    assert _approved_signals(signals, crypto=False, gold=True, super_risky=False) == [gold]
    assert _approved_signals(signals, crypto=True, gold=False, super_risky=False) == [crypto]
    assert _approved_signals(signals, crypto=False, gold=False, super_risky=True) == [risky]
    assert _approved_signals(signals, crypto=False, gold=False, super_risky=False) == []




def test_telegram_bot_filters_crypto_and_gold_with_separate_release_gates(monkeypatch):
    from hamir_ai.telegram_bot import _channel_signal_approved

    crypto = "BTCUSDT | LONG\nSetup: SWEEP_FVG"
    gold = "XAUUSDT | SHORT\nSetup: GOLD_15M_SWEEP_RECLAIM"
    monkeypatch.setenv("TELEGRAM_STRATEGY_APPROVED", "false")
    monkeypatch.setenv("TELEGRAM_GOLD_STRATEGY_APPROVED", "true")
    assert _channel_signal_approved(crypto) is False
    # Runtime approval alone cannot promote the technically unvalidated gold engine.
    assert _channel_signal_approved(gold) is False


def test_super_risky_gate_does_not_enable_channel_publisher_alone(monkeypatch):
    from hamir_ai import telegram_bot

    monkeypatch.setattr(telegram_bot.settings, "telegram_publish_enabled", True)
    monkeypatch.setenv("TELEGRAM_STRATEGY_APPROVED", "false")
    monkeypatch.setenv("TELEGRAM_GOLD_STRATEGY_APPROVED", "false")
    monkeypatch.setenv("TELEGRAM_SUPER_RISKY_APPROVED", "true")
    assert telegram_bot._channel_publishing_enabled() is False




def test_source_release_policy_blocks_all_engines_even_when_runtime_flags_are_true(monkeypatch):
    from hamir_ai.release_policy import ENGINE_RELEASE_APPROVALS, engine_release_approved
    monkeypatch.setenv("TELEGRAM_STRATEGY_APPROVED", "true")
    monkeypatch.setenv("TELEGRAM_GOLD_STRATEGY_APPROVED", "true")
    monkeypatch.setenv("TELEGRAM_SUPER_RISKY_APPROVED", "true")
    assert ENGINE_RELEASE_APPROVALS == {"crypto": False, "gold": False, "super_risky": False}
    assert engine_release_approved("crypto") is False
    assert engine_release_approved("gold") is False
    assert engine_release_approved("super_risky") is False
    assert engine_release_approved("unknown") is False


def test_publisher_does_not_scan_when_only_runtime_approval_is_set(monkeypatch):
    import asyncio
    from hamir_ai import publisher
    monkeypatch.setattr(publisher.settings, "telegram_publish_enabled", True)
    monkeypatch.setenv("TELEGRAM_STRATEGY_APPROVED", "true")
    monkeypatch.setenv("TELEGRAM_GOLD_STRATEGY_APPROVED", "true")
    async def forbidden_scan(*args, **kwargs):
        raise AssertionError("source-controlled release hold must prevent scans")
    monkeypatch.setattr(publisher, "_scan_market", forbidden_scan)
    assert asyncio.run(publisher.publish_once()) == 0


def test_super_risky_signal_is_identified_and_keeps_structural_single_target_metadata():
    from hamir_ai.publisher import _format_signal_message, _signal_engine, _signal_event_details

    signal = (
        "BTCUSDT | LONG\n"
        "Entry (order book): 90000\n"
        "SL: 89500\n"
        "TP1/2/3: 91000 / 91000 / 91000\n"
        "Setup: M5_EMA200_SWEEP_RECLAIM | TF: 5m\n"
        "Signal candle: 2026-12-27 13:00 UTC\n"
        "Net RR after spread and costs: 1.25R\n"
    )
    assert _signal_engine(signal) == "super_risky"
    details = _signal_event_details(signal)
    assert details["timeframe"] == "5m"
    assert details["setup_type"] == "M5_EMA200_SWEEP_RECLAIM"
    assert details["tp1"] == details["tp2"] == details["tp3"] == 91000
    message = _format_signal_message(signal)
    assert "سوپرریسکی ۵ دقیقه‌ای" in message


def test_crypto_targets_are_structure_based_not_fixed_distance_bands():
    from hamir_ai.telegram_bot import _crypto_targets_within_bands

    # Valid structural targets may be much nearer/farther than legacy fixed bands.
    assert _crypto_targets_within_bands(100.0, "LONG", (100.8, 103.5, 108.0))
    assert _crypto_targets_within_bands(100.0, "SHORT", (99.2, 96.5, 92.0))
    assert not _crypto_targets_within_bands(100.0, "LONG", (99.8, 101.0, 102.0))
    assert not _crypto_targets_within_bands(100.0, "LONG", (101.0, 100.9, 102.0))



def test_channel_publisher_master_gate_includes_independently_approved_super_risky(monkeypatch):
    from hamir_ai import telegram_bot, release_policy

    monkeypatch.setattr(telegram_bot.settings, "telegram_publish_enabled", True)
    monkeypatch.setitem(release_policy.ENGINE_RELEASE_APPROVALS, "crypto", False)
    monkeypatch.setitem(release_policy.ENGINE_RELEASE_APPROVALS, "gold", False)
    monkeypatch.setitem(release_policy.ENGINE_RELEASE_APPROVALS, "super_risky", True)
    monkeypatch.setenv("TELEGRAM_STRATEGY_APPROVED", "false")
    monkeypatch.setenv("TELEGRAM_GOLD_STRATEGY_APPROVED", "false")
    monkeypatch.setenv("TELEGRAM_SUPER_RISKY_APPROVED", "true")

    assert telegram_bot._channel_publishing_enabled() is True
