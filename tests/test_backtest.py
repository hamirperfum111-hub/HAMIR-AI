import pytest
from hamir_ai.backtest import metrics, simulate_symbol
from hamir_ai.exchange.models import Candle


def series(count=260, step=900, drift=0.15, base=100):
    result=[]
    for i in range(count):
        close=base+i*drift
        result.append(Candle(timestamp=1_700_000_000+i*step,open=close-0.02,high=close+0.2,low=close-0.2,close=close,volume=100))
    return result


def test_metrics_empty_is_not_zero_win_rate():
    result=metrics([])
    assert result["trades"] == 0
    assert "not estimable" in result["message"]


def test_backtest_rejects_negative_costs():
    with pytest.raises(ValueError):
        simulate_symbol("X",series(),series(step=1800),series(step=3600),fee_bps=-1)


def test_backtest_trade_model_uses_non_overlapping_historical_inputs():
    # Flat/steady data should not create a false signal merely because indicators exist.
    flat=[]
    for i in range(260):
        flat.append(Candle(timestamp=1_700_000_000+i*900,open=100,high=100.1,low=99.9,close=100,volume=100))
    h30=[c.model_copy(update={"timestamp":1_700_000_000+i*1800}) for i,c in enumerate(flat)]
    h60=[c.model_copy(update={"timestamp":1_700_000_000+i*3600}) for i,c in enumerate(flat)]
    assert simulate_symbol("FLAT",flat,h30,h60) == []
