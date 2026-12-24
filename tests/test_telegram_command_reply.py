import asyncio

import pytest

import hamir_ai.telegram_command_reply as reply


def test_scan_command_sends_private_scan_summary(monkeypatch):
    sent = []
    async def scan(selected_symbols=None, *, smart=False, engine=None):
        assert selected_symbols == ["BTCUSDT"]
        assert smart is True
        assert engine == "crypto"
        return [], "scan summary"
    async def send(chat_id, message):
        sent.append((chat_id, message))
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "777")
    monkeypatch.setenv("TELEGRAM_COMMAND", "scan")
    monkeypatch.setenv("TELEGRAM_SCAN_MODE", "smart")
    monkeypatch.setenv("TELEGRAM_SELECTED_SYMBOLS", '["BTCUSDT"]')
    monkeypatch.setattr(reply, "_scan_market", scan)
    monkeypatch.setattr(reply, "_send", send)

    asyncio.run(reply.main())

    assert sent == [("777", "scan summary")]


def test_report_command_sends_paper_ledger_report(monkeypatch):
    sent = []
    class FakeLedger:
        def __init__(self, path):
            assert path == "data/test-paper.sqlite3"
        def report(self):
            return {"open": 0}
    async def send(chat_id, message):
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
