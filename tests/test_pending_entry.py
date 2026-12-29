from hamir_ai.pending_entry import (
    CandleRange,
    PendingEntry,
    advance_pending_entry,
    confirm_pending_fill,
)


def short_order(**overrides):
    values = dict(
        symbol="BTCUSDT", side="SHORT", entry=15.0, stop=16.0,
        targets=(14.0, 13.0, 12.0), setup_type="RTM_SUPPLY_RETURN",
        timeframe="15m", issued_at=100, expires_at=1000,
    )
    values.update(overrides)
    return PendingEntry(**values)


def test_future_limit_waits_without_touch():
    order = short_order()
    updated = advance_pending_entry(
        order, CandleRange(200, 10.0, 12.0, 9.0, 11.0), now=260
    )
    assert updated.status == "WAITING"


def test_short_limit_touch_is_not_counted_as_fill():
    order = short_order()
    updated = advance_pending_entry(
        order, CandleRange(200, 14.0, 15.1, 13.8, 14.8), now=260
    )
    assert updated.status == "TOUCHED_UNCONFIRMED"
    assert updated.fill_price is None


def test_short_limit_fill_requires_fresh_executable_quote():
    touched = advance_pending_entry(
        short_order(), CandleRange(200, 14.0, 15.1, 13.8, 14.8), now=260
    )
    filled = confirm_pending_fill(
        touched, bid=15.02, ask=15.04, quote_timestamp=258, now=260
    )
    assert filled.status == "FILLED_SIMULATED"
    assert filled.fill_price == 15.02


def test_stale_quote_does_not_confirm_fill():
    touched = advance_pending_entry(
        short_order(), CandleRange(200, 14.0, 15.1, 13.8, 14.8), now=260
    )
    updated = confirm_pending_fill(
        touched, bid=15.02, ask=15.04, quote_timestamp=200, now=260
    )
    assert updated.status == "CANCELLED_INVALIDATION"
    assert updated.reason == "STALE_EXECUTABLE_QUOTE"


def test_gap_through_entry_and_stop_is_ambiguous_and_not_filled():
    updated = advance_pending_entry(
        short_order(), CandleRange(200, 16.1, 16.3, 15.7, 16.2), now=260
    )
    assert updated.status == "CANCELLED_INVALIDATION"
    assert updated.reason == "ENTRY_STOP_ORDER_AMBIGUOUS_WITHIN_BAR"


def test_same_bar_entry_and_stop_is_ambiguous_and_not_filled():
    updated = advance_pending_entry(
        short_order(), CandleRange(200, 14.8, 16.1, 14.5, 15.5), now=260
    )
    assert updated.status == "CANCELLED_INVALIDATION"
    assert updated.reason == "ENTRY_STOP_ORDER_AMBIGUOUS_WITHIN_BAR"


def test_expired_limit_is_not_kept_open():
    updated = advance_pending_entry(
        short_order(), CandleRange(200, 10.0, 12.0, 9.0, 11.0), now=1000
    )
    assert updated.status == "EXPIRED"


def test_long_limit_is_filled_only_if_ask_is_at_or_below_limit():
    order = PendingEntry(
        symbol="ETHUSDT", side="LONG", entry=10.0, stop=9.0,
        targets=(11.0, 12.0, 13.0), setup_type="RTM_DEMAND_RETURN",
        timeframe="30m", issued_at=100, expires_at=1000,
    )
    touched = advance_pending_entry(
        order, CandleRange(200, 10.5, 10.7, 9.9, 10.2), now=260
    )
    assert touched.status == "TOUCHED_UNCONFIRMED"
    filled = confirm_pending_fill(
        touched, bid=9.97, ask=9.975, quote_timestamp=258, now=260
    )
    assert filled.status == "FILLED_SIMULATED"
    assert filled.fill_price == 9.975
