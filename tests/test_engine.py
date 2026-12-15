"""Imperion's engine (games/imperion/engine.py) and `cardkit simulate`."""

import json
import re

import pytest

from cardkit import cli
from cardkit.project import load_game
from cardkit.simulate import load_engine
from cardkit.table import store
from cardkit.table.core import Table

@pytest.fixture(scope="module")
def game():
    return load_game("imperion")


@pytest.fixture(scope="module")
def eng(game):
    return load_engine(game)


def test_new_game_deals_as_the_table_does(game, eng, tables):
    state = eng.new_game(game, 3, seed=1213)
    t = store.load(store.create("imperion", 3, name="d", seed=1213))
    assert state.hands == {s: t.zones[f"hand:{s}"]["cards"] for s in t.seats}
    assert state.deck == t.zones["deck"]["cards"] and state.pool == t.zones["pool"]["cards"]


@pytest.fixture
def tables(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "TABLES_DIR", tmp_path / "table")
    return tmp_path


def scripted(answers: dict, fallback):
    """An agent that answers from {(seat, kind): option}, else asks the fallback."""
    def agent(state, seat, kind, options):
        a = answers.get((seat, kind))
        if callable(a):
            a = a(state, options)
        return a if a is not None else fallback(state, seat, kind, options)
    return agent


def first(state, seat, kind, options):
    return options[0]


def test_diplomat_with_no_face_up_land_of_its_empire_is_kept(game, eng):
    state = eng.new_game(game, 3, seed=5)
    e = state.cards[state.hands["P2"][0]].empire
    other = [c for c in state.cards if c.startswith("land_card") and state.cards[c].empire != e]
    state.land_deck = [c for c in state.land_deck + state.market if c not in other[:3]]
    state.market = other[:3]
    agent = scripted({("P2", "play"): state.hands["P2"][0], ("P2", "bid"): ("diplomat", 1)}, first)
    eng.play_round(state, {s: agent for s in state.seats})
    assert state.tokens["P2"]["diplomat"] == 2  # nothing to spend it on


def test_bonuses_chain_and_tokens_are_unlimited(game, eng):
    state = eng.new_game(game, 3, seed=5)
    farmers = [c for c, v in state.cards.items() if getattr(v, "symbol", "") == "farmer"]
    state.pops["P1"] = [farmers[0]]
    state.deck = [farmers[2], farmers[3]] + [c for c in state.deck if c not in farmers[2:4]]
    state.supply["army"] = 1
    eng._add_pop(state, "P1", farmers[1], first)  # pair -> draws a farmer (3rd), no pair
    assert state.pops["P1"] == farmers[:3]
    eng._add_pop(state, "P1", farmers[4], first)  # 4th farmer: pair -> draws again
    assert len(state.pops["P1"]) == 5
    soldiers = [c for c, v in state.cards.items() if getattr(v, "symbol", "") == "soldier"]
    eng._add_pop(state, "P1", soldiers[0], first)
    eng._add_pop(state, "P1", soldiers[1], first)
    assert state.tokens["P1"]["army"] == 7  # 2 armies, though the box had 1 left


def test_rewards_go_in_bid_order_and_the_next_turn_to_the_winner(game, eng):
    state = eng.new_game(game, 3, seed=5)
    state.tokens["P3"]["diplomat"] = 1
    picks = []

    def agent(state, seat, kind, options):
        if kind == "bid":
            return {"P1": ("army", 1), "P2": ("army", 0), "P3": ("diplomat", 1)}[seat]
        if kind == "pool":
            picks.append(seat)
        return options[0]

    r = eng.play_round(state, {s: agent for s in state.seats})
    power = {s: state.cards[c].power for s, c in r["played"].items()}
    assert r["winner"] == "P1"
    assert picks == ["P1"] + sorted(["P2", "P3"], key=lambda s: -power[s])  # a diplomat ranks as zero armies
    assert state.seats[state.first] == "P1"


def test_simulate_runs_and_repeats(capsys):
    args = ["simulate", "imperion", "-n", "20", "--bots", "greedy,cheap,random", "--json"]
    assert cli.main(args) == 0
    a = json.loads(capsys.readouterr().out)
    assert cli.main(args) == 0
    assert json.loads(capsys.readouterr().out)["seats"] == a["seats"]  # same seeds, same games
    assert abs(sum(s["win rate"] for s in a["seats"].values()) - 1) < 1e-9
    assert set(a["features"]) >= {"hand power"}
    hand = a["cards"]["starting hand"]
    assert abs(sum(c["held"] for c in hand.values()) - 18) < 1e-9  # 6 cards to each of 3 seats
    assert all(c["mean points"] >= 1 for c in a["cards"]["lands taken"].values())
    assert cli.main(["simulate", "imperion", "-n", "50"]) == 0
    out = capsys.readouterr().out
    assert "Seats (a fair share is 33%)" in out and "lands taken: how often a seat had it" in out


