import pytest
import image_generator


@pytest.mark.asyncio
async def test_image_api_requires_key(monkeypatch):
    monkeypatch.setattr(image_generator, "ENABLE", True)
    monkeypatch.setattr(image_generator, "IMAGE_API_KEY", None)
    res = await image_generator.generate_image("prompt")
    assert res.path is None
    assert res.error and "IMAGE" in res.error
