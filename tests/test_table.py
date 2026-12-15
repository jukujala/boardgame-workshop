import json
from pathlib import Path

import pytest

from cardkit import cli
from cardkit.project import load_game
from cardkit.rules import extract_rule_cards, printable_markdown
from cardkit.table import store
from cardkit.table.core import Table, TableError
from cardkit.table.render import view_text


@pytest.fixture
def tables(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "TABLES_DIR", tmp_path / "tables")
    return tmp_path / "tables"


def new_table(tables, players=3, seed=1, name="t"):
    return store.load(store.create("imperion", players, name=name, seed=seed))


def top_public(t, zone="land_deck"):
    """Imperion's land deck as a face-up pile, only its top card showing: a zone to test
    top_public with."""
    t.apply({"op": "visibility", "zone": zone, "visibility": "top_public", "by": "referee"})
    return zone


# ------------------------------------------------------------------ setup


@pytest.mark.parametrize("players,hand,diplomats", [(2, 6, 1), (3, 6, 2), (4, 5, 2)])
def test_imperion_setup(tables, players, hand, diplomats):
    t = new_table(tables, players)
    assert t.seats == [f"P{i}" for i in range(1, players + 1)]
    for s in t.seats:
        assert len(t.zones[f"hand:{s}"]["cards"]) == hand
        assert t.zones[f"reserve:{s}"]["tokens"] == {"army": 5, "diplomat": diplomats}
    assert len(t.zones["pool"]["cards"]) == players
    assert len(t.zones["lands"]["cards"]) == 3 and len(t.zones["land_deck"]["cards"]) == 18
    assert len(t.zones["deck"]["cards"]) == 30 - players * hand - players
    assert all(t.cards[c]["id"] for z in ("lands", "land_deck") for c in t.zones[z]["cards"])


def test_same_seed_same_game(tables):
    a = new_table(tables, seed=5, name="a")
    b = new_table(tables, seed=5, name="b")
    c = new_table(tables, seed=6, name="c")
    assert a.zones == b.zones
    assert a.zones["deck"] != c.zones["deck"]


def test_log_replays_to_same_state(tables):
    path = store.create("imperion", 3, name="r", seed=3)
    with store.locked(path) as t:
        t.apply({"op": "move", "card": "top", "from": "hand:P1", "to": "played:P1", "by": "P1"})
        t.apply({"op": "shuffle", "zone": "deck", "by": "referee"})
        t.commit("P2", "bid", "reserve:P2", tokens={"army": 2})
    again = store.load(path)
    assert again.zones == t.zones
    assert [e["seq"] for e in again.log] == list(range(1, len(again.log) + 1))


# ------------------------------------------------------------------ hidden information


@pytest.mark.parametrize("end", ["top", "bottom"])
def test_seat_draws_from_hidden_deck_and_table_reloads(tables, end):
    path = store.create("imperion", 3, name="d", seed=4)
    with store.locked(path) as t:
        e = t.apply({"op": "move", "card": end, "from": "deck", "to": "hand:P1", "by": "P1"})
    assert e["pick"] == end and e["card"] in t.zones["hand:P1"]["cards"]
    again = store.load(path)  # replay must use the selector, not the card P1 could not name
    assert again.zones == t.zones
    with store.locked(path) as t2:
        t2.apply({"op": "move", "card": "top", "from": "deck", "to": "hand:P2", "by": "P2"})
    assert store.load(path).zones == t2.zones



def test_views_hide_hands_decks_and_all_but_a_piles_top(tables):
    t = new_table(tables)
    v = t.view("P2")
    assert all(c is None for c in v["zones"]["hand:P1"]["cards"])
    assert all(c is not None for c in v["zones"]["hand:P2"]["cards"])
    assert all(c is None for z in ("deck", "land_deck") for c in v["zones"][z]["cards"])
    assert all(c is not None for c in v["zones"]["lands"]["cards"])
    pile = top_public(t)
    land = t.view("P2")["zones"][pile]["cards"]
    assert land[0] is not None and all(c is None for c in land[1:])
    assert all(c is not None for c in t.view(None)["zones"]["hand:P1"]["cards"])


