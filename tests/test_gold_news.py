from hamir_ai.gold_news import MacroEvent, NewsRiskState, assess_gold_news_risk


def event(at, *, verified=True):
    return MacroEvent("US-CPI-1", "US CPI", at, "HIGH", verified, "BLS")


def test_stale_calendar_fails_closed():
    result = assess_gold_news_risk(10_000, [event(10_500)],
                                   calendar_updated_at_utc=1_000, max_calendar_age_seconds=6_000)
    assert result.state == NewsRiskState.DATA_UNAVAILABLE
    assert result.price_confirmation_required


def test_pre_event_window_blocks_new_entries():
    result = assess_gold_news_risk(10_000, [event(10_900)],
                                   calendar_updated_at_utc=9_900)
    assert result.state == NewsRiskState.PRE_EVENT
    assert result.event_name == "US CPI"


def test_release_shock_and_price_discovery_are_distinct():
    release = assess_gold_news_risk(10_120, [event(10_000)],
                                    calendar_updated_at_utc=10_100)
    discovery = assess_gold_news_risk(10_600, [event(10_000)],
                                      calendar_updated_at_utc=10_500)
    assert release.state == NewsRiskState.RELEASE_SHOCK
    assert discovery.state == NewsRiskState.PRICE_DISCOVERY
    assert discovery.price_confirmation_required


def test_unverified_headline_does_not_change_risk_state():
    result = assess_gold_news_risk(10_000, [event(10_100, verified=False)],
                                   calendar_updated_at_utc=9_900)
    assert result.state == NewsRiskState.NORMAL


def test_future_dated_calendar_fails_closed():
    result = assess_gold_news_risk(10_000, [], calendar_updated_at_utc=10_001)
    assert result.state == NewsRiskState.DATA_UNAVAILABLE
