import os
import types
import pytest

os.environ.setdefault("OPENROUTER_API_KEY", "test")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test")
os.environ.setdefault("LLM_MODEL", "test")

import bot
from bot.handlers import actions as handlers, image as image_handlers

@pytest.mark.asyncio
async def test_autoimg_uses_existing_prompt(monkeypatch):
    called = False
    def fake_generate_image_prompt(word, lang):
        nonlocal called
        called = True
        return "new prompt"
    monkeypatch.setattr(bot, "generate_image_prompt", fake_generate_image_prompt)
    monkeypatch.setattr(handlers, "ENABLE_IMAGES", True)
    monkeypatch.setattr(handlers, "MODEL_FIELDS", ["Front", "Back", "Image"]);
    monkeypatch.setattr(image_handlers, "MODEL_FIELDS", ["Front", "Back", "Image"])

    class DummyResult:
        def __init__(self):
            self.path = "img.png"
            self.error = None

    async def fake_generate_image(prompt):
        return DummyResult()

    monkeypatch.setattr(handlers, "generate_image", fake_generate_image)
    monkeypatch.setattr(handlers, "build_card_keyboard", lambda err: None)

    async def fake_send_card_message(*a, **k):
        pass
    monkeypatch.setattr(handlers, "send_card_message", fake_send_card_message)

    class DummyMessage:
        async def reply_photo(self, *args, **kwargs):
            pass
        async def reply_text(self, *args, **kwargs):
            pass
    class DummyQuery:
        data = "autoimg"
        message = DummyMessage()
        async def answer(self):
            pass
        async def delete_message(self):
            pass
    update = types.SimpleNamespace(callback_query=DummyQuery(), effective_user=types.SimpleNamespace(id=1))
    context = types.SimpleNamespace(user_data={"generated_card": {"Image": "old prompt"}, "word": "hob", "lang": "de"})

    await handlers.handle_card_action(update, context)
    assert called is False
    assert context.user_data["generated_card"]["Image"] == "img.png"


@pytest.mark.asyncio
async def test_regen_uses_build_card_keyboard(monkeypatch):
    import dataclasses

    @dataclasses.dataclass
    class DummyCard:
        front_text: str = "f"
        back_text: str = "b"
        image_prompt: str = ""
        grammar_table: str = ""

    called = {}

    monkeypatch.setattr(handlers, "ENABLE_IMAGES", False)
    monkeypatch.setattr(handlers, "MODEL_FIELDS", ["Front", "Back"])
    monkeypatch.setattr(bot, "build_card", lambda word: DummyCard())

    def fake_build_card_keyboard(err):
        called["err"] = err
        return "kb"

    async def fake_send_card_message(target, card, reply_markup, image_path=None, error=None):
        called["reply_markup"] = reply_markup

    monkeypatch.setattr(handlers, "build_card_keyboard", fake_build_card_keyboard)
    monkeypatch.setattr(handlers, "send_card_message", fake_send_card_message)

    class DummyMessage:
        async def reply_photo(self, *args, **kwargs):
            pass

        async def reply_text(self, *args, **kwargs):
            pass

    class DummyQuery:
        data = "regen"
        message = DummyMessage()

        async def answer(self):
            pass

        async def delete_message(self):
            pass

    update = types.SimpleNamespace(callback_query=DummyQuery(), effective_user=types.SimpleNamespace(id=1))
    context = types.SimpleNamespace(user_data={"word": "w", "lang": "de", "img_error": "boom"})

    await handlers.handle_card_action(update, context)

    assert called["err"] is True
    assert called["reply_markup"] == "kb"
