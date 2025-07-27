from generator.llm import _postprocess_grammar


def test_plain_grammar_to_html():
    txt = "Nominativ: der Apfel\nAkkusativ: den Apfel"
    html = _postprocess_grammar(txt)
    assert "<br>" in html or "<table" in html

