import os
import pytest

os.environ.setdefault("OPENROUTER_API_KEY", "test")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test")

import bot
from generator import RateLimitException, ParsingError
from utils.text import sanitize_html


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
    async def fake_builder(word, lang, is_phrase):
        raise RateLimitException("limit")

    monkeypatch.setattr(bot.handlers, "build_card_for_word", fake_builder)

    update = DummyUpdate()
    context = DummyContext()

    await bot.process_word("test", update, context)

    assert any("лимит" in m for m in update.message.sent)
    assert "generated_card" not in context.user_data


@pytest.mark.asyncio
async def test_process_word_card_none(monkeypatch):
    async def fake_builder(word, lang, is_phrase):
        raise ParsingError("bad")

    monkeypatch.setattr(bot.handlers, "build_card_for_word", fake_builder)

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

    def fake_build(word):
        raise AssertionError("build_card should not be called for phrases")

    monkeypatch.setattr(bot.handlers.bot_pkg, "generate_translation_card", fake_translate)
    monkeypatch.setattr(bot.handlers.bot_pkg, "build_card", fake_build)

    update = DummyUpdate()
    context = DummyContext()

    await bot.process_word("это просто тестовая фраза", update, context)

    assert context.user_data["generated_card"].front_text == "это просто тестовая фраза"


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
    assert isinstance(card, Card)
    assert card.front_text == "one two three **word** four"
    assert card.back_text == "один два **перевод** три четыре"


@pytest.mark.asyncio
async def test_process_word_uses_image_path(monkeypatch, tmp_path):
    from anki_gen.card import Card

    async def fake_build_card(word, lang, is_phrase):
        return Card(
            word=word,
            front_text="one two three **front** four",
            back_text="один два **back** три четыре",
            image_prompt="",
        )

    sent: dict[str, str | dict] = {}

    async def fake_send_card_message(target, card, reply_markup, image_path=None, error=None):
        sent["image_path"] = image_path
        sent["card"] = card

    monkeypatch.setattr(bot.handlers, "build_card_for_word", fake_build_card)
    monkeypatch.setattr(bot.handlers, "send_card_message", fake_send_card_message)
    monkeypatch.setattr(bot.handlers, "MODEL_FIELDS", ["Front", "Back", "Image"])

    img = tmp_path / "img.png"
    img.write_text("x")

    update = DummyUpdate()
    context = DummyContext()

    await bot.process_word("test", update, context, image_path=str(img))

    assert sent["image_path"] == str(img)
    assert context.user_data["image_path"] == str(img)
    assert isinstance(context.user_data["generated_card"], Card)


