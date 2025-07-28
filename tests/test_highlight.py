from generator.llm import _ensure_bold

def test_bold_added_once():
    assert _ensure_bold("Wort", "Ich mag Wort.") == "Ich mag **Wort**."
    assert _ensure_bold("Wort", "Ich mag **Wort**.") == "Ich mag **Wort**."
