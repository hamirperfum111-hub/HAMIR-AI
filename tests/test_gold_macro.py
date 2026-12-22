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


def test_parse_bls_official_ics_schedule():
    from hamir_ai.gold_macro import _parse_bls_ics
    payload = """BEGIN:VCALENDAR
BEGIN:VEVENT
DTSTART;TZID=America/New_York:20261210T083000
SUMMARY:Consumer Price Index for November 2026
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=America/New_York:20261204T083000
SUMMARY:Employment Situation for November 2026
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=America/New_York:20261201T100000
SUMMARY:Job Openings and Labor Turnover Survey
END:VEVENT
END:VCALENDAR"""
    events = _parse_bls_ics(payload)
    assert len(events) == 2
    assert {e["Category"] for e in events} == {"CPI Inflation", "Nonfarm Payrolls"}
    assert all(e["CalendarMode"] == "OFFICIAL_SCHEDULE_ONLY" for e in events)


def test_parse_bea_official_schedule_for_pce_and_gdp():
    from hamir_ai.gold_macro import _parse_bea_schedule
    payload = """<table>
      <tr><td>December 23 8:30 AM</td><td>News</td><td>GDP (Third Estimate), 3rd Quarter 2026</td></tr>
      <tr><td>December 23 8:30 AM</td><td>News</td><td>Personal Income and Outlays, November 2026</td></tr>
      <tr><td>December 18 10:00 AM</td><td>Data</td><td>Experimental Consumer Spending</td></tr>
    </table>"""
    events = _parse_bea_schedule(payload, 2026)
    assert len(events) == 2
    assert {e["Category"] for e in events} == {"GDP", "PCE Inflation"}


def test_parse_fomc_meeting_statement_at_second_day_2pm_eastern():
    from hamir_ai.gold_macro import _parse_fomc_calendar
    payload = """<h2>2026 FOMC Meetings</h2>
      <p>January 27-28 Statement</p><p>March 17-18* Statement</p>
      <h2>2025 FOMC Meetings</h2><p>January 28-29 Statement</p>"""
    events = _parse_fomc_calendar(payload, {2026})
    assert len(events) == 2
    assert events[0]["Category"] == "Federal Funds Rate"
    assert events[0]["Date"].startswith("2026-01-28T19:00:00+00:00")


def test_official_calendar_fallback_used_without_trading_economics_key(monkeypatch):
    import asyncio
    import hamir_ai.gold_macro as gold_macro
    expected = [{"Country":"United States","Importance":"3","Event":"CPI","Date":"2026-12-10T13:30:00+00:00"}]
    async def fake_fallback(now=None):
        return expected
    monkeypatch.delenv("TRADING_ECONOMICS_API_KEY", raising=False)
    monkeypatch.setattr(gold_macro, "_fetch_official_calendar", fake_fallback)
    assert asyncio.run(gold_macro.fetch_gold_calendar(datetime(2026,12,10,13,0,tzinfo=timezone.utc))) == expected


def test_official_schedule_event_after_initial_wait_allows_technical_only_assessment():
    event_time = datetime(2026,12,19,13,30,tzinfo=timezone.utc)
    event = {"Country":"United States","Importance":"3","Category":"CPI Inflation",
             "Event":"Consumer Price Index","Date":event_time.isoformat(),
             "Actual":None,"Forecast":None,"CalendarMode":"OFFICIAL_SCHEDULE_ONLY"}
    result = assess_gold_macro([event], [], [], datetime(2026,12,19,14,30,tzinfo=timezone.utc))
    assert result.status == "NO_MEASURABLE_SURPRISE"
    assert result.bias == "NEUTRAL"


def test_fomc_official_schedule_keeps_sixty_minute_post_release_blackout():
    now = datetime(2026, 12, 19, 14, 30, tzinfo=timezone.utc)
    event = {
        "Country": "United States", "Importance": "3",
        "Category": "Federal Funds Rate", "Event": "FOMC policy statement",
        "Date": datetime(2026, 12, 19, 14, 0, tzinfo=timezone.utc).isoformat(),
        "Actual": None, "Forecast": None, "CalendarMode": "OFFICIAL_SCHEDULE_ONLY",
        "PostReleaseBlackoutMinutes": 60,
    }
    result = assess_gold_macro([event], [], [], now)
    assert result.status == "POST_RELEASE_WAIT"
