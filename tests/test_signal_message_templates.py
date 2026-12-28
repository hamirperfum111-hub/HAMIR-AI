from hamir_ai.publisher import _format_signal_message


def test_gold_signal_has_dedicated_layout_and_tehran_session():
    raw = (
        "XAUUSDT | LONG\n"
        "Entry (order book): 2650.5\n"
        "SL: 2644.0\n"
        "TP1/2/3: 2660 / 2670 / 2680\n"
        "Setup: LIQUIDITY_SWEEP | TF: 15m | Score: 88/100\n"
        "Gold session (Tehran): LONDON+NEW_YORK\n"
        "Signal candle: 123456"
    )
    message = _format_signal_message(raw)
    assert "سیگنال تخصصی طلا" in message
    assert "انس طلا (XAUUSDT)" in message
    assert "سشن بازار (تهران): LONDON+NEW_YORK" in message
    assert "2650.5" in message
    assert "سیگنال ارز دیجیتال" not in message


def test_crypto_signal_keeps_separate_crypto_template():
    raw = "BTCUSDT | SHORT\nEntry (order book): 90000\nSL: 91000"
    message = _format_signal_message(raw)
    assert "سیگنال ارز دیجیتال" in message
    assert "سیگنال تخصصی طلا" not in message



def test_gold_channel_template_includes_macro_context():
    from hamir_ai.telegram_bot import _format_channel_signal

    raw = (
        "XAUUSDT | SHORT\nEntry (order book): 3600\nSL: 3610\n"
        "TP1/2/3: 3585 / 3570 / 3550\n"
        "Setup: LIQUIDITY_SWEEP | TF: 15m | Score: 90/100\n"
        "Gold session (Tehran): LONDON+NEW_YORK\n"
        "Gold macro: SHORT | NEWS_AND_PRICE_CONFIRMED | CPI\n"
        "Signal candle: 1800000000"
    )
    message = _format_channel_signal(raw)
    assert "NEWS_AND_PRICE_CONFIRMED" in message
    assert "CPI" in message



def test_signal_candidate_message_does_not_present_static_score_as_signal_quality():
    from hamir_ai.telegram_bot import _format_channel_signal

    raw = (
        "BTCUSDT | LONG\n"
        "Entry (order book): 100\nSL: 99\n"
        "TP1/2/3: 102 / 103 / 104\n"
        "Setup: LIQUIDITY_SWEEP | TF: 15m\n"
        "Signal candle: 1800000000"
    )
    message = _format_channel_signal(raw)
    assert "Score:" not in message


def test_final_crypto_targets_follow_structure_and_only_require_directional_order():
    from hamir_ai.telegram_bot import _crypto_targets_within_bands

    assert _crypto_targets_within_bands(100.0, "LONG", (100.3, 100.7, 101.2))
    assert _crypto_targets_within_bands(100.0, "SHORT", (99.7, 99.3, 98.8))
    assert not _crypto_targets_within_bands(100.0, "LONG", (99.7, 100.7, 101.2))
    assert not _crypto_targets_within_bands(100.0, "LONG", (100.7, 100.3, 101.2))
    assert not _crypto_targets_within_bands(100.0, "SHORT", (99.7, 99.8, 98.8))

def test_channel_crypto_signal_includes_compact_strategy_label():
    from hamir_ai.telegram_bot import _format_channel_signal

    raw = (
        "BTCUSDT | LONG\\n"
        "Entry (order book): 100\\nSL: 99\\n"
        "TP1/2/3: 102 / 103 / 104\\n"
        "Setup: LIQUIDITY_SWEEP_DISPLACEMENT_FVG_RETEST | TF: 15m\\n"
        "Signal candle: 1800000000"
    )
    message = _format_channel_signal(raw)
    assert "Strategy: کت جادویی" in message
    assert "Strategy: کت جادویی\\nSetup:" in message


def test_channel_sp2l_signal_is_labeled_sp2l():
    from hamir_ai.telegram_bot import _format_channel_signal

    raw = (
        "ETHUSDT | SHORT\\nEntry (order book): 100\\nSL: 101\\n"
        "TP1/2/3: 98 / 97 / 96\\n"
        "Setup: SP2L_SPIKE_PULLBACK_SECOND_LEG_15M\\n"
        "Signal candle: 1800000000"
    )
    assert "Strategy: SP2L" in _format_channel_signal(raw)