def test_seat_cannot_probe_hidden_zones(tables):
    t = new_table(tables)
    in_hand = t.short(t.zones["hand:P1"]["cards"][1])
    elsewhere = t.short(t.zones["pool"]["cards"][0])
    errors = []
    for ref in (in_hand, elsewhere):
        with pytest.raises(TableError) as e:
            t.apply({"op": "move", "card": ref, "from": "hand:P1", "to": "played:P2", "by": "P2"})
        errors.append(str(e.value))
    assert errors[0] == errors[1]  # same answer whether the card is there or not
    # 'top' always works, and the referee may name anything
    t.apply({"op": "move", "card": "top", "from": "deck", "to": "hand:P2", "by": "P2"})
    t.apply({"op": "move", "card": in_hand, "from": "hand:P1", "to": "played:P1", "by": "referee"})


def test_commit_is_one_hidden_entry(tables):
    t = new_table(tables)
    before = len(t.log)
    t.commit("P1", "bid", "reserve:P1", tokens={"army": 3})
    t.commit("P3", "bid", "reserve:P3", tokens={})  # bidding nothing looks the same to others
    assert len(t.log) == before + 2
    for e in t.log[-2:]:
        seen = t.entry_for(e, "P2")
        assert seen["tokens"] is None and seen["cards"] is None
    assert t.entry_for(t.log[-2], "P1")["tokens"] == {"army": 3}
    # the reserve a pending commit came from is hidden from others, not from the owner
    assert t.view("P2")["zones"]["reserve:P1"]["tokens"] is None
    assert t.view("P2")["zones"]["influence:P1"]["tokens"] == {}
    assert t.view("P1")["zones"]["reserve:P1"]["tokens"] == {"army": 2, "diplomat": 2}
    assert t.view("P2")["pending_commits"] == {"bid": ["P1", "P3"]}

    t.commit("P2", "bid", "reserve:P2", tokens={"diplomat": 1})
    t.reveal("referee", "bid")
    v = t.view("P3")
    assert v["zones"]["bid:P1"]["tokens"] == {"army": 3}
    assert v["zones"]["reserve:P1"]["tokens"] == {"army": 2, "diplomat": 2}
    assert v["pending_commits"] == {}

    # next round: the bid zone must be emptied before it is used again
    with pytest.raises(TableError):
        t.commit("P1", "bid", "reserve:P1", tokens={"army": 1})
    t.apply({"op": "tokens", "kind": "army", "n": 3, "from": "bid:P1", "to": "supply", "by": "P1"})
    t.commit("P1", "bid", "reserve:P1", tokens={"army": 1})
    assert t.view("P2")["zones"]["bid:P1"]["tokens"] is None


def test_card_moves_logged_only_to_those_who_saw_them(tables):
    t = new_table(tables)
    e = t.apply({"op": "move", "card": "top", "from": "deck", "to": "hand:P1", "by": "P1"})
    assert t.entry_for(e, "P1")["card"] == e["card"]
    assert t.entry_for(e, "P2")["card"] is None
    e = t.apply({"op": "move", "card": "top", "from": "hand:P1", "to": "played:P1", "by": "P1"})
    assert t.entry_for(e, "P2")["card"] == e["card"]


def test_failed_move_changes_nothing(tables):
    t = new_table(tables)
    before = json.dumps(t.zones, sort_keys=True)
    with pytest.raises(TableError):
        t.commit("P1", "bid", "reserve:P1", tokens={"army": 9})
    with pytest.raises(TableError):
        t.apply({"op": "tokens", "kind": "army", "n": 9, "from": "reserve:P1", "to": "supply", "by": "P1"})
    assert json.dumps(t.zones, sort_keys=True) == before
    assert len(t.log) == len(store.load(store.table_dir("t")).log)


def test_unknown_actor_and_zone():
    t = Table({"seats": ["P1"], "seed": 0, "name": "x", "game": "g"})
    with pytest.raises(TableError):
        t.apply({"op": "zone", "zone": "a", "visibility": "public", "by": "P9"})
    with pytest.raises(TableError):
        t.apply({"op": "zone", "zone": "a", "visibility": "sideways", "by": "referee"})
    with pytest.raises(TableError):
        t.apply({"op": "shuffle", "zone": "nope", "by": "referee"})


# ------------------------------------------------------------------ rules text


def test_printable_markdown_drops_design_notes_and_rule_cards():
    text = (load_game("imperion").root / "rules.md").read_text()
    out = printable_markdown(text)
    assert "[!design]" not in out and "```rule-card" not in out
    assert "## Game setup" in out and "## Clarifications" in out
    assert extract_rule_cards(text)


# ------------------------------------------------------------------ command line


