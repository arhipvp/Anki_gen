import os

os.environ.setdefault("OPENROUTER_API_KEY", "test")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test")

import anki_client
import pytest
from requests import exceptions


class DummyResp:
    def __init__(self, data):
        self._data = data
        self.status_code = 200

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


def test_check_anki_connect_success(monkeypatch):
    def fake_post(url, json=None, timeout=None):
        return DummyResp({"result": 6, "error": None})

    called = {"refresh": False}

    def fake_refresh():
        called["refresh"] = True
        return []

    monkeypatch.setattr(anki_client.requests, "post", fake_post)
    monkeypatch.setattr(anki_client, "refresh_model_fields", fake_refresh)
    anki_client.anki_available = False
    assert anki_client.check_anki_connect() is True
    assert anki_client.anki_available is True
    assert called["refresh"]


def test_check_anki_connect_failure(monkeypatch):
    def fake_post(url, json=None, timeout=None):
        raise exceptions.ConnectionError("no connect")

    monkeypatch.setattr(anki_client.requests, "post", fake_post)
    anki_client.anki_available = True
    assert anki_client.check_anki_connect() is False
    assert anki_client.anki_available is False


def test_store_media_file_missing(tmp_path):
    file_path = tmp_path / "missing.png"
    assert anki_client.store_media_file(str(file_path)) is False


def test_add_note_to_anki_ensure_fail(monkeypatch):
    monkeypatch.setattr(anki_client, "ensure_anki_running", lambda: False)

    called = {"post": False}

    def fake_post(url, json=None, timeout=None):
        called["post"] = True
        return DummyResp({"result": 1, "error": None})

    monkeypatch.setattr(anki_client.requests, "post", fake_post)
    assert anki_client.add_note_to_anki({"Front": "f", "Back": "b"}) is False
    assert not called["post"]


def test_add_note_to_anki_error_response(monkeypatch):
    monkeypatch.setattr(anki_client, "ensure_anki_running", lambda: True)

    def fake_post(url, json=None, timeout=None):
        return DummyResp({"error": "bad"})

    monkeypatch.setattr(anki_client.requests, "post", fake_post)
    assert anki_client.add_note_to_anki({"Front": "f", "Back": "b"}) is False


def test_add_note_to_anki_success(monkeypatch):
    monkeypatch.setattr(anki_client, "ensure_anki_running", lambda: True)
    monkeypatch.setattr(anki_client, "store_media_file", lambda path: True)

    called = {"sync": False}

    def fake_post(url, json=None, timeout=None):
        return DummyResp({"error": None, "result": 1})

    def fake_sync():
        called["sync"] = True
        return True

    monkeypatch.setattr(anki_client.requests, "post", fake_post)
    monkeypatch.setattr(anki_client, "sync_anki", fake_sync)
    assert anki_client.add_note_to_anki({"Front": "f", "Back": "b"}) is True
    assert called["sync"]


def test_sync_anki_unavailable():
    anki_client.anki_available = False
    assert anki_client.sync_anki() is False


def test_sync_anki_error_response(monkeypatch):
    anki_client.anki_available = True

    def fake_post(url, json=None, timeout=None):
        return DummyResp({"error": "fail"})

    monkeypatch.setattr(anki_client.requests, "post", fake_post)
    assert anki_client.sync_anki() is False


def test_sync_anki_success(monkeypatch):
    anki_client.anki_available = True

    def fake_post(url, json=None, timeout=None):
        return DummyResp({"error": None, "result": None})

    monkeypatch.setattr(anki_client.requests, "post", fake_post)
    assert anki_client.sync_anki() is True


@pytest.mark.asyncio
async def test_async_add_note_to_anki(monkeypatch):
    monkeypatch.setattr(anki_client, "ensure_anki_running", lambda: True)
    monkeypatch.setattr(anki_client, "store_media_file", lambda path: True)

    sync_called = {"value": False}

    def post_success(url, json=None, timeout=None):
        return DummyResp({"error": None, "result": 1})

    def fake_sync():
        sync_called["value"] = True
        return True

    monkeypatch.setattr(anki_client.requests, "post", post_success)
    monkeypatch.setattr(anki_client, "sync_anki", fake_sync)

    assert await anki_client.async_add_note_to_anki({"Front": "f", "Back": "b"}) is True
    assert sync_called["value"] is True

    def post_fail(url, json=None, timeout=None):
        raise exceptions.ConnectionError("fail")

    monkeypatch.setattr(anki_client.requests, "post", post_fail)
    assert await anki_client.async_add_note_to_anki({"Front": "f", "Back": "b"}) is False
