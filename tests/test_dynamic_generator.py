import json
import generator.llm as llm
import anki_client


def test_generate_card_collects_fields(monkeypatch):
    calls = []
    monkeypatch.setattr(llm, "detect_part_of_speech", lambda w, l: "noun")
    monkeypatch.setattr(llm, "refresh_model_fields", lambda: ["FrontText", "BackText", "GrammarTable", "Image"])
    llm.MODEL_FIELDS = ["FrontText", "BackText", "GrammarTable", "Image"]

    responses = [
        {"FrontText": "front"},
        {"BackText": "back"},
        {"GrammarTable": "table"},
        {"Image": "img"},
    ]

    def fake_ask(prompt):
        calls.append(prompt)
        return responses.pop(0)

    monkeypatch.setattr(llm, "ask_llm_json", fake_ask)

    card = llm.generate_card("Apfel", "de")
    assert card["FrontText"] == "front"
    assert card["BackText"] == "back"
    assert "table" in card["GrammarTable"]
    assert card["Image"] == "img"
    # ensure all groups used
    assert len(calls) == 4


def test_generate_card_integration(monkeypatch):
    monkeypatch.setattr(llm, "detect_part_of_speech", lambda w, l: "noun")
    monkeypatch.setattr(llm, "refresh_model_fields", lambda: ["FrontText", "BackText", "GrammarTable", "Image"])
    llm.MODEL_FIELDS = ["FrontText", "BackText", "GrammarTable", "Image"]

    def fake_ask(prompt):
        if "FrontText" in prompt:
            return {"FrontText": "f"}
        if "BackText" in prompt:
            return {"BackText": "b"}
        if "GrammarTable" in prompt:
            return {"GrammarTable": "t"}
        return {"Image": "i"}

    monkeypatch.setattr(llm, "ask_llm_json", fake_ask)
    monkeypatch.setattr(anki_client, "add_note_to_anki", lambda card: True)

    card = llm.generate_card("Apfel", "de")
    assert anki_client.add_note_to_anki(card)


def test_generate_card_ru_uses_translation_for_grammar(monkeypatch):
    calls = []
    monkeypatch.setattr(llm, "detect_part_of_speech", lambda w, l: "noun")
    monkeypatch.setattr(llm, "refresh_model_fields", lambda: ["FrontText", "BackText", "GrammarTable", "Image"])
    llm.MODEL_FIELDS = ["FrontText", "BackText", "GrammarTable", "Image"]

    monkeypatch.setattr(llm, "translate_text", lambda w, s, t: "Apfel")

    responses = [
        {"FrontText": "front"},
        {"BackText": "back"},
        {"GrammarTable": "table"},
        {"Image": "img"},
    ]

    def fake_ask(prompt):
        calls.append(prompt)
        return responses.pop(0)

    monkeypatch.setattr(llm, "ask_llm_json", fake_ask)

    card = llm.generate_card("\u044f\u0431\u043b\u043e\u043a\u043e", "ru")

    assert card["Translation"] == "Apfel"
    grammar_prompt = calls[2]
    assert "Apfel" in grammar_prompt
