from datetime import datetime, timezone

from hamir_ai.gold_context import session_context


def test_session_context_converts_to_tehran_and_handles_winter_dst():
    # 2026-12-19 08:00 UTC => 11:30 Tehran, 09:00 London, 03:00 New York.
    ts = datetime(2026, 12, 19, 8, 0, tzinfo=timezone.utc).timestamp()
    result = session_context(ts)
    assert result["tehran_time"] == "2026-12-19 11:30:00"
    assert result["london_time"] == "08:00"
    assert result["new_york_time"] == "03:00"
    assert "LONDON" in result["active_sessions"]


def test_session_context_handles_summer_dst_independently():
    # 2026-07-20 07:00 UTC => 10:30 Tehran, 08:00 London, 03:00 New York.
    ts = datetime(2026, 7, 20, 7, 0, tzinfo=timezone.utc).timestamp()
    result = session_context(ts)
    assert result["tehran_time"] == "2026-07-20 10:30:00"
    assert result["london_time"] == "08:00"
    assert result["new_york_time"] == "03:00"
    assert "LONDON" in result["active_sessions"]


def test_london_new_york_overlap_is_detected():
    ts = datetime(2026, 12, 19, 14, 0, tzinfo=timezone.utc).timestamp()
    result = session_context(ts)
    assert result["overlap"] == "LONDON_NEW_YORK"
