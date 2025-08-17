import importlib
import sys
import pytest
from settings import settings


@pytest.mark.asyncio
async def test_generate_disabled(monkeypatch):
    monkeypatch.setattr(settings, "ENABLE_IMAGE_GENERATION", False)
    sys.modules.pop("image_generator", None)
    import image_generator as ig
    importlib.reload(ig)

    assert ig.ENABLE is False
    res = await ig.generate_image("prompt")
    assert res.path is None
    assert res.error == "Генерация изображений отключена"
