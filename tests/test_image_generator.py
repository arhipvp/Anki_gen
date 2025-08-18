import os
import pytest
from pathlib import Path

os.environ.setdefault("OPENROUTER_API_KEY", "dummy")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "dummy")

import image_generator


class DummyResponse:
    def __init__(self, data=None, content=b"abc", headers=None):
        self._data = data
        self.content = content
        self.status_code = 200
        self.headers = headers or {}

    def json(self):
        return self._data

    def raise_for_status(self):
        pass


@pytest.mark.asyncio
async def test_generate_with_genapi_parses_dict(monkeypatch, tmp_path):
    class DummyClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            pass

        async def post(self, *a, **k):
            return DummyResponse({"images": ["http://x"]})

        async def get(self, *a, **k):
            return DummyResponse(content=b"abc")

    monkeypatch.setattr(image_generator, "httpx", type("X", (), {"AsyncClient": DummyClient}))
    monkeypatch.setattr(image_generator, "GENAPI_API_KEY", "token")
    monkeypatch.setattr(image_generator, "ANKI_MEDIA_DIR", tmp_path)
    path = image_generator._cache_path("prompt")
    res = await image_generator.generate_with_genapi("prompt", path)
    assert res.path is not None


@pytest.mark.asyncio
async def test_generate_with_genapi_parses_result(monkeypatch, tmp_path):
    class DummyClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            pass

        async def post(self, *a, **k):
            return DummyResponse({"result": ["http://x"]})

        async def get(self, *a, **k):
            return DummyResponse(content=b"abc")

    monkeypatch.setattr(image_generator, "httpx", type("X", (), {"AsyncClient": DummyClient}))
    monkeypatch.setattr(image_generator, "GENAPI_API_KEY", "token")
    monkeypatch.setattr(image_generator, "ANKI_MEDIA_DIR", tmp_path)
    path = image_generator._cache_path("prompt")
    res = await image_generator.generate_with_genapi("prompt", path)
    assert res.path is not None


@pytest.mark.asyncio
async def test_generate_with_genapi_parses_full_response(monkeypatch, tmp_path):
    class DummyClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            pass

        async def post(self, *a, **k):
            return DummyResponse({"full_response": [{"url": "http://x"}]})

        async def get(self, *a, **k):
            return DummyResponse(content=b"abc")

    monkeypatch.setattr(image_generator, "httpx", type("X", (), {"AsyncClient": DummyClient}))
    monkeypatch.setattr(image_generator, "GENAPI_API_KEY", "token")
    monkeypatch.setattr(image_generator, "ANKI_MEDIA_DIR", tmp_path)
    path = image_generator._cache_path("prompt")
    res = await image_generator.generate_with_genapi("prompt", path)
    assert res.path is not None


@pytest.mark.asyncio
async def test_generate_image_calls_genapi(monkeypatch, tmp_path):
    called = False

    async def fake_genapi(prompt, path):
        nonlocal called
        called = True
        return image_generator.ImageResult(str(path))

    monkeypatch.setattr(image_generator, "generate_with_genapi", fake_genapi)
    monkeypatch.setattr(image_generator, "ENABLE", True)
    monkeypatch.setattr(image_generator, "GENAPI_API_KEY", "token")

    res = await image_generator.generate_image("word1")
    assert called
    assert res.path == str(image_generator._cache_path("word1"))


@pytest.mark.asyncio
async def test_generate_image_uses_cache(monkeypatch, tmp_path):
    called = False

    async def fake_genapi(prompt, path):
        nonlocal called
        called = True
        return image_generator.ImageResult(str(path))

    monkeypatch.setattr(image_generator, "generate_with_genapi", fake_genapi)
    monkeypatch.setattr(image_generator, "ENABLE", True)
    monkeypatch.setattr(image_generator, "GENAPI_API_KEY", "token")
    monkeypatch.setattr(image_generator, "ANKI_MEDIA_DIR", tmp_path)

    cache_path = image_generator._cache_path("word")
    cache_path.write_bytes(b"img")

    res = await image_generator.generate_image("word")
    assert res.path == str(cache_path)
    assert called is False


@pytest.mark.asyncio
async def test_generate_image_for_word_delegates(monkeypatch, tmp_path):
    def fake_generate_image_prompt(word, lang):
        assert word == "Haus"
        assert lang == "de"
        return "a house"

    async def fake_generate_image(prompt):
        assert prompt == "a house"
        return image_generator.ImageResult(str(tmp_path / "h.png"))

    monkeypatch.setattr(image_generator, "generate_image_prompt", fake_generate_image_prompt)
    monkeypatch.setattr(image_generator, "generate_image", fake_generate_image)

    res = await image_generator.generate_image_for_word("Haus", "de")
    assert res.path.endswith("h.png")


@pytest.mark.asyncio
async def test_download_and_save_uses_content_type(monkeypatch, tmp_path):
    class DummyClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            pass

        async def post(self, *a, **k):
            return DummyResponse({"images": ["http://x"]})

        async def get(self, *a, **k):
            return DummyResponse(content=b"abc", headers={"Content-Type": "image/jpeg"})

    monkeypatch.setattr(image_generator, "httpx", type("X", (), {"AsyncClient": DummyClient}))
    monkeypatch.setattr(image_generator, "GENAPI_API_KEY", "token")
    monkeypatch.setattr(image_generator, "ANKI_MEDIA_DIR", tmp_path)
    res = await image_generator.generate_with_genapi("prompt")
    assert res.path.endswith(".jpg")


@pytest.mark.asyncio
async def test_download_and_save_fallback_png(monkeypatch, tmp_path):
    class DummyClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            pass

        async def post(self, *a, **k):
            return DummyResponse({"images": ["http://x"]})

        async def get(self, *a, **k):
            return DummyResponse(content=b"abc")

    monkeypatch.setattr(image_generator, "httpx", type("X", (), {"AsyncClient": DummyClient}))
    monkeypatch.setattr(image_generator, "GENAPI_API_KEY", "token")
    monkeypatch.setattr(image_generator, "ANKI_MEDIA_DIR", tmp_path)
    res = await image_generator.generate_with_genapi("prompt")
    assert res.path.endswith(".png")
