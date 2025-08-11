from anki_gen.card import Card


def test_back_text_without_bold_allowed():
    card = Card(word="test")
    card.back_text = "Просто перевод без подсветки"
    assert card.back_text == "Просто перевод без подсветки"
