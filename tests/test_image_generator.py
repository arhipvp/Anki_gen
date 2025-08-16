import image_generator

class DummyPost:
    def __init__(self, data):
        self._data = data
        self.status_code = 200
    def raise_for_status(self):
        pass
    def json(self):
        return self._data

class DummyGet:
    def __init__(self):
        self.content = b'abc'
        self.status_code = 200
        self.headers = {}
    def raise_for_status(self):
        pass

def test_generate_with_genapi_parses_dict(monkeypatch, tmp_path):
    def fake_post(url, json=None, headers=None, timeout=None):
        return DummyPost({'images': ['http://x']})
    def fake_get(url, timeout=None):
        return DummyGet()
    monkeypatch.setattr(image_generator.requests, 'post', fake_post)
    monkeypatch.setattr(image_generator.requests, 'get', fake_get)
    monkeypatch.setattr(image_generator, 'GENAPI_API_KEY', 'token')
    monkeypatch.setattr(image_generator, 'ANKI_MEDIA_DIR', tmp_path)
    res = image_generator.generate_with_genapi('prompt')
    assert res.path is not None


def test_generate_with_genapi_parses_result(monkeypatch, tmp_path):
    def fake_post(url, json=None, headers=None, timeout=None):
        return DummyPost({'result': ['http://x']})

    def fake_get(url, timeout=None):
        return DummyGet()

    monkeypatch.setattr(image_generator.requests, 'post', fake_post)
    monkeypatch.setattr(image_generator.requests, 'get', fake_get)
    monkeypatch.setattr(image_generator, 'GENAPI_API_KEY', 'token')
    monkeypatch.setattr(image_generator, 'ANKI_MEDIA_DIR', tmp_path)

    res = image_generator.generate_with_genapi('prompt')
    assert res.path is not None


def test_generate_with_genapi_parses_full_response(monkeypatch, tmp_path):
    def fake_post(url, json=None, headers=None, timeout=None):
        return DummyPost({'full_response': [{'url': 'http://x'}]})

    def fake_get(url, timeout=None):
        return DummyGet()

    monkeypatch.setattr(image_generator.requests, 'post', fake_post)
    monkeypatch.setattr(image_generator.requests, 'get', fake_get)
    monkeypatch.setattr(image_generator, 'GENAPI_API_KEY', 'token')
    monkeypatch.setattr(image_generator, 'ANKI_MEDIA_DIR', tmp_path)

    res = image_generator.generate_with_genapi('prompt')
    assert res.path is not None


def test_generate_with_midas_parses_dict(monkeypatch, tmp_path):
    def fake_post(url, json=None, headers=None, timeout=None):
        return DummyPost({'image': 'http://x'})

    def fake_get(url, timeout=None):
        return DummyGet()

    monkeypatch.setattr(image_generator.requests, 'post', fake_post)
    monkeypatch.setattr(image_generator.requests, 'get', fake_get)
    monkeypatch.setattr(image_generator, 'ANKI_MEDIA_DIR', tmp_path)

    res = image_generator.generate_with_midas('prompt')
    assert res.path is not None


def test_generate_image_provider(monkeypatch, tmp_path):
    def fake_genapi(prompt):
        return image_generator.ImageResult(str(tmp_path / 'g.png'))

    def fake_poll(prompt):
        return image_generator.ImageResult(str(tmp_path / 'p.png'))

    def fake_midas(prompt):
        return image_generator.ImageResult(str(tmp_path / 'm.png'))

    monkeypatch.setattr(image_generator, 'generate_with_genapi', fake_genapi)
    monkeypatch.setattr(image_generator, 'generate_with_pollinations', fake_poll)
    monkeypatch.setattr(image_generator, 'generate_with_midas', fake_midas)
    monkeypatch.setattr(image_generator, 'ENABLE', True)

    monkeypatch.setattr(image_generator, 'IMAGE_GEN_PROVIDER', 'genapi')
    res = image_generator.generate_image('word')
    assert res.path.endswith('g.png')

    monkeypatch.setattr(image_generator, 'IMAGE_GEN_PROVIDER', 'pollinations')
    res = image_generator.generate_image('word')
    assert res.path.endswith('p.png')

    monkeypatch.setattr(image_generator, 'IMAGE_GEN_PROVIDER', 'midas')
    res = image_generator.generate_image('word')
    assert res.path.endswith('m.png')


def test_generate_image_for_word_delegates(monkeypatch, tmp_path):
    def fake_generate_image_prompt(word, lang):
        assert word == 'Haus'
        assert lang == 'de'
        return 'a house'

    def fake_generate_image(prompt):
        assert prompt == 'a house'
        return image_generator.ImageResult(str(tmp_path / 'h.png'))

    monkeypatch.setattr(image_generator, 'generate_image_prompt', fake_generate_image_prompt)
    monkeypatch.setattr(image_generator, 'generate_image', fake_generate_image)

    res = image_generator.generate_image_for_word('Haus', 'de')
    assert res.path.endswith('h.png')