def test_cli_round(tables, capsys):
    def run(*args):
        assert cli.main(["table", *args]) == 0
        return capsys.readouterr().out

    run("new", "imperion", "--players", "2", "--name", "c", "--seed", "2")
    assert "You are P1" in run("view", "c", "--seat", "P1")
    run("move", "c", "--by", "P1", "--tag", "play_card", "top", "hand:P1", "played:P1")
    run("commit", "c", "--by", "P1", "--tag", "bid", "bid", "--from", "reserve:P1", "--tokens", "army=2")
    assert cli.main(["table", "reveal", "c", "--by", "referee", "bid"]) == 1  # P2 has not bid
    capsys.readouterr()
    run("commit", "c", "--by", "P2", "bid", "--from", "reserve:P2", "--tokens", "army=0")
    assert "bid:P1: army 2" in run("reveal", "c", "--by", "referee", "bid")
    run("note", "c", "--by", "referee", "--kind", "ruling", "Paid", "armies", "go", "to", "the", "supply")
    log = run("log", "c", "--seat", "P2", "--notes")
    assert "ruling: Paid armies go to the supply" in log
    out = run("replay", "c")
    assert "Replay" in (store.table_dir("c") / "replay.html").read_text() and out.strip()


@pytest.mark.parametrize("n", [1, 2, 6])
def test_failed_token_moves_say_nothing_about_a_pending_bid(tables, n):
    t = new_table(tables)
    t.commit("P1", "bid", "reserve:P1", tokens={"army": 3})
    errors = []
    for op in ({"op": "tokens", "kind": "army", "n": n, "from": "reserve:P1", "to": "supply", "by": "P2"},
               {"op": "commit", "name": "x", "from": "reserve:P1", "tokens": {"army": n}, "by": "P2"}):
        with pytest.raises(TableError) as e:
            t.apply(op)
        errors.append(str(e.value))
    assert all("3" not in m and "2 army" not in m for m in errors)
    # the same refusal whatever the hidden balance and whether n would fit
    other = new_table(tables, name=f"o{n}")
    other.commit("P1", "bid", "reserve:P1", tokens={})
    with pytest.raises(TableError) as e:
        other.apply({"op": "tokens", "kind": "army", "n": n, "from": "reserve:P1", "to": "supply", "by": "P2"})
    assert str(e.value) == errors[0]


def test_commit_size_hidden_until_reveal(tables):
    views = []
    for k, cards in enumerate(([], None)):
        t = new_table(tables, name=f"s{k}")
        hand = t.zones["hand:P2"]["cards"]
        picked = [t.short(c) for c in hand[:2]] if cards is None else []
        t.commit("P2", "play", "hand:P2", cards=picked)
        v = t.view("P1")["zones"]
        assert v["play:P2"]["count"] is None and v["play:P2"]["cards"] is None
        assert v["hand:P2"]["count"] is None and v["hand:P2"]["cards"] is None
        assert t.view("P2")["zones"]["hand:P2"]["count"] == 6 - len(picked)
        views.append(json.dumps({n: v[n] for n in ("play:P2", "hand:P2")}, sort_keys=True))
    assert views[0] == views[1]  # an empty commit and a two-card commit look the same
    t.reveal("referee", "play")
    assert t.view("P1")["zones"]["hand:P2"]["count"] == 4


def test_tokens_before_a_commit_stay_public(tables):
    views = []
    for k, (first, second) in enumerate(((1, 0), (3, 1))):
        t = new_table(tables, name=f"b{k}")
        t.commit("P2", "bid", "reserve:P2", tokens={"army": first})
        t.commit("P2", "extra", "reserve:P2", tokens={"army": second})  # the count was hidden then
        v = t.view("P1")["zones"]
        assert v["reserve:P2"]["tokens"] is None
        assert v["reserve:P2"]["tokens_before"] == {"army": 5, "diplomat": 2}
        assert t.view("P2")["zones"]["reserve:P2"]["tokens_before"] is None  # the owner sees all
        views.append(json.dumps(v, sort_keys=True))
        text = view_text(t, "P1", store.card_info(load_game("imperion")))
        assert "army 5, diplomat 2 before the commit" in text
    assert views[0] == views[1]  # different bids, the same view
    for name in ("bid", "extra"):
        t.apply({"op": "reveal", "name": name, "by": "referee"})
    assert t.view("P1")["zones"]["reserve:P2"]["tokens"] == {"army": 1, "diplomat": 2}
    assert t.view("P1")["zones"]["reserve:P2"]["tokens_before"] is None


