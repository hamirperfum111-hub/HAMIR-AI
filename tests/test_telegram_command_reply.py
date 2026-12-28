import asyncio

import pytest

import hamir_ai.telegram_command_reply as reply


def test_scan_command_sends_private_scan_summary(monkeypatch):
    sent = []
    async def scan(selected_symbols=None, *, smart=False, engine=None, discovery_only=False, include_unapproved=False):
        assert selected_symbols == ["BTCUSDT"]
        assert smart is True
        assert engine == "crypto"
        assert discovery_only is False
        assert include_unapproved is True
        return [], "scan summary"
    async def send(chat_id, message, **kwargs):
        sent.append((chat_id, message))
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "777")
    monkeypatch.setenv("TELEGRAM_COMMAND", "scan")
    monkeypatch.setenv("TELEGRAM_SCAN_MODE", "smart")
    monkeypatch.setenv("TELEGRAM_SELECTED_SYMBOLS", '["BTCUSDT"]')
    monkeypatch.setattr(reply, "_scan_market", scan)
    monkeypatch.setattr(reply, "_send", send)

    asyncio.run(reply.main())

    assert len(sent) == 1
    assert sent[0][0] == "777"
    assert "📡 نتیجه نهایی اسکن Hamir Sniper" in sent[0][1]
    assert "قابل انتشار: 0 | نامزد آزمایشی: 0" in sent[0][1]
    assert "scan summary" in sent[0][1]


def test_report_command_sends_paper_ledger_report(monkeypatch):
    sent = []
    class FakeLedger:
        def __init__(self, path):
            assert path == "data/test-paper.sqlite3"
        def report(self):
            return {"open": 0}
    async def send(chat_id, message, **kwargs):
        sent.append((chat_id, message))
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "777")
    monkeypatch.setenv("TELEGRAM_COMMAND", "report")
    monkeypatch.setenv("HAMIR_PAPER_DB_PATH", "data/test-paper.sqlite3")
    monkeypatch.setattr(reply, "PaperLedger", FakeLedger)
    monkeypatch.setattr(reply, "_paper_report_text", lambda report: "paper report")
    monkeypatch.setattr(reply, "_send", send)

    asyncio.run(reply.main())

    assert sent == [("777", "paper report")]


def test_command_reply_rejects_missing_chat_or_unknown_command(monkeypatch):
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.setenv("TELEGRAM_COMMAND", "publish")
    with pytest.raises(ValueError):
        asyncio.run(reply.main())


def test_panel_scan_runs_without_telegram_chat_id(monkeypatch):
    sent = []
    async def scan(selected_symbols=None, *, smart=False, engine=None, discovery_only=False, include_unapproved=False):
        assert selected_symbols == ["BTCUSDT"]
        assert smart is True
        assert engine == "crypto"
        assert discovery_only is False
        assert include_unapproved is True
        return [], "panel scan summary"
    async def send(chat_id, message, **kwargs):
        sent.append((chat_id, message, kwargs))
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.setenv("TELEGRAM_PANEL_REQUEST_ID", "00000000-0000-4000-8000-000000000001")
    monkeypatch.setenv("TELEGRAM_COMMAND", "scan")
    monkeypatch.setenv("TELEGRAM_SCAN_MODE", "smart")
    monkeypatch.setenv("TELEGRAM_SELECTED_SYMBOLS", '["BTCUSDT"]')
    monkeypatch.setattr(reply, "_scan_market", scan)
    monkeypatch.setattr(reply, "_send", send)

    asyncio.run(reply.main())

    assert len(sent) == 1
    assert sent[0][0] == ""
    assert "قابل انتشار: 0 | نامزد آزمایشی: 0" in sent[0][1]
    assert sent[0][2]["signals"] == []


def test_discovery_command_returns_candidate_ranking_without_running_signal_engine(monkeypatch):
    sent = []
    async def scan(selected_symbols=None, *, smart=False, engine=None, discovery_only=False, include_unapproved=False):
        assert selected_symbols is None
        assert smart is True
        assert engine == "crypto"
        assert discovery_only is True
        assert include_unapproved is False
        return [], "discovery ranking"
    async def send(chat_id, message, **kwargs):
        sent.append((chat_id, message, kwargs))
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.setenv("TELEGRAM_PANEL_REQUEST_ID", "00000000-0000-4000-8000-000000000002")
    monkeypatch.setenv("TELEGRAM_COMMAND", "discover")
    monkeypatch.setenv("TELEGRAM_SCAN_MODE", "smart")
    monkeypatch.setenv("TELEGRAM_SELECTED_SYMBOLS", "[]")
    monkeypatch.setattr(reply, "_scan_market", scan)
    monkeypatch.setattr(reply, "_send", send)

    asyncio.run(reply.main())

    assert len(sent) == 1
    assert "کشف بازار" in sent[0][1]
    assert "discovery ranking" in sent[0][1]
    assert sent[0][2]["signals"] == []
