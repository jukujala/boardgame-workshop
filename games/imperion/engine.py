"""Imperion's rules as code (docs/playtesting.md).

The engine plays whole games headless, for `cardkit simulate`, and replays
games played on a table to check itself against them. It starts from a table
made by setup.py, so a seed deals the same game here as on the table, and it
keeps the table's instance ids for cards ("population_card:3#0").

Every decision goes through one call, `agent(state, seat, kind, options)`,
which returns one of `options`. The options are exactly the legal moves:

    play     a card id from the seat's hand
    bid      ("army", n) for n in 0..armies, or ("diplomat", 1)
    land     a face-up land id (the winner's land)
    pool     a card id from the pool
    diplomat a face-up land id of the played card's empire (spend it), or False (keep it);
             only False when no such land is face up
    noble    "farmer", "artisan" or "soldier": the bonus a noble pair copies

The state passed to agents holds everything, hidden cards included. Bots
should read only what their seat could see: the public zones and their own
hand (the `Bot` docstring lists what that is).

The rules are rules.md's, one rule set: a deal in two tiers (setup.py), lands from a
market of 3 face-up cards refilled after each take, rewards
from the lowest card played to the highest, and the round's winner starting the
next round. To compare a rule change, add VARIANTS and a variant argument to
simulate() while it is tested (cardkit/simulate.py), and keep only the winner.
"""

from __future__ import annotations

import random
import time
import re
from collections import Counter
from dataclasses import dataclass, field

EMPIRES = ["Egypt", "Greece", "Persia"]
SYMBOLS = ["farmer", "artisan", "soldier", "noble"]
EMPIRE_ICON = {"egypt_pop": "Egypt", "greek_pop": "Greece", "persia_pop": "Persia"}

MARKET = 3  # face-up lands, refilled from the land deck after each take


# ------------------------------------------------------------------ cards

@dataclass(frozen=True)
class Pop:
    iid: str
    name: str
    empire: str
    power: int
    symbol: str
    icon: str  # "", "influence" or "diplomat"


@dataclass(frozen=True)
class Land:
    iid: str
    city: str
    empire: str
    need: tuple  # the icons before {arrow}
    points: float  # influence per complete set (½ on the lands scoring each matching card)


_CARDS: dict = {}


def cards_of(game) -> dict:
    """Every card of the game by its table instance id (built once per game)."""
    if game.root in _CARDS:
        return _CARDS[game.root]
    from cardkit.table.core import instance_id

    out = {}
    pop, land = game.components["population_card"], game.components["land_card"]
    for r in pop.rows:
        for c in range(pop.copies(r)):
            iid = instance_id("population_card", str(r["id"]), c)
            out[iid] = Pop(iid, r["name"], r["empire"], int(r["power"]), r["population"], r.get("bonus") or "")
    for r in land.rows:
        need, _, gain = r["scoring"].partition("{arrow}")
        for c in range(land.copies(r)):
            iid = instance_id("land_card", str(r["id"]), c)
            out[iid] = Land(iid, r["city"], r["empire"], tuple(re.findall(r"{(\w+)}", need)),
                            gain.count("{influence}") * (0.5 if "½" in gain else 1))
    _CARDS[game.root] = out
    return out


# ------------------------------------------------------------------ state

@dataclass
class State:
    cards: dict
    seats: list
    hands: dict
    pool: list
    market: list  # face-up land ids
    land_deck: list  # top first
    deck: list  # top first
    lands: dict  # seat -> land ids in influence
    pops: dict  # seat -> population ids in influence
    tokens: dict  # seat -> {"army": n, "diplomat": n}
    supply: dict
    first: int = 0  # index into seats
    round: int = 0
    played: dict = field(default_factory=dict)
    bids: dict = field(default_factory=dict)
    history: list = field(default_factory=list)  # one dict per finished round
    def refill(self) -> None:
        while len(self.market) < MARKET and self.land_deck:
            self.market.append(self.land_deck.pop(0))

    def order(self, first: int | None = None) -> list:
        f = self.first if first is None else first
        return self.seats[f:] + self.seats[:f]

    def over(self) -> bool:
        return all(not h for h in self.hands.values())


