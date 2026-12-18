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
