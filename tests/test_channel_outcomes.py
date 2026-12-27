from hamir_ai.channel_outcomes import _format_outcome


def test_channel_outcome_message_reports_tp_and_net_result():
    message = _format_outcome({
        "signal_id": "BTCUSDT:LONG:1800000000",
        "symbol": "BTCUSDT",
        "side": "LONG",
        "status": "TP",
        "exit_price": 102.0,
        "net_return_pct": 1.82,
    })
    assert "BTCUSDT · LONG" in message
    assert "تارگت اول فعال شد" in message
    assert "+1.820%" in message
    assert "BTCUSDT:LONG:1800000000" in message


def test_channel_outcome_message_reports_time_exit_without_inventing_pnl():
    message = _format_outcome({
        "symbol": "ETHUSDT",
        "side": "SHORT",
        "status": "TIME",
        "exit_price": None,
        "net_return_pct": None,
    })
    assert "خروج زمانی" in message
    assert "نامشخص" in message
