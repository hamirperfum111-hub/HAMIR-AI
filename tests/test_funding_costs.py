import pytest

from hamir_ai.funding_costs import (
    funding_cost_pct,
    funding_coverage_complete,
    normalize_funding_records,
)


def _rows(*times, rate="0.0001", mark="100", interval=8):
    return [
        {
            "calcTime": f"2026-12-23T{hour:02d}:00:00Z",
            "lastFundingRate": rate,
            "markPrice": mark,
            "fundingIntervalHours": interval,
        }
        for hour in times
    ]


def test_normalize_funding_records_sorts_and_deduplicates():
    rows = _rows(16, 0)
    records = normalize_funding_records(rows + [rows[0]])
    assert [record.timestamp for record in records] == sorted(
        record.timestamp for record in records
    )
    assert len(records) == 2


def test_normalize_funding_records_rejects_conflicting_duplicate():
    rows = _rows(0)
    conflict = dict(rows[0], lastFundingRate="0.0002")
    with pytest.raises(ValueError, match="conflicting"):
        normalize_funding_records(rows + [conflict])


@pytest.mark.parametrize(
    ("side", "rate", "expected"),
    [
        ("LONG", "0.0001", 0.01),
        ("SHORT", "0.0001", -0.01),
        ("LONG", "-0.0001", -0.01),
        ("SHORT", "-0.0001", 0.01),
    ],
)
def test_funding_cost_sign_matches_exchange_payment_direction(side, rate, expected):
    records = normalize_funding_records(_rows(8, rate=rate))
    cost, count = funding_cost_pct(records, side, 100, records[0].timestamp - 1, records[0].timestamp)
    assert cost == expected
    assert count == 1


def test_funding_cost_scales_by_mark_to_entry_and_uses_open_closed_interval():
    records = normalize_funding_records(_rows(0, 8, mark="110"))
    cost, count = funding_cost_pct(
        records, "LONG", 100, records[0].timestamp, records[1].timestamp
    )
    assert cost == 0.011
    assert count == 1


def test_funding_coverage_detects_missing_settlement_only_when_trade_crosses_it():
    records = normalize_funding_records(_rows(0, 16))
    assert funding_coverage_complete(records, records[0].timestamp + 3600, records[0].timestamp + 7 * 3600)
    assert not funding_coverage_complete(records, records[0].timestamp + 3600, records[0].timestamp + 9 * 3600)
    assert funding_coverage_complete(records, records[0].timestamp + 9 * 3600, records[0].timestamp + 15 * 3600)


def test_funding_coverage_rejects_uncovered_boundaries_and_empty_history():
    records = normalize_funding_records(_rows(8, 16))
    assert not funding_coverage_complete([], 0, 1)
    assert not funding_coverage_complete(records, records[0].timestamp - 9 * 3600, records[0].timestamp)
    assert not funding_coverage_complete(records, records[-1].timestamp, records[-1].timestamp + 9 * 3600)


def test_funding_coverage_accepts_regular_interval_change():
    rows = _rows(0, 8, interval=8) + _rows(12, 16, interval=4)
    records = normalize_funding_records(rows)
    assert funding_coverage_complete(records, records[0].timestamp + 3600, records[-1].timestamp - 3600)