@pytest.mark.asyncio
async def test_handle_word_multiple_image_prompts(monkeypatch, tmp_path):
    from image_generator import ImageResult

    calls: list[str] = []

    async def fake_generate_image(prompt: str) -> ImageResult:
        img = tmp_path / f"{len(calls)}.png"
        img.write_text("x")
        calls.append(prompt)
        return ImageResult(str(img))

    async def fake_send_card_message(target, card, reply_markup, image_path=None, error=None):
        return

    async def fake_process_word(word, update, context, image_path=None):
        raise AssertionError("process_word should not be called")

    monkeypatch.setattr(bot.handlers, "generate_image", fake_generate_image)
    monkeypatch.setattr(bot.handlers, "send_card_message", fake_send_card_message)
    monkeypatch.setattr(bot.handlers, "process_word", fake_process_word)
    monkeypatch.setattr(bot.handlers, "MODEL_FIELDS", ["Front", "Back", "Image"])
    monkeypatch.setattr(bot.handlers, "ENABLE_IMAGES", True)

    context = DummyContext()
    from anki_gen.card import Card
    context.user_data["generated_card"] = Card(
        word="w",
        front_text="one two three **front** four",
        back_text="один два **back** три четыре",
    )
    context.user_data["awaiting_image_prompt"] = True

    user = type("U", (), {"id": 1})()

    update1 = DummyUpdate()
    update1.message.text = "первый"
    update1.effective_user = user
    await bot.handle_word(update1, context)
    assert context.user_data["awaiting_image_prompt"]

    update2 = DummyUpdate()
    update2.message.text = "второй"
    update2.effective_user = user
    await bot.handle_word(update2, context)

    assert calls == ["первый", "второй"]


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
    monkeypatch.setattr(
        bot.handlers,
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
    from anki_gen.card import Card

    card = Card(word="front", translation="<div>back</div>")
    await bot.send_card_message(msg, card, reply_markup=None)
    assert msg.sent
    assert "<div" not in msg.sent[0]


@pytest.mark.asyncio
async def test_send_card_message_with_image(monkeypatch, tmp_path):
    monkeypatch.setattr(
        bot,
        "MODEL_FIELDS",
        ["word", "translation", "Image"],
    )
    monkeypatch.setattr(
        bot.handlers,
        "MODEL_FIELDS",
        ["word", "translation", "Image"],
    )
    img = tmp_path / "img.png"
    img.write_bytes(b"test")
    msg = DummyMessage()
    from anki_gen.card import Card
    card = Card(word="front", translation="back", image_prompt="prompt text")
    await bot.send_card_message(msg, card, reply_markup=None, image_path=str(img))
    assert msg.photo is not None
    assert "prompt text" in msg.caption
    assert str(img) not in msg.caption


def test_sanitize_html_multiline_table():
    html = (
        "<div><table>"
        "<tr><th></th><th>Singular</th><th>Plural</th></tr>"
        "<tr><td>Nominativ</td><td><b>der Mann</b><br><span>die Frau</span></td><td>die M\u00e4nner</td></tr>"
        "<tr><td>Akkusativ</td><td>den Mann</td><td>die M\u00e4nner</td></tr>"
        "</table></div>"
    )
    sanitized = sanitize_html(html)
    expected = (
        "Singular | Plural\n"
        "Nominativ: der Mann die Frau | die M\u00e4nner\n"
        "Akkusativ: den Mann | die M\u00e4nner"
    )
    assert sanitized == expected


def test_sanitize_html_list():
    html = "<ul><li>eins</li><li>zwei</li></ul>"
    sanitized = sanitize_html(html)
    assert sanitized == "• eins\n• zwei"


def test_clean_caption():
    assert "<" not in bot.clean_caption("foo<br>bar")


def test_detect_language_and_phrase(monkeypatch):
    monkeypatch.setattr(bot.handlers, "LANGS", ["de", "ru"])
    lang, is_phrase = bot.detect_language_and_phrase("word")
    assert lang == "de" and not is_phrase
    lang2, is_phrase2 = bot.detect_language_and_phrase("это просто тест")
    assert lang2 == "ru" and is_phrase2


@pytest.mark.asyncio
async def test_build_card_for_word_phrase(monkeypatch):
    from anki_gen.card import Card

    def fake_translate(text, src, tgt):
        return {"Front": text, "Back": "перевод"}

    monkeypatch.setattr(bot.handlers.bot_pkg, "generate_translation_card", fake_translate)
    card = await bot.build_card_for_word("foo bar baz", "ru", True)
    assert isinstance(card, Card)
    assert card.front_text == "foo bar baz"


@pytest.mark.asyncio
async def test_build_card_for_word_word(monkeypatch):
    from anki_gen.card import Card

    def fake_build_card(word):
        return Card(
            word=word,
            translation="tr",
            front_text="one two three **front** four",
            back_text="один два **back** три четыре",
            image_prompt="img",
            grammar_table="",
        )

    monkeypatch.setattr(bot.handlers.bot_pkg, "build_card", fake_build_card)
    card = await bot.build_card_for_word("w", "de", False)
    assert isinstance(card, Card)
    assert card.image_prompt == "img" and card.front_text == "one two three **front** four"


def test_attach_image_with_user_path(monkeypatch):
    monkeypatch.setattr(bot.handlers, "MODEL_FIELDS", ["Front", "Back", "Image"])
    from anki_gen.card import Card
    card = Card(
        word="w",
        front_text="one two three **front** four",
        back_text="один два **back** три четыре",
    )
    card, used, err = bot.attach_image(card, "user.png")
    assert used == "user.png"
    assert err is None


def test_attach_image_no_auto_generation(monkeypatch):
    monkeypatch.setattr(bot.handlers, "MODEL_FIELDS", ["Front", "Back", "Image"])
    from anki_gen.card import Card
    card = Card(
        word="w",
        front_text="one two three **front** four",
        back_text="один два **back** три четыре",
    )
    card, used, err = bot.attach_image(card, None)
    assert used is None


def test_build_card_keyboard_no_error():
    from telegram import InlineKeyboardMarkup

    markup = bot.build_card_keyboard(False)
    assert isinstance(markup, InlineKeyboardMarkup)
    assert len(markup.inline_keyboard) == 3
    first_row = markup.inline_keyboard[0]
    assert any(btn.callback_data == "add" for btn in first_row)
    assert any(btn.callback_data == "regen" for btn in first_row)


def test_build_card_keyboard_with_error():
    markup = bot.build_card_keyboard(True)
    first_row = markup.inline_keyboard[0]
    assert all(btn.callback_data != "add" for btn in first_row)
    assert len(first_row) == 1 and first_row[0].callback_data == "regen"