def test_tokens_before_needs_a_source_others_saw(tables):
    t = new_table(tables)
    t.commit("P2", "stash", "reserve:P2", tokens={"army": 4})  # private while unrevealed
    t.commit("P2", "bid", "stash:P2", tokens={"army": 1})
    t.apply({"op": "reveal", "name": "stash", "by": "referee"})
    v = t.view("P1")["zones"]["stash:P2"]
    assert v["tokens"] is None and v["tokens_before"] is None  # P1 never saw the 4


def test_json_view_ids_work_for_moves(tables, capsys):
    store.create("imperion", 2, name="j", seed=2)
    assert cli.main(["table", "view", "j", "--seat", "P1", "--json"]) == 0
    v = json.loads(capsys.readouterr().out)
    card = v["zones"]["hand:P1"]["cards"][0]
    assert ":" in card["id"]
    assert cli.main(["table", "move", "j", "--by", "P1", card["id"], "hand:P1", "played:P1"]) == 0
    t = store.load(store.table_dir("j"))
    assert t.short(t.zones["played:P1"]["cards"][0]) == card["id"]


def test_other_seats_cannot_touch_an_unrevealed_commit(tables):
    errors = {}
    for k, picked in enumerate((0, 1)):
        t = new_table(tables, name=f"u{k}")
        cards = [t.short(c) for c in t.zones["hand:P1"]["cards"][:picked]]
        t.commit("P1", "play", "hand:P1", cards=cards)
        pool_card = t.short(t.zones["pool"]["cards"][0])
        tries = [
            {"op": "move", "card": "top", "from": "play:P1", "to": "played:P2", "by": "P2"},
            {"op": "move", "card": pool_card, "from": "play:P1", "to": "played:P2", "by": "P2"},
            {"op": "move", "card": "top", "from": "hand:P1", "to": "played:P2", "by": "P2"},
            {"op": "move", "card": pool_card, "from": "pool", "to": "play:P1", "by": "P2"},
        ]
        for i, op in enumerate(tries):
            with pytest.raises(TableError) as e:
                t.apply(op)
            errors.setdefault(i, set()).add(str(e.value))
        t.apply({"op": "move", "card": "top", "from": "deck", "to": "hand:P1", "by": "P1"})  # owner may
    assert all(len(msgs) == 1 for msgs in errors.values())  # empty and one-card commits look the same


def test_named_card_from_empty_hidden_zone_gives_the_usual_refusal(tables):
    t = new_table(tables)
    pool_card = t.short(t.zones["pool"]["cards"][0])
    msgs = []
    for _ in range(2):
        with pytest.raises(TableError) as e:
            t.apply({"op": "move", "card": pool_card, "from": "hand:P1", "to": "played:P2", "by": "P2"})
        msgs.append(str(e.value))
        while t.zones["hand:P1"]["cards"]:
            t.apply({"op": "move", "card": "top", "from": "hand:P1", "to": "deck", "by": "referee"})
    assert msgs[0] == msgs[1] and "only take" in msgs[0]


def test_commit_rejects_negative_tokens_and_repeated_cards(tables):
    t = new_table(tables)
    with pytest.raises(TableError):
        t.commit("P1", "bid", "reserve:P1", tokens={"army": -2})
    card = t.short(t.zones["hand:P1"]["cards"][0])
    with pytest.raises(TableError):
        t.commit("P1", "play", "hand:P1", cards=[card, card])
    assert t.zones["reserve:P1"]["tokens"] == {"army": 5, "diplomat": 2}


def test_cli_errors_and_empty_zones(tables, capsys):
    assert cli.main(["table", "new", "imperion", "--players", "5", "--name", "x"]) == 1
    out = capsys.readouterr()
    assert "error: Imperion is for 2 to 4 players" in out.out + out.err
    store.create("imperion", 2, name="e", seed=1)
    assert cli.main(["table", "log", "e", "--seat", "p1"]) == 1
    capsys.readouterr()
    with store.locked(store.table_dir("e")) as t:
        while t.zones["hand:P1"]["cards"]:
            t.apply({"op": "move", "card": "top", "from": "hand:P1", "to": "played:P1", "by": "P1"})
    assert cli.main(["table", "view", "e", "--seat", "P2"]) == 0
    assert "hand:P1 [private, P1]: 0 cards" in capsys.readouterr().out


