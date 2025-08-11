from anki_gen.card import Card


def test_grammar_table_allows_div_wrapper():
    card = Card(word="test", grammar_table="<div>content</div>")
    assert card.grammar_table == "<div>content</div>"
