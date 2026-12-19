from datetime import datetime, timezone

from hamir_ai.exchange.models import Candle
from hamir_ai.gold_macro import assess_gold_macro, _event_bias, _event_time


def bars(rows, step, start=1_800_000_000):
    return [Candle(timestamp=start + i * step, open=o, high=h, low=l, close=c, volume=100)
            for i, (o, h, l, c) in enumerate(rows)]


def test_parse_trading_economics_calendar_timestamp():
    assert _event_time("12/19/2026 1:30:00 PM").tzinfo == timezone.utc


def test_hot_cpi_surprise_is_gold_bearish_hypothesis():
    event = {"Country":"United States","Importance":3,"Category":"CPI","Event":"CPI YoY",
             "Actual":"3.5%","Forecast":"3.2%","Date":"2026-12-19T13:30:00Z"}
    assert _event_bias(event)[0] == "SHORT"


def test_higher_unemployment_surprise_is_gold_bullish_hypothesis():
    event = {"Country":"United States","Importance":3,"Event":"Unemployment Rate",
             "Actual":"4.5%","Forecast":"4.2%"}
    assert _event_bias(event)[0] == "LONG"


def test_upcoming_high_impact_release_blocks_new_gold_entries():
    event = {"Country":"United States","Importance":3,"Event":"CPI","Date":"2026-12-19T14:05:00Z"}
    result = assess_gold_macro([event], [], [], datetime(2026,12,19,14,0,tzinfo=timezone.utc))
    assert result.status == "NEWS_BLACKOUT"
    assert result.bias == "NEUTRAL"


def test_missing_calendar_data_fails_neutral():
    result = assess_gold_macro([], [], [], datetime(2026,12,19,14,0,tzinfo=timezone.utc))
    assert result.status == "NO_FRESH_HIGH_IMPACT_RELEASE"
    assert result.bias == "NEUTRAL"


def test_hot_cpi_without_price_confirmation_does_not_create_direction():
    event = {"Country":"United States","Importance":3,"Category":"CPI","Event":"CPI YoY",
             "Actual":"3.5%","Forecast":"3.2%","Date":"2026-12-19T13:30:00Z"}
    event_time = datetime(2026,12,19,13,30,tzinfo=timezone.utc)
    rows15=[(100,100.2,99.8,100.0) for _ in range(30)]
    rows1h=[(100,100.3,99.7,100.0) for _ in range(220)]
    result=assess_gold_macro([event],
                             bars(rows15,900,int(event_time.timestamp())-28*900),
                             bars(rows1h,3600,int(event_time.timestamp())-220*3600),
                             datetime(2026,12,19,14,15,tzinfo=timezone.utc))
    assert result.status == "NEWS_NOT_PRICE_CONFIRMED"
    assert result.bias == "NEUTRAL"



def test_gold_macro_bias_requires_and_accepts_aligned_post_news_price_and_hourly_trend():
    from datetime import timedelta

    event_time = datetime.fromtimestamp(1_800_000_000, tz=timezone.utc)
    event = {"Country":"United States","Importance":3,"Event":"Unemployment Rate",
             "Actual":"4.5%","Forecast":"4.2%",
             "Date":event_time.isoformat().replace("+00:00","Z")}
    rows15 = [(110,110.2,109.8,110) for _ in range(12)]
    rows15 += [(110,111.0,109.9,110.8),(110.8,111.8,110.7,111.6)]
    rows1h = [(100+i*0.05,100.1+i*0.05,99.9+i*0.05,100+i*0.05) for i in range(220)]
    result = assess_gold_macro([event], bars(rows15,900,int(event_time.timestamp())-12*900),
                               bars(rows1h,3600,int(event_time.timestamp())-220*3600),
                               event_time + timedelta(minutes=45))
    assert result.status == "NEWS_AND_PRICE_CONFIRMED"
    assert result.bias == "LONG"



def test_recently_released_high_impact_event_has_post_release_wait_window():
    event_time = datetime(2026, 12, 19, 13, 30, tzinfo=timezone.utc)
    event = {"Country":"United States","Importance":3,"Event":"CPI",
             "Date":event_time.isoformat().replace("+00:00","Z")}
    result = assess_gold_macro(
        [event], [], [], event_time.replace(minute=35)
    )
    assert result.status == "POST_RELEASE_WAIT"
    assert result.bias == "NEUTRAL"


def test_macro_trend_uses_latest_fully_closed_hourly_candle_only():
    from datetime import timedelta

    event_time = datetime.fromtimestamp(1_800_000_000, tz=timezone.utc)
    event = {"Country":"United States","Importance":3,"Event":"Unemployment Rate",
             "Actual":"4.5%","Forecast":"4.2%",
             "Date":event_time.isoformat().replace("+00:00","Z")}
    rows15 = [(110,110.2,109.8,110) for _ in range(12)]
    rows15 += [(110,111.0,109.9,110.8),(110.8,111.8,110.7,111.6)]
    rows1h = [(100+i*0.05,100.1+i*0.05,99.9+i*0.05,100+i*0.05) for i in range(220)]
    hourly = bars(rows1h,3600,int(event_time.timestamp())-220*3600)
    # This bar is still open at event_time + 45m and must not affect the trend.
    hourly.append(Candle(timestamp=int(event_time.timestamp()), open=110,
                         high=111, low=0.5, close=1, volume=100))
    result = assess_gold_macro(
        [event], bars(rows15,900,int(event_time.timestamp())-12*900),
        hourly, event_time + timedelta(minutes=45)
    )
    assert result.status == "NEWS_AND_PRICE_CONFIRMED"
    assert result.bias == "LONG"
