import types
import logging
import os

import pytest
from telegram.error import TelegramError

os.environ.setdefault("OPENROUTER_API_KEY", "test")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test")

from bot import commands, handlers


class DummyMessage:
    def __init__(self, fail_first: bool = False):
        self.sent: list[str] = []
        self.fail_first = fail_first

    async def reply_text(self, text, reply_markup=None, parse_mode=None):
        if self.fail_first:
            self.fail_first = False
            raise TelegramError("boom")
        self.sent.append(text)


class DummyContext:
    def __init__(self):
        self.user_data = {}


@pytest.mark.asyncio
async def test_start_sends_friendly_message_on_telegram_error(caplog):
    update = types.SimpleNamespace(message=DummyMessage(fail_first=True))
    update.effective_message = update.message
    context = DummyContext()

    with caplog.at_level(logging.ERROR):
        await commands.start(update, context)

    assert update.message.sent
    assert "Ошибка Telegram" in update.message.sent[0]
    assert any("Telegram API error" in r.message for r in caplog.records)


class DummyQuery:
    def __init__(self, message):
        self.message = message
        self.data = "cancel"

    async def answer(self):
        pass


@pytest.mark.asyncio
async def test_callback_sends_friendly_message_on_telegram_error(monkeypatch, caplog):
    msg = DummyMessage()
    query = DummyQuery(msg)
    update = types.SimpleNamespace(callback_query=query, effective_user=None)
    update.effective_message = msg
    context = DummyContext()

    async def fail_edit_message(*args, **kwargs):
        raise TelegramError("fail")

    monkeypatch.setattr(handlers, "_edit_message", fail_edit_message)

    with caplog.at_level(logging.ERROR):
        await handlers.handle_card_action(update, context)

    assert msg.sent
    assert "Ошибка Telegram" in msg.sent[0]
    assert any("Telegram API error" in r.message for r in caplog.records)

