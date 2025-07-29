import generator.llm as llm


def test_map_to_model_fields(monkeypatch):
    monkeypatch.setattr(llm, 'FIELD_MAPPING', {'word': 'FrontText', 'translation': 'BackText'})
    data = {'word': 'Wort', 'translation': 'Wort', 'extra': 'x'}
    mapped = llm._map_to_model_fields(data)
    assert mapped == {'FrontText': 'Wort', 'BackText': 'Wort', 'extra': 'x'}