def test_the_winners_land_is_in_influence_before_its_pool_pick(game, eng):
    state = eng.new_game(game, 3, seed=3)
    seen = {}

    def agent(state, seat, kind, options):
        if kind == "bid":
            return ("army", 2) if seat == "P1" else ("army", 0)
        if kind == "pool" and seat == "P1":
            seen["lands"] = list(state.lands["P1"])
        return options[0]

    r = eng.play_round(state, {s: agent for s in state.seats})
    assert seen["lands"] == [iid for kind, iid in r["took"]["P1"] if kind == "land"] != []


def test_a_feature_tied_for_every_seat_counts_at_the_fair_share(game, eng, monkeypatch):
    from cardkit.simulate import run

    def tied(game, players, seed, bots):
        return {"scores": {"P1": 10, "P2": 9, "P3": 8},
                "features": {s: {"diplomat lands": 3} for s in ("P1", "P2", "P3")}, "events": {}}

    monkeypatch.setattr(eng, "simulate", tied)
    f = run(game, 3, 3, ["greedy"])["features"]["diplomat lands"]
    assert f["win rate, highest"] == pytest.approx(1 / 3) and f["win rate, lowest"] == pytest.approx(1 / 3)


@pytest.mark.parametrize("players", [3, 4])
def test_the_standard_deal_gives_each_hand_the_same_tiers(game, eng, players):
    state = eng.new_game(game, players, seed=7)
    every = sorted([c for h in state.hands.values() for c in h] + state.pool + state.deck)
    assert every == sorted(state.cards[c].iid for c in state.cards if c.startswith("population_card"))
    assert len(state.pool) == players
    tiers = [tuple(sorted(state.cards[c].power > 15 for c in h)) for h in state.hands.values()]
    assert len(set(tiers)) == 1  # the same tiers in every hand: 1-15 and 16-30
    assert (tiers[0].count(False), tiers[0].count(True)) == ((3, 3) if players == 3 else (3, 2))


def test_no_seat_sees_a_bid_before_the_reveal(game, eng):
    state = eng.new_game(game, 3, seed=5)
    seen = []

    def agent(state, seat, kind, options):
        if kind == "bid":
            seen.append(dict(state.bids))
        return options[-1] if kind == "bid" else options[0]

    eng.play_round(state, {s: agent for s in state.seats})
    assert seen == [{}, {}, {}]


def test_simulate_needs_at_least_one_game_and_has_no_variants():
    with pytest.raises(SystemExit):
        cli.main(["simulate", "imperion", "-n", "0"])
    with pytest.raises(SystemExit):
        cli.main(["simulate", "imperion", "-n", "1", "--variant", "original"])


def test_table_new_deals_as_new_game(game, eng, tmp_path, monkeypatch):
    monkeypatch.setattr(store, "TABLES_DIR", tmp_path)
    t = store.load(store.create("imperion", 3, name="t", seed=9))
    st = eng.new_game(game, 3, seed=9)
    assert {s: t.zones[f"hand:{s}"]["cards"] for s in t.seats} == st.hands
    assert t.zones["deck"]["cards"] == st.deck and t.zones["pool"]["cards"] == st.pool