def test_commit_name_cannot_take_over_a_zone(tables):
    t = new_table(tables)
    card = t.short(t.zones["hand:P1"]["cards"][0])
    for name in ("played", "hand"):
        with pytest.raises(TableError):
            t.commit("P1", name, "hand:P1", cards=[card])
    assert t.zones["played:P1"]["visibility"] == "public"
    with pytest.raises(TableError):
        t.apply({"op": "visibility", "zone": "pool", "visibility": "private", "by": "referee"})


def test_printable_markdown_drops_nested_design_notes():
    text = "# R\n\n- Play a card.\n\n  > [!design]\n  > Secret.\n\n  ```rule-card\n  id: x\n  ---\n  y\n  ```\n- Draw.\n"
    out = printable_markdown(text)
    assert "Secret" not in out and "rule-card" not in out
    assert "Play a card." in out and "Draw." in out


def test_card_fields_accept_bare_column_declarations(monkeypatch):
    game = load_game("imperion")
    comp = next(iter(game.components.values()))
    monkeypatch.setattr(store, "load_setup", lambda g: None)
    monkeypatch.setitem(comp.config, "columns", {"name": None, "flavor": None})
    assert store.card_fields(game)[comp.name] == ["name"]
    monkeypatch.setitem(comp.config, "columns", None)
    assert store.card_fields(game)[comp.name] == []


# ------------------------------------------------------------------ readable text


def _won(t, seat, land_pile, pool_card=None):
    t.apply({"op": "move", "card": "top", "from": land_pile, "to": f"influence:{seat}", "by": seat})
    card = pool_card or t.short(t.zones["pool"]["cards"][0])
    t.apply({"op": "move", "card": card, "from": "pool", "to": f"influence:{seat}", "by": seat})


def test_view_groups_mixed_zones_by_kind_with_counts(tables):
    from cardkit.table.render import view_text

    t = new_table(tables)
    _won(t, "P1", "lands")
    _won(t, "P1", "lands")
    text = view_text(t, "P2", store.card_info(load_game("imperion")))
    block = text[text.index("influence:P1"):text.index("reserve:P1")]
    assert "land cards (2):" in block and "population cards (2):" in block
    order = [c for c in load_game("imperion").components if c in ("land_card", "population_card")]
    first, second = (k.replace("_", " ") + "s" for k in order)
    assert block.index(first) < block.index(second)  # game.yaml order
    # a zone of one kind stays a plain list
    pool = text[text.index("pool ["):text.index("land_deck")]
    assert "cards (" not in pool


def test_imperion_hooks_describe_cards_and_count_influence(tables):
    from cardkit.table.render import view_text

    t = new_table(tables)
    _won(t, "P1", "lands")
    info = store.card_info(load_game("imperion"))
    land = t.zones["influence:P1"]["cards"][1]
    assert info.describe(t, land).startswith(f"{t.short(land)}: ")
    empire = info.row(t, land)["empire"]
    assert f"{empire} land; set " in info.describe(t, land) and "-> 1 influence" in info.describe(t, land)
    pop = t.zones["influence:P1"]["cards"][0]
    row = info.row(t, pop)
    assert f"{row['empire']} {row['population']}, power {row['power']}" in info.describe(t, pop)

    text = view_text(t, "P2", info)
    counts = ", ".join(f"{e} {int(e == empire)}" for e in ("Egypt", "Greece", "Persia"))
    assert f"(lands 1: {counts} | population 1: " in text
    # another seat's hand is hidden, so it gets no summary; the owner's does
    hand = text[text.index("hand:P1"):text.index("played:P1")]
    assert "population" not in hand
    own = view_text(t, "P1", info)
    assert "(population 6: " in own[own.index("hand:P1"):own.index("played:P1")]
    # log lines use the same card text
    assert f"{empire} land; set " in cli_log_line(t, info)


def cli_log_line(t, info):
    from cardkit.table.render import entry_text

    return entry_text(t, t.log[-2], "P2", info)


def test_cards_without_hooks_list_their_fields(tables):
    from cardkit.table.render import CardInfo

    t = new_table(tables)
    info = CardInfo(load_game("imperion"), {"population_card": ["name", "power"]})
    c = t.zones["pool"]["cards"][0]
    row = info.row(t, c)
    assert info.describe(t, c) == f"{t.short(c)} (name: {row['name']}, power: {row['power']})"
    assert info.summary(t, "influence:P1", [c]) is None


