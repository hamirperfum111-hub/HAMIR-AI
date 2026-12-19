from hamir_ai.publisher import signal_key


def test_signal_key_uses_symbol_direction_and_closed_bar_timestamp():
    signal = "NOTUSDT | LONG\nEntry: 0.0004\nSignal candle: 1800000000"
    assert signal_key(signal) == "NOTUSDT | LONG|Signal candle: 1800000000"


def test_persistent_publisher_requires_explicit_strategy_approval(monkeypatch):
    from hamir_ai.telegram_bot import _strategy_approved
    monkeypatch.delenv("TELEGRAM_STRATEGY_APPROVED", raising=False)
    assert _strategy_approved() is False
    monkeypatch.setenv("TELEGRAM_STRATEGY_APPROVED", "false")
    assert _strategy_approved() is False
    monkeypatch.setenv("TELEGRAM_STRATEGY_APPROVED", "true")
    assert _strategy_approved() is True


def test_publisher_never_scans_or_posts_without_strategy_approval(monkeypatch):
    import asyncio
    import hamir_ai.publisher as publisher

    async def forbidden_scan():
        raise AssertionError("locked publisher must not scan or send")

    monkeypatch.setattr(publisher, "_scan_market", forbidden_scan)
    monkeypatch.delenv("TELEGRAM_STRATEGY_APPROVED", raising=False)
    assert asyncio.run(publisher.publish_once()) == 0

def test_live_entry_rebases_levels_and_rejects_stale_prices():
    from hamir_ai.strategy import SignalCandidate
    from hamir_ai.telegram_bot import _rebase_candidate_to_orderbook

    long = SignalCandidate("LONG", 90, 100.0, 99.0, (101.5, 102.5, 103.5), "TEST", ())
    result = _rebase_candidate_to_orderbook(long, 100.05, 100.10)
    assert result is not None
    entry, stop, targets = result
    assert entry == 100.10
    assert stop == 99.0
    assert targets == (101.5, 102.5, 103.5)
    assert _rebase_candidate_to_orderbook(long, 100.8, 100.9) is None


def test_live_entry_uses_bid_for_short_and_preserves_ordering():
    from hamir_ai.strategy import SignalCandidate
    from hamir_ai.telegram_bot import _rebase_candidate_to_orderbook

    short = SignalCandidate("SHORT", 90, 100.0, 101.0, (98.5, 97.5, 96.5), "TEST", ())
    result = _rebase_candidate_to_orderbook(short, 99.90, 99.95)
    assert result is not None
    entry, stop, targets = result
    assert entry == 99.90
    assert stop > entry > targets[0] > targets[1] > targets[2]
    assert stop == 101.0
    assert targets == (98.5, 97.5, 96.5)


def test_live_entry_does_not_translate_structural_levels_and_rejects_bad_net_rr():
    from hamir_ai.strategy import SignalCandidate
    from hamir_ai.telegram_bot import _rebase_candidate_to_orderbook

    candidate = SignalCandidate("LONG", 90, 100.0, 99.0, (101.5, 102.5, 103.5), "TEST", ())
    result = _rebase_candidate_to_orderbook(candidate, 100.05, 100.10)
    assert result == (100.10, 99.0, (101.5, 102.5, 103.5))

    poor_reward = SignalCandidate("LONG", 90, 100.0, 99.0, (101.0, 102.0, 103.0), "TEST", ())
    assert _rebase_candidate_to_orderbook(poor_reward, 100.05, 100.10) is None
