import pytest
import image_generator


@pytest.mark.asyncio
async def test_genapi_provider_requires_key(monkeypatch):
    monkeypatch.setattr(image_generator, "ENABLE", True)
    monkeypatch.setattr(image_generator, "IMAGE_GEN_PROVIDER", "genapi")
    monkeypatch.setattr(image_generator, "GENAPI_API_KEY", None)
    res = await image_generator.generate_image("prompt")
    assert res.path is None
    assert res.error and "GENAPI" in res.error


@pytest.mark.asyncio
async def test_midas_provider_requires_key(monkeypatch):
    monkeypatch.setattr(image_generator, "ENABLE", True)
    monkeypatch.setattr(image_generator, "IMAGE_GEN_PROVIDER", "midas")
    monkeypatch.setattr(image_generator, "MIDAS_API_KEY", None)
    res = await image_generator.generate_image("prompt")
    assert res.path is None
    assert res.error and "MIDAS" in res.error
