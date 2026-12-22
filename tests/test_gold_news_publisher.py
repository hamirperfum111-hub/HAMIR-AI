from datetime import datetime, timezone

from hamir_ai.gold_news_publisher import _format_event, _gold_relevant, _parse_utc


def test_gold_relevance_keeps_high_impact_macro_events_and_ignores_noise():
    assert _gold_relevant({"Country": "United States", "Event": "CPI"})
    assert _gold_relevant({"Country": "United Kingdom", "Event": "Bank of England Interest Rate Decision"})
    assert not _gold_relevant({"Country": "United States", "Event": "Used Car Sales"})
    assert not _gold_relevant({"Country": "Brazil", "Event": "CPI"})


def test_calendar_naive_timestamp_is_interpreted_as_utc():
    result = _parse_utc("2026-12-19T13:30:00")
    assert result == datetime(2026, 12, 19, 13, 30, tzinfo=timezone.utc)


def test_upcoming_news_message_uses_tehran_time_and_no_trade_direction():
    event = {
        "Event": "CPI",
        "Country": "United States",
        "Importance": 3,
        "Source": "Bureau of Labor Statistics",
        "SourceURL": "https://www.bls.gov/",
    }
    message = _format_event(event, "UPCOMING", datetime(2026, 12, 19, 13, 30, tzinfo=timezone.utc))
    assert "زمان ایران: 2026-12-19 17:00" in message
    assert "سیگنال خرید یا فروش نیست" in message
    assert "https://www.bls.gov/" in message


def test_released_news_message_shows_actual_consensus_and_previous():
    event = {
        "Event": "Nonfarm Payrolls",
        "Country": "United States",
        "Importance": 3,
        "Actual": "180K",
        "Forecast": "150K",
        "Previous": "140K",
        "Source": "BLS",
    }
    message = _format_event(event, "RELEASED", datetime(2026, 12, 19, 13, 30, tzinfo=timezone.utc))
    assert "واقعی: 180K" in message
    assert "پیش‌بینی: 150K" in message
    assert "قبلی: 140K" in message



def test_official_rss_parser_filters_irrelevant_and_old_items():
    from datetime import datetime, timezone
    from hamir_ai.gold_news_publisher import _rss_items

    now = datetime(2026, 12, 19, 14, 0, tzinfo=timezone.utc)
    xml = """<?xml version="1.0"?>
    <rss version="2.0"><channel>
      <item><title>Consumer Price Index rises</title><link>https://www.bls.gov/news</link>
        <guid>cpi-1</guid><pubDate>Fri, 19 Dec 2026 13:30:00 GMT</pubDate>
        <description>Official CPI release</description></item>
      <item><title>College enrollment report</title><link>https://www.bls.gov/college</link>
        <guid>other-1</guid><pubDate>Fri, 19 Dec 2026 13:35:00 GMT</pubDate></item>
      <item><title>Employment Situation</title><link>https://www.bls.gov/jobs</link>
        <guid>old-1</guid><pubDate>Mon, 01 Dec 2026 13:30:00 GMT</pubDate></item>
    </channel></rss>"""
    items = _rss_items(xml, "BLS", ("consumer price", "employment situation"), now)
    assert len(items) == 1
    assert items[0]["id"] == "cpi-1"
    assert items[0]["title"] == "Consumer Price Index rises"



def test_calendar_us_datetime_string_parses_as_utc():
    from datetime import datetime, timezone
    from hamir_ai.gold_news_publisher import _parse_utc

    assert _parse_utc("12/19/2026 1:30:00 PM") == datetime(2026, 12, 19, 13, 30, tzinfo=timezone.utc)


def test_first_enablement_limits_rss_burst_to_newest_four_items():
    from datetime import timedelta
    from hamir_ai.gold_news_publisher import _limit_rss_notifications

    now = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
    items = [
        {"id": str(i), "published": now - timedelta(minutes=i)}
        for i in range(10)
    ]
    selected = _limit_rss_notifications(items)
    assert len(selected) == 4
    assert {item["id"] for item in selected} == {"0", "1", "2", "3"}


def test_official_news_feeds_include_bea_gdp_and_pce_rss():
    from hamir_ai.gold_news_publisher import OFFICIAL_FEEDS
    bea = next(feed for feed in OFFICIAL_FEEDS if feed[0] == "Bureau of Economic Analysis")
    assert bea[1] == "https://apps.bea.gov/rss/rss.xml"
    assert "gdp" in bea[2]
    assert "personal income and outlays" in bea[2]
