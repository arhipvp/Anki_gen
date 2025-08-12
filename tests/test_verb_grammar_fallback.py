import generator.llm as llm
from utils import grammar


def test_verb_grammar_fallback(monkeypatch):
    monkeypatch.setattr(llm, "detect_part_of_speech", lambda w, l: "verb")
    monkeypatch.setattr(llm, "refresh_model_fields", lambda: [
        "word",
        "translation",
        "sentence",
        "sentence_translation",
        "image_prompt",
        "grammar_table",
    ])
    llm.MODEL_FIELDS = [
        "word",
        "translation",
        "sentence",
        "sentence_translation",
        "image_prompt",
        "grammar_table",
    ]

    responses = [
        {"word": "fliegen"},
        {"translation": "летать"},
        {"sentence": "Die Vögel **fliegen** hoch am Himmel."},
        {"sentence_translation": "Птицы **летят** высоко в небо."},
        {"grammar_table": "<ul><li>Infinitiv:</li><li>Präteritum:</li><li>Partizip II:</li></ul>"},
        {"image_prompt": "bird"},
    ]

    def fake_ask(prompt):
        return responses.pop(0)

    monkeypatch.setattr(llm, "ask_llm_json", fake_ask)
    monkeypatch.setattr(grammar, "fetch_verb_forms", lambda w: {
        "Infinitiv": w,
        "Präteritum": "flog",
        "Partizip II": "geflogen",
    })

    card = llm.generate_card("fliegen", "de")
    assert "flog" in card.grammar_table
    assert "geflogen" in card.grammar_table
