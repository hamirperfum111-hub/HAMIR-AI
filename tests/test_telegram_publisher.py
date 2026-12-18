from hamir_ai.publisher import signal_key


def test_signal_key_uses_symbol_direction_and_closed_bar_timestamp():
    signal = "NOTUSDT | LONG\nEntry: 0.0004\nSignal candle: 1800000000"
    assert signal_key(signal) == "NOTUSDT | LONG|Signal candle: 1800000000"