def test_the_runner_plays_a_person_and_bots_on_a_table(game, eng, tmp_path, monkeypatch):
    """P1 is a person: a thread answers each prompt with a move, as the page would, once
    with a wrong move first. At the end the table is the engine's game, move for move."""
    import random
    import threading

    monkeypatch.setattr(store, "TABLES_DIR", tmp_path)
    path = store.create("imperion", 3, name="t", seed=4)
    runner = eng.TableRunner(path, game, {"P2": "greedy", "P3": "cheap"}, poll=0.005, out=lambda s: None)
    me, done, wrong = eng.GreedyBot(random.Random(1)), threading.Event(), []

    def person():
        seen = 0
        while not done.is_set():
            log = store.load(path).log
            prompts = [e for e in log if e["op"] == "note" and e.get("kind") == "prompt" and e["seq"] > seen]
            if not prompts or any(e["seq"] > prompts[-1]["seq"] and e.get("by") == "P1" for e in log):
                continue
            p = prompts[-1]
            seen = p["seq"]
            st, text = runner.state, p["text"]
            kind = next(k for k, w in [("play", "play a card"), ("bid", "bid:"), ("land", "you won"),
                                       ("pool", "pool card"), ("diplomat", "spend your diplomat"),
                                       ("noble", "noble pair")] if w in text)
            with store.locked(path) as t:
                a = lambda op, **e: t.apply({"op": op, **e, "by": "P1"})
                if kind == "play" and not wrong:  # first, a move nobody asked for
                    wrong.append(a("move", card="top", **{"from": "deck", "to": "influence:P1"}))
                    continue
                if kind == "play":
                    a("move", card=me(st, "P1", kind, st.hands["P1"]), **{"from": "hand:P1", "to": "played:P1"})
                elif kind == "bid":
                    k, n = me(st, "P1", kind, eng.bid_options(st, "P1"))
                    a("commit", name="bid", tokens={k: n}, cards=[], **{"from": "reserve:P1"})
                elif kind == "land":
                    a("move", card=me(st, "P1", kind, list(st.market)), **{"from": "lands", "to": "influence:P1"})
                elif kind == "pool":
                    a("move", card=me(st, "P1", kind, list(st.pool)), **{"from": "pool", "to": "influence:P1"})
                elif kind == "diplomat":
                    a("note", kind="question", text="keep")
                elif kind == "noble":
                    a("move", card="top", **{"from": "deck", "to": "influence:P1"})

    th = threading.Thread(target=person, daemon=True)
    th.start()
    try:
        st = runner.run()
    finally:
        done.set()
        th.join()
    table = store.load(path)
    assert wrong and any("put back" in e.get("text", "") for e in table.log)
    again = eng.replay(table, game)
    for s in table.seats:
        z = table.zones
        assert sorted(z[f"influence:{s}"]["cards"]) == sorted(st.lands[s] + st.pops[s]) \
            == sorted(again.lands[s] + again.pops[s])
        assert {k: z[f"reserve:{s}"]["tokens"].get(k, 0) for k in ("army", "diplomat")} == st.tokens[s] == again.tokens[s]
    assert z["deck"]["cards"] == st.deck and "Game over" in table.log[-1]["text"]
    running = [e["text"] for e in table.log if e["op"] == "note" and e["text"].startswith("Score after round")]
    assert len(running) == len(st.history) - 1  # every round but the last, which the game-over note scores
    assert all(f"{s} " in running[-1] for s in table.seats) and "from land rows" in running[-1]
    for s in table.seats:  # the game-over note's sum adds up to the total
        total, terms = re.search(rf"{s} ([\d.]+) = (.*?)(?:;|\. )", table.log[-1]["text"]).groups()
        assert float(total) == sum(float(t.split()[0]) for t in terms.split(" + "))


def test_the_runner_resumes_a_table_between_rounds(game, eng, tmp_path, monkeypatch):
    monkeypatch.setattr(store, "TABLES_DIR", tmp_path)
    path = store.create("imperion", 3, name="t", seed=6)
    bots = {"P1": "greedy", "P2": "greedy", "P3": "cheap"}
    eng.TableRunner(path, game, bots, out=lambda s: None).run()
    log = store.read_log(path)
    reveals = [i for i, e in enumerate(log) if e["op"] == "reveal"]
    # cut in round 3, after its first card was played: that play is put back
    cut = next(i for i, e in enumerate(log) if i > reveals[1] and e["op"] == "move" and e["from"].startswith("hand:"))
    with open(path / "log.jsonl", "w") as f:
        f.writelines(json.dumps(e) + "\n" for e in log[:cut + 1])
    runner = eng.TableRunner(path, game, bots, out=lambda s: None)
    assert runner.state.round == 2
    st = runner.run()
    table = store.load(path)
    again = eng.replay(table, game)
    for s in table.seats:
        assert sorted(table.zones[f"influence:{s}"]["cards"]) == sorted(st.lands[s] + st.pops[s]) \
            == sorted(again.lands[s] + again.pops[s])
    assert [r["took"] for r in again.history[:2]] == [r["took"] for r in st.history[:2]]
    with pytest.raises(ValueError):  # bids committed and not revealed: not between rounds
        with store.locked(path) as t:
            t.apply({"op": "commit", "name": "bid", "from": "reserve:P1", "tokens": {}, "cards": [], "by": "P1"})
        eng.TableRunner(path, game, bots, out=lambda s: None)