def test_mixed_piles_keep_their_order_unless_grouped(tables):
    from cardkit.table.render import view_text

    t = new_table(tables)
    info = store.card_info(load_game("imperion"))
    # interleave a land between population cards in the public pool
    t.apply({"op": "move", "card": "top", "from": "lands", "to": "pool", "by": "referee"})
    t.apply({"op": "move", "card": "top", "from": "deck", "to": "pool", "by": "referee"})
    pool = t.zones["pool"]["cards"]
    text = view_text(t, "P2", info)
    block = text[text.index("pool ["):text.index("land_deck")]
    assert "land card 1" in block and "population cards 4" in block
    assert "in pile order, top first" in block
    listed = [line.split(": ")[0].strip("- ") for line in block.splitlines()[2:]]
    assert listed == [t.short(c) for c in pool]  # the order 'top' and 'bottom' use
    taken = t.apply({"op": "move", "card": "top", "from": "pool", "to": "influence:P2", "by": "P2"})
    assert t.short(taken["card"]) == listed[0]
    assert "cards (" not in block  # not grouped: pool is not in GROUPED_ZONES


def test_retired_cards_still_render(tables, monkeypatch):
    from cardkit.table.render import view_text

    t = new_table(tables)
    _won(t, "P1", "lands")
    land = t.zones["influence:P1"]["cards"][1]
    info = store.card_info(load_game("imperion"))
    del info.rows["land_card"][t.cards[land]["id"]]  # the design left the CSV after this game
    assert info.describe(t, land) == f"{t.short(land)} (not in the game's data)"
    text = view_text(t, "P2", info)
    block = text[text.index("influence:P1"):text.index("reserve:P1")]
    assert "(not in the game's data)" in block and "(lands " not in block  # summary skipped


# ------------------------------------------------------------------ the human seat


def test_wait_returns_on_a_move_by_the_seat(tables, capsys):
    import threading

    new_table(tables, name="w")
    path = store.table_dir("w")
    seq = len(store.load(path).log)

    def later():
        import time

        time.sleep(0.3)
        with store.locked(path) as t:
            t.apply({"op": "note", "text": "hello", "by": "referee"})
        time.sleep(0.3)
        with store.locked(path) as t:
            card = t.short(t.zones["hand:P1"]["cards"][0])
            t.apply({"op": "move", "card": card, "from": "hand:P1", "to": "played:P1", "by": "P1"})

    threading.Thread(target=later).start()
    assert cli.main(["table", "wait", "w", "--by", "P1", "--timeout", "10", "--interval", "0.05"]) == 0
    out = capsys.readouterr().out
    assert "referee note: hello" in out and "P1 moves population_card:" in out  # both, in order
    assert out.index("hello") < out.index("P1 moves")
    assert f"seq {seq + 2}" in out
    # nothing new: times out with exit 1
    assert cli.main(["table", "wait", "w", "--timeout", "0.2", "--interval", "0.05"]) == 1
    # --after catches a move made before the wait started; --op commit skips a move, not a note
    capsys.readouterr()
    with store.locked(path) as t:
        card = t.short(t.zones["hand:P1"]["cards"][0])
        t.apply({"op": "move", "card": card, "from": "hand:P1", "to": "played:P1", "by": "P1"})
    wait = ["table", "wait", "w", "--by", "P1", "--op", "commit", "--timeout", "0.2", "--interval", "0.05"]
    assert cli.main(wait + ["--after", str(seq + 2)]) == 1
    with store.locked(path) as t:
        t.apply({"op": "note", "text": "a question", "by": "P1"})
    assert cli.main(wait + ["--after", str(seq + 2)]) == 0
    out = capsys.readouterr().out
    assert out.index("P1 moves") < out.index("a question") and f"seq {seq + 4}" in out
    # a line still being written is not read yet
    with open(path / "log.jsonl", "a") as f:
        f.write('{"op": "note", "te')
    assert len(store.read_log(path)) == seq + 4


def test_seat_page_state_shows_only_what_the_seat_sees(tables):
    from cardkit.table.serve import Seat

    t = new_table(tables, name="s")
    path = store.table_dir("s")
    p1 = Seat(path, "P1").state()
    assert p1["seat"] == "P1" and p1["seq"] == len(t.log)
    own = p1["zones"]["hand:P1"]["cards"]
    assert all("ref" in c and c["img"].startswith("/png/population_card/") for c in own)
    assert p1["zones"]["hand:P1"]["summary"].startswith("population 6: ")
    other = p1["zones"]["hand:P2"]
    assert other["cards"] is None or all("back" in c for c in other["cards"])
    assert all("back" in c for c in p1["zones"]["deck"]["cards"])
    hidden = {t.short(c) for c in t.zones["hand:P2"]["cards"] + t.zones["deck"]["cards"]}
    import re

    text = json.dumps(p1)
    assert not any(re.search(re.escape(ref) + r"(?!\d)", text) for ref in hidden)
    spectator = Seat(path, None).state()
    assert all("ref" in c for c in spectator["zones"]["hand:P2"]["cards"])