def from_table(table, game) -> State:
    """The engine state of a table right after setup.py: round 0, the first seat first."""
    z = table.zones
    seats = table.seats
    return State(
        cards=cards_of(game), seats=seats,
        hands={s: list(z[f"hand:{s}"]["cards"]) for s in seats},
        pool=list(z["pool"]["cards"]),
        market=list(z["lands"]["cards"]),
        land_deck=list(z["land_deck"]["cards"]),
        deck=list(z["deck"]["cards"]),
        lands={s: [c for c in z[f"influence:{s}"]["cards"] if c.startswith("land_card")] for s in seats},
        pops={s: [c for c in z[f"influence:{s}"]["cards"] if c.startswith("population_card")] for s in seats},
        tokens={s: {"army": z[f"reserve:{s}"]["tokens"].get("army", 0),
                    "diplomat": z[f"reserve:{s}"]["tokens"].get("diplomat", 0)} for s in seats},
        supply={"army": z["supply"]["tokens"].get("army", 0), "diplomat": z["supply"]["tokens"].get("diplomat", 0)},
    )


_SETUPS: dict = {}


def _setup(game):
    """setup.py, loaded once per game: a simulation deals thousands of times."""
    from cardkit.table import store

    if game.root not in _SETUPS:
        _SETUPS[game.root] = store.load_setup(game)
    return _SETUPS[game.root]


def new_game(game, players: int, seed: int) -> State:
    """Deal a game exactly as `cardkit table new <game> --players N --seed S` does."""
    from cardkit.table.core import SETUP, Table

    table = Table({"game": game.id, "name": "sim", "seats": [f"P{i}" for i in range(1, players + 1)],
                   "seed": seed, "mode": "players"})
    _setup(game).setup(table, game, SETUP)
    return from_table(table, game)


# ------------------------------------------------------------------ scoring