def test_the_noble_offer_is_what_the_deck_can_give_and_any_tokens(game, eng):
    state = eng.new_game(game, 3, seed=71)
    seat = eng._PersonSeat(None, "P1")
    full = seat.legal(state, "noble", ["farmer", "artisan", "soldier"])
    assert [t["n"] for t in full["tokens"]] == [1, 2] and full["moves"]
    state.supply.update(army=1, diplomat=0)
    state.deck = []
    short = seat.legal(state, "noble", ["farmer", "artisan", "soldier"])
    assert short == {"moves": [], "tokens": [{"kind": "diplomat", "n": 1, "from": "supply", "to": "reserve:P1"},
                                             {"kind": "army", "n": 2, "from": "supply", "to": "reserve:P1"}]}
    text = seat.prompt(state, "noble", ["farmer", "artisan", "soldier"])
    assert "move 2 armies from supply" in text and "the deck is empty" in text


def test_card_statistics_count_a_game_once_per_card(monkeypatch, game):
    from cardkit import simulate as sim
    eng = sim.load_engine(game)

    def fake(game, players, seed, bots):
        return {"scores": {"P1": 2, "P2": 1}, "features": {}, "events": {},
                "cards": {"lands": {"P1": {"Rome": [1, 3]}, "P2": {"Rome": 2}}}}

    monkeypatch.setattr(eng, "simulate", fake)
    r = sim.run(game, 4, 2, ["greedy"])
    rome = r["cards"]["lands"]["Rome"]
    assert rome["held"] == 1 and rome["win rate"] == 1 and rome["mean points"] == 2


def test_the_last_rounds_cards_join_its_pool_one_pick_each(game, eng):
    import random
    st = eng.new_game(game, 3, 5)
    seen = {}

    class Spy(eng.GreedyBot):
        def __call__(self, state, seat, kind, options):
            if kind == "pool" and state.over():
                seen[seat] = list(options)
            return super().__call__(state, seat, kind, options)

    eng.play(st, {s: Spy(random.Random(i)) for i, s in enumerate(st.seats)})
    last = st.history[-1]
    first = last["rewards"][0] if "rewards" in last else max(seen, key=lambda s: len(seen[s]))
    assert set(last["played"].values()) <= set(seen[first]) and len(seen[first]) == 6
    assert all(sum(k == "pool" for k, _ in t) == 1 for t in last["took"].values())
    assert len(st.pool) == 3


def test_a_person_who_bids_before_the_prompt_is_not_asked_again(game, eng, tmp_path, monkeypatch):
    """Bids are simultaneous, but the referee asks in turn order: a person on the page may
    commit as soon as the bid panel opens. That commit is the bid, not a move to put back."""
    monkeypatch.setattr(store, "TABLES_DIR", tmp_path)
    path = store.create("imperion", 3, name="t", seed=4)
    runner = eng.TableRunner(path, game, {"P2": "greedy", "P3": "cheap"}, poll=0.005, out=lambda s: None)
    seat = runner.agents["P1"]
    with store.locked(path) as t:
        t.apply({"op": "commit", "name": "bid", "from": "reserve:P1", "tokens": {"army": 1}, "cards": [], "by": "P1"})
    st = runner.state
    assert seat(st, "P1", "bid", eng.bid_options(st, "P1")) == ("army", 1)
    log = store.read_log(path)
    assert not any(e["op"] == "note" and e.get("kind") == "prompt" for e in log)  # never asked
    assert [e["op"] for e in log if e.get("by") == "P1"] == ["commit"]  # one commit, not two


def test_an_early_answer_is_what_the_table_shows_now(game, eng, tmp_path, monkeypatch):
    """Two early commits make one bid of their total; a card played early and taken back
    is not the play, the card played after it is."""
    monkeypatch.setattr(store, "TABLES_DIR", tmp_path)
    path = store.create("imperion", 3, name="t", seed=4)
    runner = eng.TableRunner(path, game, {"P2": "greedy", "P3": "cheap"}, poll=0.005, out=lambda s: None)
    seat, st = runner.agents["P1"], runner.state
    a, b = st.hands["P1"][:2]
    with store.locked(path) as t:
        move = lambda c, f, to: t.apply({"op": "move", "card": c, "from": f, "to": to, "by": "P1"})
        move(a, "hand:P1", "played:P1"), move(a, "played:P1", "hand:P1"), move(b, "hand:P1", "played:P1")
    assert seat(st, "P1", "play", list(st.hands["P1"])) == b
    with store.locked(path) as t:
        for _ in range(2):
            t.apply({"op": "commit", "name": "bid", "from": "reserve:P1", "tokens": {"army": 1}, "cards": [], "by": "P1"})
    assert seat(st, "P1", "bid", eng.bid_options(st, "P1")) == ("army", 2)
