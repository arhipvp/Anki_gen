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
