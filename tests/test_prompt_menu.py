import types
import pytest

import bot


class DummyMessage:
    def __init__(self):
        self.sent = []
        self.text = ""
        self.caption = ""
        self.reply_markup = None
        self.photo = None

    async def reply_text(self, text, reply_markup=None):
        self.sent.append(text)
        self.reply_markup = reply_markup


class DummyContext:
    def __init__(self):
        self.user_data = {}


class DummyUpdate:
    def __init__(self):
        self.message = DummyMessage()
        self.effective_user = types.SimpleNamespace(id=1)
        self.callback_query = None


class DummyQuery:
    def __init__(self, data):
        self.data = data
        self.message = DummyMessage()
        self.caption_edited = False
        self.text_edited = False
        self.reply_markup = None

    async def answer(self):
        pass

    async def edit_message_text(self, text, reply_markup=None):
        self.message.text = text
        self.text_edited = True
        self.reply_markup = reply_markup

    async def edit_message_caption(self, caption, reply_markup=None):
        self.message.caption = caption
        self.caption_edited = True
        self.reply_markup = reply_markup


class PM:
    def list_langs(self):
        return {"ru": ["prompt_noun_card"]}

    def get(self, lang, key):
        return f"{lang}-{key}"

    def delete(self, lang, key):
        self.deleted = (lang, key)


@pytest.mark.asyncio
async def test_prompt_menu_languages(monkeypatch):
    pm = PM()
    monkeypatch.setattr(bot, "PROMPT_MANAGER", pm)
    monkeypatch.setattr(bot, "ADMIN_IDS", {1})
    upd = DummyUpdate()
    ctx = DummyContext()
    await bot.prompt_menu_cmd(upd, ctx)
    assert upd.message.reply_markup is not None


@pytest.mark.asyncio
async def test_prompt_menu_keys(monkeypatch):
    pm = PM()
    monkeypatch.setattr(bot, "PROMPT_MANAGER", pm)
    monkeypatch.setattr(bot, "ADMIN_IDS", {1})
    ctx = DummyContext()
    query = DummyQuery("menu|ru")
    upd = types.SimpleNamespace(callback_query=query, effective_user=types.SimpleNamespace(id=1))
    await bot.handle_prompt_menu_callback(upd, ctx)
    assert query.text_edited
    assert query.reply_markup is not None


@pytest.mark.asyncio
async def test_prompt_menu_show_text(monkeypatch):
    pm = PM()
    monkeypatch.setattr(bot, "PROMPT_MANAGER", pm)
    monkeypatch.setattr(bot, "ADMIN_IDS", {1})
    ctx = DummyContext()
    query = DummyQuery("show|ru|prompt_noun_card")
    upd = types.SimpleNamespace(callback_query=query, effective_user=types.SimpleNamespace(id=1))
    await bot.handle_settings_callback(upd, ctx)
    assert query.text_edited
    assert query.message.text == "ru-prompt_noun_card"


@pytest.mark.asyncio
async def test_prompt_menu_delete(monkeypatch):
    pm = PM()
    monkeypatch.setattr(bot, "PROMPT_MANAGER", pm)
    monkeypatch.setattr(bot, "ADMIN_IDS", {1})
    ctx = DummyContext()
    query = DummyQuery("delete|ru|prompt_noun_card")
    upd = types.SimpleNamespace(callback_query=query, effective_user=types.SimpleNamespace(id=1))
    await bot.handle_settings_callback(upd, ctx)
    assert query.text_edited
    assert pm.deleted == ("ru", "prompt_noun_card")