def test_seat_page_shows_the_referees_prompt_until_the_seat_moves(tables):
    from cardkit.table.serve import Seat

    new_table(tables, name="p")
    path = store.table_dir("p")
    with store.locked(path) as t:
        t.apply({"op": "note", "kind": "prompt", "to": "P1", "text": "P1, play a card", "by": "referee"})
        t.apply({"op": "note", "kind": "info", "text": "P2 waits", "by": "referee"})
    assert Seat(path, "P1").state()["prompt"]["text"] == "P1, play a card"
    assert Seat(path, "P2").state()["prompt"] is None
    Seat(path, "P1").act("note", {"text": "a question"})
    assert Seat(path, "P1").state()["prompt"] is None


def test_seat_page_gets_the_prompts_legal_moves_with_page_card_refs(tables):
    from cardkit.table.serve import Seat

    new_table(tables, name="legal")
    path = store.table_dir("legal")
    with store.locked(path) as t:
        pile = top_public(t)
        card = t.zones["hand:P1"]["cards"][0]
        short, land = t.short(card), t.short(t.zones[pile]["cards"][0])
        t.apply({"op": "note", "kind": "prompt", "to": "P1", "text": "P1, play a card", "by": "referee",
                 "legal": {"moves": [{"card": card, "from": "hand:P1", "to": "played:P1"},
                                     {"card": "top", "from": "deck", "to": "influence:P1"},
                                     {"card": "top", "from": pile, "to": "influence:P1"}],
                           "notes": ["keep"]}})
    legal = Seat(path, "P1").state()["prompt"]["legal"]
    assert legal["moves"][0]["card"] == short
    assert legal["moves"][1]["card"] == "top"  # the deck's top is face down: the page calls it "top"
    assert legal["moves"][2]["card"] == land  # a land pile's top is face up: the page shows its id
    assert legal["notes"] == ["keep"]


def test_seat_page_moves_as_its_seat(tables):
    from cardkit.table.serve import Seat

    t = new_table(tables, name="m")
    path = store.table_dir("m")
    seat = Seat(path, "P1")
    card = t.short(t.zones["hand:P1"]["cards"][0])
    lines = seat.act("move", {"card": card, "from": "hand:P1", "to": "played:P1", "tag": "play_card"})
    assert lines and lines[0].endswith("[play_card]")
    seat.act("commit", {"name": "bid", "from": "reserve:P1", "tokens": {"army": 2, "diplomat": 0}})
    seat.act("note", {"text": "is a tie broken by power?"})
    after = store.load(path)
    assert after.log[-3]["by"] == "P1" and after.zones["bid:P1"]["tokens"] == {"army": 2}
    assert after.log[-1]["kind"] == "question"
    # the seat cannot touch another seat's hand, and the spectator cannot move at all
    with pytest.raises(TableError):
        other = t.short(t.zones["hand:P2"]["cards"][0])
        seat.act("move", {"card": other, "from": "hand:P2", "to": "played:P1"})
    with pytest.raises(TableError):
        Seat(path, None).act("note", {"text": "hi"})
    with pytest.raises(TableError):
        Seat(path, "P9")


def test_seat_page_serves_over_http(tables):
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer

    from cardkit.table.serve import Handler, Seat

    t = new_table(tables, name="h")
    path = store.table_dir("h")
    handler = type("H", (Handler,), {"seat": Seat(path, "P2")})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        assert b"<title>" in urllib.request.urlopen(base + "/").read()
        state = json.loads(urllib.request.urlopen(base + "/api/state").read())
        assert state["seat"] == "P2"
        card = t.short(t.zones["hand:P2"]["cards"][0])
        move = json.dumps({"card": card, "from": "hand:P2", "to": "played:P2"}).encode()

        def post(content_type="application/json"):
            return urllib.request.urlopen(urllib.request.Request(
                base + "/api/move", method="POST", data=move, headers={"Content-Type": content_type}))

        with pytest.raises(urllib.error.HTTPError) as err:  # a form post from another site
            post("text/plain")
        assert err.value.code == 415
        assert json.loads(post().read())["ok"]
        with pytest.raises(urllib.error.HTTPError) as err:  # the card is gone now
            post()
        assert err.value.code == 400 and "error" in json.loads(err.value.read())
        # a long poll answers as soon as the log grows
        seq = state["seq"] + 1
        threading.Timer(0.3, lambda: Seat(path, "P1").act("note", {"text": "x"})).start()
        later = json.loads(urllib.request.urlopen(f"{base}/api/state?since={seq}", timeout=10).read())
        assert later["seq"] == seq + 1
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(base + "/png/../table.json")
    finally:
        server.shutdown()


