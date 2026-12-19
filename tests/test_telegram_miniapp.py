from __future__ import annotations

import asyncio
from types import SimpleNamespace

from telegram import ReplyKeyboardMarkup

from hamir_ai import telegram_bot


class FakeMessage:
    def __init__(self):
        self.calls = []

    async def reply_text(self, text, reply_markup=None):
        self.calls.append({"text": text, "reply_markup": reply_markup})


def test_start_uses_reply_keyboard_for_mini_app_send_data(monkeypatch):
    url = "https://hamirperfum111-hub.github.io/HAMIR-AI/"
    monkeypatch.setattr(telegram_bot.settings, "telegram_webapp_url", url)
    message = FakeMessage()
    update = SimpleNamespace(message=message)

    asyncio.run(telegram_bot._start(update, SimpleNamespace()))

    assert len(message.calls) == 2
    panel_keyboard = message.calls[0]["reply_markup"]
    assert isinstance(panel_keyboard, ReplyKeyboardMarkup)
    panel_button = panel_keyboard.keyboard[0][0]
    assert panel_button.web_app.url == url
    assert message.calls[1]["reply_markup"] is not None


def test_start_without_mini_app_url_keeps_inline_actions(monkeypatch):
    monkeypatch.setattr(telegram_bot.settings, "telegram_webapp_url", None)
    message = FakeMessage()
    update = SimpleNamespace(message=message)

    asyncio.run(telegram_bot._start(update, SimpleNamespace()))

    assert len(message.calls) == 1
    assert message.calls[0]["reply_markup"] is not None
