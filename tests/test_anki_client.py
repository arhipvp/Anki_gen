import os

os.environ.setdefault("OPENROUTER_API_KEY", "test")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test")

import httpx
import pytest

import anki_client


class DummyResp:
    def __init__(self, data):
        self._data = data
        self.status_code = 200

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


@pytest.mark.asyncio
async def test_check_anki_connect_success(monkeypatch):
    async def fake_post(self, url, json=None, timeout=None):
        return DummyResp({"result": 6, "error": None})

    called = {"refresh": False}

    async def fake_refresh():
        called["refresh"] = True
        return []

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    monkeypatch.setattr(anki_client, "refresh_model_fields_async", fake_refresh)
    anki_client.anki_available = False
    assert await anki_client.check_anki_connect() is True
    assert anki_client.anki_available is True
    assert called["refresh"]


@pytest.mark.asyncio
async def test_check_anki_connect_failure(monkeypatch):
    async def fake_post(self, url, json=None, timeout=None):
        raise httpx.RequestError("no connect", request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    anki_client.anki_available = True
    assert await anki_client.check_anki_connect() is False
    assert anki_client.anki_available is False


@pytest.mark.asyncio
async def test_store_media_file_missing(tmp_path):
    file_path = tmp_path / "missing.png"
    assert await anki_client.store_media_file(str(file_path)) is False


@pytest.mark.asyncio
async def test_add_note_to_anki_ensure_fail(monkeypatch):
    async def fake_ensure():
        return False

    monkeypatch.setattr(anki_client, "ensure_anki_running", fake_ensure)

    called = {"post": False}

    async def fake_post(self, url, json=None, timeout=None):
        called["post"] = True
        return DummyResp({"result": 1, "error": None})

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    assert await anki_client.add_note_to_anki({"Front": "f", "Back": "b"}) is False
    assert not called["post"]


@pytest.mark.asyncio
async def test_add_note_to_anki_error_response(monkeypatch):
    async def fake_ensure():
        return True

    monkeypatch.setattr(anki_client, "ensure_anki_running", fake_ensure)

    async def fake_post(self, url, json=None, timeout=None):
        return DummyResp({"error": "bad"})

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    assert await anki_client.add_note_to_anki({"Front": "f", "Back": "b"}) is False


@pytest.mark.asyncio
async def test_add_note_to_anki_success(monkeypatch):
    async def fake_ensure():
        return True

    monkeypatch.setattr(anki_client, "ensure_anki_running", fake_ensure)

    async def fake_store(path):
        return True

    monkeypatch.setattr(anki_client, "store_media_file", fake_store)

    called = {"sync": False}

    async def fake_post(self, url, json=None, timeout=None):
        return DummyResp({"error": None, "result": 1})

    async def fake_sync():
        called["sync"] = True
        return True

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    monkeypatch.setattr(anki_client, "sync_anki", fake_sync)
    assert await anki_client.add_note_to_anki({"Front": "f", "Back": "b"}) is True
    assert called["sync"]


@pytest.mark.asyncio
async def test_sync_anki_unavailable():
    anki_client.anki_available = False
    assert await anki_client.sync_anki() is False


@pytest.mark.asyncio
async def test_sync_anki_error_response(monkeypatch):
    anki_client.anki_available = True

    async def fake_post(self, url, json=None, timeout=None):
        return DummyResp({"error": "fail"})

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    assert await anki_client.sync_anki() is False


@pytest.mark.asyncio
async def test_sync_anki_success(monkeypatch):
    anki_client.anki_available = True

    async def fake_post(self, url, json=None, timeout=None):
        return DummyResp({"error": None, "result": None})

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    assert await anki_client.sync_anki() is True

