import os
import pytest

os.environ.setdefault("OPENROUTER_API_KEY", "test")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test")

import bot
from generator import RateLimitException, ParsingError


def test_setup_logging_uses_settings(monkeypatch):
    import logging
    import logging_config

    monkeypatch.setattr(logging_config.settings, "LOG_LEVEL", "WARNING")
    logging_config.setup_logging()

    assert logging.getLogger().level == logging.WARNING


class DummyMessage:
    def __init__(self):
        self.sent = []
        self.text = ""
        self.caption = ""
        self.photo = None

    async def reply_text(self, text, reply_markup=None, parse_mode=None):
        self.sent.append(text)

    async def reply_photo(self, photo, caption="", reply_markup=None, parse_mode=None):
        self.photo = photo
        self.caption = caption
        self.sent.append(caption)


class DummyUpdate:
    def __init__(self):
        self.message = DummyMessage()


class DummyContext:
    def __init__(self):
        self.user_data = {}


class DummyQuery:
    def __init__(self, message):
        self.message = message
        self.caption_edited = False
        self.text_edited = False

    async def edit_message_text(self, text, reply_markup=None, parse_mode=None):
        self.message.text = text
        self.text_edited = True

    async def edit_message_caption(self, caption, reply_markup=None, parse_mode=None):
        self.message.caption = caption
        self.caption_edited = True


@pytest.mark.asyncio
async def test_process_word_rate_limit(monkeypatch):
    def fake_build_card(word):
        raise RateLimitException("limit")

    monkeypatch.setattr(bot, "build_card", fake_build_card)

    update = DummyUpdate()
    context = DummyContext()

    await bot.process_word("test", update, context)

    assert any("лимит" in m for m in update.message.sent)
    assert "generated_card" not in context.user_data


@pytest.mark.asyncio
async def test_process_word_card_none(monkeypatch):
    def fake_build_card(word):
        raise ParsingError("bad")

    monkeypatch.setattr(bot, "build_card", fake_build_card)

    update = DummyUpdate()
    context = DummyContext()

    await bot.process_word("test", update, context, image_path="img.jpg")

    assert any("Не удалось" in m for m in update.message.sent)
    assert "generated_card" not in context.user_data


@pytest.mark.asyncio
async def test_edit_message_photo(monkeypatch):
    msg = DummyMessage()
    msg.photo = True
    query = DummyQuery(msg)
    await bot._edit_message(query, "text")
    assert query.caption_edited
    assert msg.caption == "text"


@pytest.mark.asyncio
async def test_edit_message_text(monkeypatch):
    msg = DummyMessage()
    query = DummyQuery(msg)
    await bot._edit_message(query, "text")
    assert query.text_edited
    assert msg.text == "text"


@pytest.mark.asyncio
async def test_process_phrase_translation(monkeypatch):
    def fake_translate(text, src, tgt):
        return {"Front": text, "Back": "перевод"}

    def fake_generate(word, lang):
        raise AssertionError("generate_card should not be called for phrases")

    monkeypatch.setattr(bot, "generate_translation_card", fake_translate)
    monkeypatch.setattr(bot, "build_card", fake_generate)

    update = DummyUpdate()
    context = DummyContext()

    await bot.process_word("это просто тестовая фраза", update, context)

    assert context.user_data["generated_card"]["Front"] == "это просто тестовая фраза"


@pytest.mark.asyncio
async def test_process_word_maps_fields(monkeypatch):
    from anki_gen.card import Card

    def fake_build_card(word):
        return Card(
            word=word,
            translation="перевод",
            front_text="one two three **word** four",
            back_text="один два **перевод** три четыре",
        )

    fields = ["FrontText", "BackText", "Image", "GrammarTable"]
    monkeypatch.setattr(bot, "build_card", fake_build_card)
    monkeypatch.setattr(bot, "MODEL_FIELDS", fields)
    monkeypatch.setattr(bot.handlers, "MODEL_FIELDS", fields)
    monkeypatch.setattr(bot, "ENABLE_IMAGES", False)
    monkeypatch.setattr(bot.handlers, "ENABLE_IMAGES", False)

    update = DummyUpdate()
    context = DummyContext()

    await bot.process_word("word", update, context)

    card = context.user_data["generated_card"]
    assert "FrontText" in card and "BackText" in card


@pytest.mark.asyncio
async def test_send_card_message_sanitizes_html(monkeypatch):
    monkeypatch.setattr(
        bot,
        "MODEL_FIELDS",
        [
            "word",
            "translation",
            "sentence",
            "sentence_translation",
            "image_prompt",
            "grammar_table",
        ],
    )
    msg = DummyMessage()
    card = {
        "word": "front",
        "translation": "<div>back</div>",
        "sentence": "",
        "sentence_translation": "",
        "grammar_table": "",
        "image_prompt": "",
    }
    await bot.send_card_message(msg, card, reply_markup=None)
    assert msg.sent
    assert "<div" not in msg.sent[0]


def test_sanitize_html_multiline_table():
    html = (
        "<div><table>"
        "<tr><th></th><th>Singular</th><th>Plural</th></tr>"
        "<tr><td>Nominativ</td><td><b>der Mann</b><br><span>die Frau</span></td><td>die M\u00e4nner</td></tr>"
        "<tr><td>Akkusativ</td><td>den Mann</td><td>die M\u00e4nner</td></tr>"
        "</table></div>"
    )
    sanitized = bot._sanitize_html(html)
    expected = (
        "Singular | Plural\n"
        "Nominativ: der Mann die Frau | die M\u00e4nner\n"
        "Akkusativ: den Mann | die M\u00e4nner"
    )
    assert sanitized == expected


def test_clean_caption():
    assert "<" not in bot.clean_caption("foo<br>bar")