def test_wait_for_a_prompt_shows_only_what_the_seat_sees(tables, capsys):
    t = new_table(tables, name="w")
    path = store.table_dir("w")
    hidden = t.zones["hand:P2"]["cards"][0]
    with store.locked(path) as tt:
        tt.apply({"op": "move", "card": hidden, "from": "hand:P2", "to": "influence:P2", "by": "referee"})
        tt.apply({"op": "move", "card": "top", "from": "deck", "to": "hand:P2", "by": "referee"})
        tt.apply({"op": "note", "kind": "prompt", "to": "P1", "text": "P1, play a card", "by": "referee"})
    assert cli.main(["table", "wait", "w", "--prompt", "P1", "--timeout", "1"]) == 0
    out = capsys.readouterr().out
    drawn = store.load(path).zones["hand:P2"]["cards"][0]
    assert "YOUR TURN: P1, play a card" in out and t.short(drawn) not in out
    assert cli.main(["table", "wait", "w", "--prompt", "P2", "--timeout", "0.2"]) == 1  # not P2's turn
    capsys.readouterr()
    card = t.zones["hand:P1"]["cards"][0]
    with store.locked(path) as tt:
        tt.apply({"op": "move", "card": card, "from": "hand:P1", "to": "played:P1", "by": "P1"})
    assert cli.main(["table", "wait", "w", "--prompt", "P1", "--timeout", "0.2"]) == 1  # answered
    with store.locked(path) as tt:
        tt.apply({"op": "note", "kind": "score", "text": "Game over.", "by": "referee"})
    assert cli.main(["table", "wait", "w", "--prompt", "P1", "--timeout", "1"]) == 0
    assert "THE GAME IS OVER." in capsys.readouterr().out


def test_page_log_lines_read_as_words_and_mark_bookkeeping():
    """The page's log: cards by name, zones in words, bookkeeping marked minor (agent game 8)."""
    from cardkit.table.render import entry_line

    t = store.load(Path("games/imperion/playtests/2026-12-13-agent-game-8"))
    info = store.card_info(load_game("imperion"))
    lines = {e["seq"]: entry_line(t, e, "P1", info) for e in t.log}
    by_op = lambda op, **kw: [lines[e["seq"]] for e in t.log if e["op"] == op
                              and all(e.get(k) == v for k, v in kw.items())]
    assert all(ln["minor"] for ln in by_op("tokens", by="referee") + by_op("reveal") + by_op("note", kind="prompt"))
    hidden = by_op("commit", by="P2")  # a player's own move, though P1 can't see the amount
    assert hidden and not any(ln["minor"] for ln in hidden) and all("(hidden)" in ln["text"] for ln in hidden)
    rounds = [ln for ln in by_op("note", kind="info", by="referee") if ln["text"].startswith("Round ")]
    assert len(rounds) == 6 and not any(ln["minor"] for ln in rounds)
    takes = [ln for ln in by_op("move", by="P1") if "→ P1's influence" in ln["text"]]
    assert takes and not any(ln["minor"] or "population_card:" in ln["text"] or "[" in ln["text"] for ln in takes)


def test_page_log_without_card_text_has_no_ids_and_a_players_reveal_shows(tables):
    from cardkit.table.render import CardInfo, entry_line

    t = new_table(tables)
    info = CardInfo(load_game("imperion"), {"population_card": ["name", "power"]})
    c = t.zones["pool"]["cards"][0]
    row = info.row(t, c)
    e = t.apply({"op": "move", "card": c, "from": "pool", "to": "influence:P1", "by": "P1"})
    line = entry_line(t, e, "P2", info)
    assert line["text"] == f"P1: pool → P1's influence: {row['name']}, {row['power']}" and not line["minor"]
    e = t.apply({"op": "visibility", "zone": "hand:P1", "visibility": "public", "by": "P1"})
    assert entry_line(t, e, "P2", info) == {"seq": e["seq"], "text": "P1 makes P1's hand public", "minor": False}
