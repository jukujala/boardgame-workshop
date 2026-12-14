from cardkit.project import convert, load_game
from cardkit.rules import extract_rule_cards, markdown_to_typst


def test_convert_by_declared_type():
    assert convert("3", {"type": "int"}) == (3, None)
    assert convert("0.5", {"type": "float"}) == (0.5, None)
    assert convert("", {"type": "int"}) == (None, None)
    assert convert("", {"type": "text", "required": True})[1] == "a value is required"
    assert convert("three", {"type": "int"})[1] == "'three' is not a whole number"
    assert convert("Persai", {"type": "enum", "values": ["Persia"]})[1].startswith("'Persai' is not one of")
    # Undeclared or text columns are never guessed: a card named "300" stays a name.
    assert convert("300", {"type": "text"}) == ("300", None)


def test_schema_errors_are_collected(tiny_game):
    csv = tiny_game / "data" / "cards.csv"
    csv.write_text(csv.read_text().replace("a,Alpha,red,3", "a,300,purple,x"))
    card = load_game(str(tiny_game)).components["card"]
    messages = [i.message for i in card.issues]
    assert card.rows[0]["name"] == "300"
    assert any("'purple' is not one of" in m for m in messages)
    assert any("'x' is not a whole number" in m for m in messages)


def test_load_tiny_game(tiny_game):
    game = load_game(str(tiny_game))
    card = game.components["card"]
    assert [r["id"] for r in card.rows] == ["a", "b"]
    assert card.rows[0]["count"] == 2
    assert card.total == 3
    assert game.components["cube"].total == 10
    assert not game.components["cube"].rendered
    assert game.assets.is_placeholder("back")
    assert not game.assets.is_placeholder("coin")


def test_rule_cards_and_printable_rules(tiny_game):
    text = (tiny_game / "rules.md").read_text()
    cards = extract_rule_cards(text)
    assert cards[0]["id"] == "I" and cards[0]["title"] == "Turn"
    assert cards[0]["body"] == "Take one {coin}."
    typ = markdown_to_typst(text, lambda a: f"ICON({a})")
    assert "Secret note" not in typ
    assert "Take one" not in typ
    assert "ICON(coin)" in typ and "= Tiny" in typ


def test_imperion_loads():
    game = load_game("imperion")
    assert len(game.components["population_card"].rows) == 30
    assert game.components["land_card"].total == 21
    assert game.components["population_card"].face["px"] == (600, 825)
    assert all(not c.issues for c in game.components.values())
    assert [c["id"] for c in game.components["rule_card"].rows] == ["I", "II", "III", "IV", "V", "VI", "VII"]