def sets(land: Land, pops: list) -> int:
    """How many complete sets of this land's scoring row the population cards make.
    A card counts once per land, and again for each other land (rules.md)."""
    sym = Counter(p.symbol for p in pops)
    emp = Counter(p.empire for p in pops)
    need = Counter(land.need)
    if "same_symbol" in need:
        return sum(n // need["same_symbol"] for n in sym.values())
    if "any_pop" in need:
        return sum(n // need["any_pop"] for n in emp.values())
    counts = [emp[EMPIRE_ICON[k]] // n if k in EMPIRE_ICON else sym[k] // n for k, n in need.items()]
    return min(counts) if counts else 0


def score(state: State, seat: str) -> dict:
    lands = [state.cards[c] for c in state.lands[seat]]
    pops = [state.cards[c] for c in state.pops[seat]]
    by_land = {l.city: sets(l, pops) * l.points for l in lands}
    icons = sum(p.icon == "influence" for p in pops)
    tokens = (state.tokens[seat]["army"] + state.tokens[seat]["diplomat"]) / 2
    return {"total": len(lands) + sum(by_land.values()) + icons + tokens,
            "lands": len(lands), "sets": by_land, "icons": icons, "tokens": tokens}


def score_text(state: State, seat: str) -> str:
    """A seat's score as the sum a player adds up at the table, in points: lands, each land's
    bottom row, influence icons, and half a point per token."""
    v = score(state, seat)
    rows = ", ".join(f"{city} {n:g}" for city, n in v["sets"].items())
    n = sum(state.tokens[seat].values())
    return (f"{seat} {v['total']:g} = {v['lands']} for lands + {sum(v['sets'].values()):g} from land rows"
            f"{f' ({rows})' if rows else ''} + {v['icons']} for influence icons"
            f" + {v['tokens']:g} for {n} {'token' if n == 1 else 'tokens'}")


# ------------------------------------------------------------------ rules

def _gain(state: State, seat: str, kind: str, n: int) -> None:
    state.supply[kind] -= n  # tokens are unlimited: below 0, substitutes are in play
    state.tokens[seat][kind] += n


def _bonus(state: State, seat: str, symbol: str, agent) -> None:
    if symbol == "noble":
        symbol = agent(state, seat, "noble", ["farmer", "artisan", "soldier"])
    if symbol == "farmer":
        if state.deck:  # an empty deck gives nothing
            _add_pop(state, seat, state.deck.pop(0), agent)
    elif symbol == "artisan":
        _gain(state, seat, "diplomat", 1)
    elif symbol == "soldier":
        _gain(state, seat, "army", 2)


def _add_pop(state: State, seat: str, iid: str, agent) -> None:
    """A population card enters an influence: its icon, then every pair it completes.
    Bonuses chain: a card drawn here can trigger more."""
    card = state.cards[iid]
    state.pops[seat].append(iid)
    if card.icon == "diplomat":
        _gain(state, seat, "diplomat", 1)
    if sum(state.cards[c].symbol == card.symbol for c in state.pops[seat]) % 2 == 0:
        _bonus(state, seat, card.symbol, agent)


def bid_options(state: State, seat: str) -> list:
    t = state.tokens[seat]
    return [("army", n) for n in range(t["army"] + 1)] + ([("diplomat", 1)] if t["diplomat"] else [])


def round_result(state: State, order: list, played: dict, bids: dict) -> dict:
    """Who wins a round once the bids are in, the order rewards go in, and who starts next."""
    power = {s: state.cards[played[s]].power for s in order}
    armies = {s: b[1] if b[0] == "army" else 0 for s, b in bids.items()}
    ranked = sorted(order, key=lambda s: (-armies[s], -power[s]))
    return {"winner": ranked[0], "rewards": ranked,  # in bid order, a diplomat as zero armies
            "armies": armies, "power": power, "next_first": ranked[0]}


def _take_land(state: State, seat: str, iid: str) -> None:
    """A face-up land into an influence; the next land of the land deck is turned face up
    at once, so a seat later in the reward order can take it."""
    state.market.remove(iid)
    state.lands[seat].append(iid)
    state.refill()


def play_round(state: State, agents: dict) -> dict:
    """One round, start to end. Returns what happened, also appended to state.history."""
    order = state.order()
    state.played, state.bids = {}, {}
    for s in order:  # play a card, in turn order
        iid = agents[s](state, s, "play", list(state.hands[s]))
        state.hands[s].remove(iid)
        state.played[s] = iid
    # bid: each agent decides before any bid is in the state, so none sees another's
    bids = {s: agents[s](state, s, "bid", bid_options(state, s)) for s in order}
    state.bids = dict(bids)
    r = round_result(state, order, state.played, bids)
    winner, rewards, armies = r["winner"], r["rewards"], r["armies"]
    state.tokens[winner]["army"] -= armies[winner]  # the winner pays; the others keep their bid
    state.supply["army"] += armies[winner]
    last = state.over()
    if last:  # the last round's cards join the pool: one pick each from both
        state.pool.extend(state.played[s] for s in order)
    took = {s: [] for s in order}
    no_target = 0
    for s in rewards:
        if s == winner and state.market:
            iid = agents[s](state, s, "land", list(state.market))
            _take_land(state, s, iid)  # in influence before the pool pick
            took[s].append(("land", iid))
        if state.pool:
            iid = agents[s](state, s, "pool", list(state.pool))
            state.pool.remove(iid)
            took[s].append(("pool", iid))
            _add_pop(state, s, iid, agents[s])
        if bids[s][0] == "diplomat":  # asked even with no target, so a table can say it is kept
            e = state.cards[state.played[s]].empire
            targets = [c for c in state.market if state.cards[c].empire == e]
            no_target += not targets
            iid = agents[s](state, s, "diplomat", targets + [False])
            if iid:
                state.tokens[s]["diplomat"] -= 1
                state.supply["diplomat"] += 1
                _take_land(state, s, iid)
                took[s].append(("diplomat", iid))
    state.first = state.seats.index(r["next_first"])
    if not last:  # the played cards are the next round's pool
        state.pool.extend(state.played[s] for s in order)
    top = sorted(armies.values(), reverse=True)
    record = {"round": state.round + 1, "played": dict(state.played), "bids": bids, "winner": winner,
              "on_power": len(top) > 1 and top[0] == top[1], "took": took,
              "no_target": no_target}
    state.history.append(record)
    state.round += 1
    return record


def play(state: State, agents: dict) -> State:
    while not state.over():
        play_round(state, agents)
    return state


# ------------------------------------------------------------------ bots

class Bot:
    """A bot for one seat. Reads only what its seat could see:
    state.pool, state.market (the face-up lands), state.played, everyone's lands, pops and tokens,
    its own hand, and state.history (public once revealed). Never other hands or the deck."""

    def __init__(self, rng: random.Random):
        self.rng = rng

    def __call__(self, state: State, seat: str, kind: str, options: list):
        return self.rng.choice(options)


class RandomBot(Bot):
    """Any legal move, uniformly."""


class GreedyBot(Bot):
    """Takes what scores most now; bids a diplomat when it has one, else a few armies."""

    def gain(self, state: State, seat: str, add_land=None, add_pop=None) -> float:
        lands = [state.cards[c] for c in state.lands[seat]] + ([add_land] if add_land else [])
        pops = [state.cards[c] for c in state.pops[seat]] + ([add_pop] if add_pop else [])
        return len(lands) + sum(sets(l, pops) * l.points for l in lands) + sum(p.icon == "influence" for p in pops)

    def best(self, options, value):
        top = max(value(o) for o in options)
        return self.rng.choice([o for o in options if value(o) == top])

    def __call__(self, state, seat, kind, options):
        c = state.cards
        if kind == "play":
            return self.rng.choice(options)
        if kind == "bid":
            e = c[state.played[seat]].empire
            if ("diplomat", 1) in options and any(c[i].empire == e for i in state.market):
                return ("diplomat", 1)
            return ("army", min(self.rng.randint(0, 2), state.tokens[seat]["army"]))
        if kind == "land":
            return self.best(options, lambda i: self.gain(state, seat, add_land=c[i]))
        if kind == "pool":
            return self.best(options, lambda i: self.gain(state, seat, add_pop=c[i]))
        if kind == "diplomat":  # a land is worth at least 1 point, a kept diplomat 0.5
            lands = [o for o in options if o]
            return self.best(lands, lambda i: self.gain(state, seat, add_land=c[i])) if lands else False
        if kind == "noble":
            return "soldier"  # 2 armies: a sure point
        return super().__call__(state, seat, kind, options)


class CheapBot(GreedyBot):
    """Greedy, but bids 1 army whenever it has one: the counter to everyone bidding diplomats."""

    def __call__(self, state, seat, kind, options):
        if kind == "bid" and ("army", 1) in options:
            return ("army", 1)
        return super().__call__(state, seat, kind, options)


BOTS = {"greedy": GreedyBot, "cheap": CheapBot, "random": RandomBot}  # the first is the default


# ------------------------------------------------------------------ simulate

def _label(card: Pop) -> str:
    return f"{card.power} {card.name}"


def simulate(game, players: int, seed: int, bots: list) -> dict:
    """One game for `cardkit simulate`: scores, per-seat features, and game events."""
    state = new_game(game, players, seed)
    rng = random.Random(f"bots:{seed}")
    agents = {s: BOTS[b](random.Random(rng.random())) for s, b in zip(state.seats, bots)}
    hand_power = {s: sum(state.cards[c].power for c in state.hands[s]) for s in state.seats}
    dealt = {s: list(state.hands[s]) for s in state.seats}
    play(state, agents)
    h = state.history
    return {
        "scores": {s: score(state, s)["total"] for s in state.seats},
        "features": {s: {"hand power": hand_power[s],
                         "rounds won": sum(r["winner"] == s for r in h),
                         "diplomat lands": sum(k == "diplomat" for r in h for k, _ in r["took"][s])}
                     for s in state.seats},
        "cards": {"lands taken": {s: {state.cards[c].city: 1 + score(state, s)["sets"][state.cards[c].city]
                                                     for c in state.lands[s]} for s in state.seats},
                  "population at the end": {s: {_label(state.cards[c]): None for c in state.pops[s]} for s in state.seats},
                  "starting hand": {s: {_label(state.cards[c]): None for c in dealt[s]} for s in state.seats}},
        "events": {"rounds decided on card power": sum(r["on_power"] for r in h) / len(h),
                   "all-diplomat rounds": sum(all(b[0] == "diplomat" for b in r["bids"].values()) for r in h) / len(h),
                   "diplomat bids per game": sum(b[0] == "diplomat" for r in h for b in r["bids"].values()),
                   "diplomat bids with no face-up land, per game": sum(r["no_target"] for r in h),
                   "lands taken per game": sum(len(state.lands[s]) for s in state.seats)},
    }


# ------------------------------------------------------------------ replay a played game

class LogPlayer:
    """Answers the engine's questions from a game the runner played on a table, so the
    engine can replay it (to resume a table, or to check one). Rounds are found from the
    seats' plays (hand -> played), and each answer from the moves the seat made in that
    round, whatever their tags, or for a noble choice from the runner's note."""

    def __init__(self, table):
        self.table = table
        log = self.kept(table.log)
        plays = {s: [i for i, e in enumerate(log) if e["op"] == "move" and e.get("by") == s
                     and e["from"] == f"hand:{s}" and e["to"] == f"played:{s}"] for s in table.seats}
        rounds = len(plays[table.seats[0]])
        starts = [min(plays[s][r] for s in table.seats) for r in range(rounds)] + [len(log)]
        self.spans = [log[starts[r]:starts[r + 1]] for r in range(rounds)]
        self.nobles = {}  # (round, seat) -> noble choices answered so far

    @staticmethod
    def kept(log: list) -> list:
        """The log without moves that were put back: a seat's move, and the referee's
        move of the same card straight back (the runner undoing a move nobody asked for,
        or one made in a round it resumed)."""
        undone, open_moves = set(), []
        for i, e in enumerate(log):
            if e["op"] != "move":
                continue
            if e.get("by") == "referee":
                back = next((j for j in reversed(open_moves) if log[j]["card"] == e["card"]
                             and log[j]["from"] == e["to"] and log[j]["to"] == e["from"]), None)
                if back is not None:
                    open_moves.remove(back)
                    undone |= {back, i}
                    continue
            open_moves.append(i)
        return [e for i, e in enumerate(log) if i not in undone]

    def __call__(self, state, seat, kind, options):
        span = self.spans[state.round]
        mine = [e for e in span if e.get("by") == seat]
        if kind == "play":
            return next(e["card"] for e in mine if e["op"] == "move" and e["from"] == f"hand:{seat}")
        if kind == "bid":
            t = next(e["tokens"] for e in mine if e["op"] == "commit")
            return ("diplomat", 1) if t.get("diplomat") else ("army", t.get("army", 0))
        if kind == "pool":
            return next(e["card"] for e in mine if e["op"] == "move" and e["from"] == "pool"
                        and e["to"] == f"influence:{seat}" and e["card"] in options)
        if kind in ("land", "diplomat"):  # the winner's land is the first it took, a diplomat's the next
            lands = [e["card"] for e in mine if e["op"] == "move" and e["from"] == "lands"
                     and e["to"] == f"influence:{seat}"]
            if kind == "land":
                return lands[0]
            if round_result(state, list(state.played), state.played, state.bids)["winner"] == seat:
                lands = lands[1:]
            return lands[0] if lands and lands[0] in options else False
        if kind == "noble":  # the runner says each choice in a note
            said = [e["decision"]["noble"] for e in span if e["op"] == "note"
                    and (e.get("decision") or {}).get("seat") == seat]
            k = self.nobles.get((state.round, seat), 0)
            self.nobles[(state.round, seat)] = k + 1
            return said[k]
        raise ValueError(kind)


def replay(table, game) -> State:
    """Replay a played table through the engine: deals from its setup, answers from its moves."""
    from cardkit.table.core import Table

    setup_end = max(i for i, e in enumerate(table.log) if e.get("by") == "setup") + 1
    state = from_table(Table.replay(table.header, table.log, setup_end), game)
    player = LogPlayer(table)
    return play(state, {s: player for s in table.seats})


# ------------------------------------------------------------------ run a table

def _replay_to(table, upto):
    from cardkit.table.core import Table

    return Table.replay(table.header, table.log, upto)


class TableRunner:
    """Plays a game on a table with the engine as referee and bookkeeper
    (`cardkit table run`). Bots decide for their seats; a person decides for theirs on
    the seat page (`cardkit table serve`), prompted by a note.

    A seat only makes decisions: play a card, commit a bid, take a land or a pool card,
    spend a diplomat, pick a noble bonus. Its decision is a move on the table (or the
    note 'keep'). Everything else the runner moves as the referee, tagged 'bookkeeping':
    revealing and returning bids, paying, icons and pair bonuses, the next pool. Before
    every decision it moves the table to match the engine, so a move that was not the
    one asked for is put back.

    A table already under way resumes between rounds: the finished rounds are
    replayed from the log, and moves already made in the next round are put back."""

    def __init__(self, path, game, bots: dict, poll: float = 0.3, out=print):
        from cardkit.table import store
        from cardkit.table.core import REFEREE, SETUP

        self.store, self.path, self.poll, self.out, self.REF = store, path, poll, out, REFEREE
        table = store.load(path)
        unknown = set(bots) - set(table.seats)
        if unknown:
            raise ValueError(f"no seat {', '.join(sorted(unknown))}; seats are {', '.join(table.seats)}")
        setup_end = max(i for i, e in enumerate(table.log) if e.get("by") == SETUP) + 1
        self.state = from_table(_replay_to(table, setup_end), game)
        self.reveals = sum(e["op"] == "reveal" for e in table.log)
        if self.reveals:  # resume: replay the finished rounds
            if any(z["visibility"] == "private" for z in (table.zones[n] for n in table.commit_zones("bid"))):
                raise ValueError("bids are in and not revealed: the runner resumes only between rounds")
            last = max(i for i, e in enumerate(table.log) if e["op"] == "reveal")
            if not any(e["op"] == "note" and e.get("kind") == "prompt" and "play a card" in e["text"]
                       or e["op"] == "move" and e["from"].startswith("hand:") for e in table.log[last:]):
                raise ValueError("the last round is not finished: the runner resumes only between rounds")
            player = LogPlayer(table)
            for _ in range(self.reveals):
                play_round(self.state, {s: player for s in self.state.seats})
        rng = random.Random(f"bots:{table.header['seed']}:{self.reveals}")
        self.agents = {s: self._bot(s, BOTS[bots[s]](random.Random(rng.random()))) if s in bots
                       else self._person(s) for s in self.state.seats}

    def run(self) -> State:
        st = self.state
        people = [s for s in st.seats if not isinstance(self.agents[s], _BotSeat)]
        if st.round:
            self._note(f"The referee resumes at round {st.round + 1}, under the engine's current rules: "
                       f"{st.seats[st.first]} starts it. Moves already made in it are put back.")
        else:
            bots = ", ".join(f"{s} {a.name}" for s, a in self.agents.items() if isinstance(a, _BotSeat))
            self._note(f"The engine runs this table. Bots: {bots or 'none'}. "
                       f"{' and '.join(people) or 'Nobody'} only {'makes' if len(people) == 1 else 'make'} "
                       f"decisions, when asked; the referee does all the bookkeeping.")
        while not st.over():
            play_round(st, self.agents)
            self.sync()
            if not st.over():  # the running score, as the table shows it (public: influence and reserves)
                self._note(f"Score after round {st.round}: {'; '.join(score_text(st, s) for s in st.seats)}.")
        scores = {s: score(st, s)["total"] for s in st.seats}
        winners = [s for s, v in scores.items() if v == max(scores.values())]
        self._note(f"Game over. {'; '.join(score_text(st, s) for s in st.seats)}. {' and '.join(winners)} "
                   f"{'wins' if len(winners) == 1 else 'share the win'}.", kind="score")
        return st

    # ------------------------------------------------------------ the table

    def _apply(self, table, op, by=None, tag="bookkeeping", **e):
        return table.apply({"op": op, **e, "by": by or self.REF, "tag": tag})

    def _note(self, text, kind="info", to=None, **extra) -> int:
        self.out(text)
        with self.store.locked(self.path) as t:
            return self._apply(t, "note", kind=kind, text=text, **({"to": to} if to else {}), **extra)["seq"]

    def noble(self, seat: str, choice: str) -> None:
        """A noble choice is said in a note that replay reads: the moves it makes are the
        referee's bookkeeping, mixed with other bonuses, so they don't say it reliably."""
        self._note(f"{seat}'s noble pair copies the {choice} bonus.", decision={"seat": seat, "noble": choice})

    def sync(self) -> None:
        """Move the table to match the engine: reveal and settle the bids, then every
        card and token the rules moved since the last decision."""
        st = self.state
        with self.store.locked(self.path) as t:
            self._reveal(t)
            where = {}
            for c in st.deck:
                where[c] = "deck"
            where.update((c, "land_deck") for c in st.land_deck)
            where.update((c, "lands") for c in st.market)
            for s in st.seats:
                where.update((c, f"hand:{s}") for c in st.hands[s])
                where.update((c, f"influence:{s}") for c in st.lands[s] + st.pops[s])
            where.update((c, "pool") for c in st.pool)
            for s, c in st.played.items():
                where.setdefault(c, f"played:{s}")
            at = {c: z for z, d in t.zones.items() if not d.get("commit") for c in d["cards"]}
            for c, z in where.items():
                if c in at and at[c] != z:  # (a card a seat committed stays in its bid)
                    self._apply(t, "move", card=c, **{"from": at[c], "to": z})
            for s in st.seats:
                bid = t.zones.get(f"bid:{s}")
                pending = bid["tokens"] if bid and bid["visibility"] == "private" else {}
                if bid and bid["visibility"] != "private":
                    for k, n in list(bid["tokens"].items()):  # a revealed bid goes back to its seat
                        self._apply(t, "tokens", kind=k, n=n, **{"from": f"bid:{s}", "to": f"reserve:{s}"})
                have = t.zones[f"reserve:{s}"]["tokens"]
                for k in ("army", "diplomat"):
                    d = st.tokens[s][k] - have.get(k, 0) - pending.get(k, 0)
                    if d > 0:
                        self._top_up(t, k, d)
                    if d:
                        a, b = ("supply", f"reserve:{s}") if d > 0 else (f"reserve:{s}", "supply")
                        self._apply(t, "tokens", kind=k, n=abs(d), **{"from": a, "to": b})
            for k, n in (("army", 2), ("diplomat", 1)):  # enough for a person's noble bonus
                self._top_up(t, k, n)

    def _top_up(self, t, kind, n) -> None:
        """Tokens are unlimited: when the supply runs short, substitutes join it."""
        short = n - t.zones["supply"]["tokens"].get(kind, 0)
        if short > 0:
            self._apply(t, "add_tokens", zone="supply", kind=kind, n=short)

    def _reveal(self, t) -> None:
        st = self.state
        if not any(t.zones[z]["visibility"] == "private" for z in t.commit_zones("bid")):
            return
        bids, played = st.bids, st.played
        if len(bids) < len(st.seats):  # the round ended with no decision after the bids
            if not st.history or len(st.history) == self.reveals:
                return  # still bidding
            bids, played = st.history[-1]["bids"], st.history[-1]["played"]
        self._apply(t, "reveal", name="bid")
        self.reveals += 1
        r = round_result(st, list(played), played, bids)
        said = {s: (f"{b[1]} {'army' if b[1] == 1 else 'armies'}" if b[0] == "army" else "a diplomat")
                for s, b in bids.items()}
        top = sorted(r["armies"].values(), reverse=True)
        w = r["winner"]
        how = " on card power" if len(top) > 1 and top[0] == top[1] else ""
        pays = f", pays {r['armies'][w]}" if r["armies"][w] else ""
        text = (f"Round {self.reveals}: bids {', '.join(f'{s} {b}' for s, b in said.items())}. "
                f"{w} wins{how}{pays}. Rewards in bid order: "
                f"{', '.join(f'{s} ({r['power'][s]})' for s in r['rewards'])}."
                + ("" if st.over() else f" {r['next_first']} starts the next round."))
        self.out(text)
        self._apply(t, "note", kind="info", text=text)

    # ------------------------------------------------------------ seats

    def _bot(self, seat, bot):
        return _BotSeat(self, seat, bot)

    def _person(self, seat):
        return _PersonSeat(self, seat)


class _BotSeat:
    """A bot's decision, shown on the table as its seat's own move."""

    def __init__(self, runner, seat, bot):
        self.runner, self.seat, self.bot = runner, seat, bot
        self.name = next(n for n, cls in BOTS.items() if type(bot) is cls)

    def __call__(self, state, seat, kind, options):
        run = self.runner
        run.sync()
        choice = self.bot(state, seat, kind, options)
        if kind == "noble":
            run.noble(seat, choice)
            return choice
        if kind == "diplomat" and not choice:
            run._note(_kept(state, seat, options))
            return choice
        with run.store.locked(run.path) as t:
            a = lambda op, **e: run._apply(t, op, by=seat, tag=kind, **e)
            if kind == "play":
                a("move", card=choice, **{"from": f"hand:{seat}", "to": f"played:{seat}"})
            elif kind == "bid":
                a("commit", name="bid", tokens={choice[0]: choice[1]} if choice[1] else {},
                  cards=[], **{"from": f"reserve:{seat}"})
            elif kind in ("land", "diplomat"):
                a("move", card=choice, **{"from": "lands", "to": f"influence:{seat}"})
            elif kind == "pool":
                a("move", card=choice, **{"from": "pool", "to": f"influence:{seat}"})
        return choice


def _kept(state, seat, options) -> str:
    if options == [False]:
        return f"{seat} keeps its diplomat: no {state.cards[state.played[seat]].empire} land is face up."
    return f"{seat} keeps its diplomat."


def run_log_end(runner) -> int:
    log = runner.store.read_log(runner.path)
    return log[-1]["seq"] if log else 0


class _PersonSeat:
    """A person's decision: a prompt note to the seat, then its next move on the table."""

    def __init__(self, runner, seat):
        self.runner, self.seat = runner, seat
        self.seen = run_log_end(runner) if runner else 0  # this seat's moves up to here are answered or put back

    def __call__(self, state, seat, kind, options):
        run = self.runner
        if kind == "diplomat" and options == [False]:  # nothing to decide
            run.sync()
            run._note(_kept(state, seat, options))
            return False
        answer = self.early(state, kind, options)
        if answer is not None:
            if kind == "noble":
                run.noble(seat, answer)
            return answer
        run.sync()
        prompt = self.prompt(state, kind, options)
        legal = self.legal(state, kind, options)
        after = run._note(prompt, kind="prompt", to=seat, legal=legal)
        while True:
            time.sleep(run.poll)
            new = [e for e in run.store.load(run.path).log if e["seq"] > after and e.get("by") == seat]
            for e in new:
                after = self.seen = e["seq"]
                answer = self.answer(state, kind, options, e)
                if answer is not None:
                    if kind == "noble":
                        run.noble(seat, answer)
                    return answer
                if e["op"] in ("move", "tokens", "commit"):
                    run.sync()  # puts it back
                    after = run._note(f"That move wasn't the one asked for, so it was put back. {prompt}",
                                      kind="prompt", to=seat, legal=legal)
                    break
                if e["op"] == "note":  # a question: the page shows the prompt again under it
                    after = run._note(prompt, kind="prompt", to=seat, legal=legal)
                    break

    def early(self, state, kind, options):
        """An answer the person gave before the prompt (on the page, a bid as soon as the
        others bid), read from the table as it is now, so a move taken back doesn't count.
        sync() then puts back any early move that isn't an answer."""
        run, s = self.runner, self.seat
        table = run.store.load(run.path)
        new = [e for e in table.log if e["seq"] > self.seen and e.get("by") == s]
        if new:
            self.seen = new[-1]["seq"]
        if kind == "bid":  # what the bid holds now, however many commits put it there
            bid = table.zones.get(f"bid:{s}")
            if not bid or bid["visibility"] != "private":  # private: committed this round, not revealed
                return None
            t = bid["tokens"]
            if t.get("diplomat") and t.get("army"):
                return None
            choice = ("diplomat", 1) if t.get("diplomat") else ("army", t.get("army", 0))
            return choice if choice in options else None
        for e in reversed(new):  # the last move that answers, if the table still shows it
            answer = self.answer(state, kind, options, e)
            if answer is None:
                continue
            if e["op"] == "move" and e["card"] not in table.zones[e["to"]]["cards"]:
                return None
            return answer
        return None

    def prompt(self, state, kind, options) -> str:
        s = self.seat
        if kind == "play":
            return f"{s}, play a card: move one from your hand to played:{s}."
        if kind == "bid":
            most = max(n for k, n in options if k == "army")
            dip = " or 1 diplomat (not both)" if ("diplomat", 1) in options else ""
            return f"{s}, bid: commit 0 to {most} armies{dip} from reserve:{s}."
        if kind == "land":
            return f"{s}, you won: take any face-up land from lands to influence:{s}."
        if kind == "pool":
            return f"{s}, take a pool card: move one from the pool to influence:{s}."
        if kind == "diplomat":
            e = state.cards[state.played[s]].empire
            return (f"{s}, spend your diplomat? Move a face-up {e} land from lands to influence:{s}, "
                    f"or send the note 'keep'.")
        if kind == "noble":
            farmer = f"move the deck's top card to influence:{s}" if state.deck else "nothing, the deck is empty"
            artisan = f"move 1 diplomat from supply to reserve:{s}"
            soldier = f"move 2 armies from supply to reserve:{s}"
            return f"{s}, your noble pair copies a bonus. Farmer: {farmer}. Artisan: {artisan}. Soldier: {soldier}."
        raise ValueError(kind)

    def legal(self, state, kind, options) -> dict:
        """The moves that answer the prompt, in table terms, for the page to highlight:
        moves {card, from, to} (card is an id or "top"), tokens {kind, n, from, to},
        a commit {from, tokens: {kind: most}}, and notes (texts)."""
        s, inf = self.seat, f"influence:{self.seat}"
        if kind == "play":
            return {"moves": [{"card": c, "from": f"hand:{s}", "to": f"played:{s}"} for c in options]}
        if kind == "bid":
            most = {"army": max(n for k, n in options if k == "army")}
            if ("diplomat", 1) in options:
                most["diplomat"] = 1
            return {"commit": {"from": f"reserve:{s}", "tokens": most}}
        if kind in ("land", "diplomat"):
            moves = [{"card": c, "from": "lands", "to": inf} for c in options if c]
            return {"moves": moves, **({"notes": ["keep"]} if kind == "diplomat" else {})}
        if kind == "pool":
            return {"moves": [{"card": c, "from": "pool", "to": inf} for c in options]}
        if kind == "noble":  # the deck can run out, the tokens can't
            return {"moves": [{"card": "top", "from": "deck", "to": inf}] if state.deck else [],
                    "tokens": [{"kind": k, "n": n, "from": "supply", "to": f"reserve:{s}"}
                               for k, n in (("diplomat", 1), ("army", 2))]}
        raise ValueError(kind)

    def answer(self, state, kind, options, e):
        s = self.seat
        op, src, dst = e["op"], e.get("from"), e.get("to")
        if kind == "play" and op == "move" and src == f"hand:{s}" and dst == f"played:{s}":
            return e["card"]
        if kind == "bid" and op == "commit" and e["name"] == "bid":
            t = e.get("tokens") or {}
            choice = ("diplomat", 1) if t.get("diplomat") else ("army", t.get("army", 0))
            return choice if choice in options else None
        if kind in ("land", "diplomat"):
            if kind == "diplomat" and op == "note" and e["text"].strip().lower().startswith("keep"):
                return False
            if op == "move" and src == "lands" and dst == f"influence:{s}" and e["card"] in options:
                return e["card"]
        if kind == "pool" and op == "move" and src == "pool" and dst == f"influence:{s}":
            return e["card"] if e["card"] in options else None
        if kind == "noble":
            if op == "move" and src == "deck" and dst == f"influence:{s}":
                return "farmer"
            if op == "tokens" and src == "supply" and dst == f"reserve:{s}":
                return "artisan" if e["kind"] == "diplomat" else "soldier"
        return None


def run_table(path, game, bots: dict, out=print) -> State:
    """`cardkit table run`: play a table from its start, bots for the seats in `bots`."""
    return TableRunner(path, game, bots, out=out).run()
