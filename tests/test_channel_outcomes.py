from hamir_ai.channel_outcomes import _format_outcome


def test_channel_outcome_message_reports_tp_and_net_result():
    message = _format_outcome({
        "signal_id": "BTCUSDT:LONG:1800000000",
        "symbol": "BTCUSDT",
        "side": "LONG",
        "status": "TP",
        "target_stage": 1,
        "exit_price": 101.0,
        "net_return_pct": 1.82,
    })
    assert "BTCUSDT · LONG" in message
    assert "تارگت 1 ثبت شد" in message
    assert "+1.820%" in message
    assert "BTCUSDT:LONG:1800000000" in message


def test_channel_outcome_message_reports_the_last_achieved_target():
    message = _format_outcome({
        "symbol": "ETHUSDT",
        "side": "SHORT",
        "status": "TP",
        "target_stage": 2,
        "exit_price": 98.0,
        "net_return_pct": 1.8,
    })
    assert "تارگت 2 ثبت شد" in message
    assert "خروج زمانی" not in message
    assert "+1.800%" in message
