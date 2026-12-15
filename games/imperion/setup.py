"""Imperion on a table: the zones and how they start (rules.md, "Game setup").

Only setup lives here, plus what makes the table's text easier to read
(card_text, zone_summary, GROUPED_ZONES; see cardkit/table/render.py).
Nothing checks moves: players and the referee follow the rules.

Zones, with P1..Pn for the seats:

    deck                hidden      population cards to draw from
    pool                public      population cards to take this round
    land_deck           hidden      land cards to turn face up
    lands               public      the 3 face-up lands
    supply              public      army and diplomat tokens not in play
    hand:Pn             private     population cards in hand
    played:Pn           public      the card played this round
    influence:Pn        public      won land and population cards
    reserve:Pn          public      the seat's army and diplomat tokens
    bid:Pn              (made by a commit) the hidden bid

The deal is in two tiers (rules.md, Game setup): each hand gets the same number
of low and high cards, by the power ranges in TIERS.
"""

from __future__ import annotations

import re

from cardkit.table.core import Table, TableError, instance_id

FIELDS = {
    "population_card": ["name", "empire", "power", "population", "bonus"],
    "land_card": ["city", "empire", "scoring"],
}

EMPIRES = ["Egypt", "Greece", "Persia"]
SYMBOLS = ["farmer", "artisan", "soldier", "noble"]
TIERS = ((1, 15), (16, 30))  # low and high cards: power ranges of the deal

# An influence is a pile of won cards with no order (render.py lists it by kind).
GROUPED_ZONES = ("influence:",)

# How the land scoring icons read in words (rules.md, Clarifications).
_REQUIREMENT = {
    "egypt_pop": "an Egypt card", "greek_pop": "a Greece card", "persia_pop": "a Persia card",
    "same_symbol": "same symbol", "any_pop": "same empire",
}


def _scoring_text(scoring: str) -> str:
    """'{same_symbol}{same_symbol}{same_symbol}{arrow}{influence}' -> 'set 3 of the same symbol -> 1 influence'."""
    need, _, gain = scoring.partition("{arrow}")
    icons = re.findall(r"{(\w+)}", need)
    points = gain.count("{influence}")
    if "½" in gain:  # half a point per matching card, not per set
        return f"{_REQUIREMENT.get(icons[0], icons[0])} card -> ½ influence each"
    if icons and len(set(icons)) == 1 and icons[0] in ("same_symbol", "any_pop"):
        what = f"{len(icons)} of the {_REQUIREMENT[icons[0]]}"
    else:
        what = " + ".join(_REQUIREMENT.get(i, i) for i in icons)
    return f"set {what} -> {points} influence"


def card_text(component: str, row: dict) -> str:
    """A card in words, as a player reads it on the table (render.py hook)."""
    if component == "land_card":
        return f"{row['city']}, {row['empire']} land; {_scoring_text(row['scoring'])}"
    if component == "population_card":
        icon = f", {row['bonus']} icon" if row.get("bonus") else ""
        return f"{row['name']}, {row['empire']} {row['population']}, power {row['power']}{icon}"
    return ", ".join(f"{k}: {v}" for k, v in row.items() if v not in (None, ""))


def zone_summary(zone: str, cards: list) -> str | None:
    """Counts a player sees at a glance in an influence or a hand (render.py hook).
    Counting only: which sets a land scores is for the players to work out."""
    if not zone.startswith(("influence:", "hand:")):
        return None
    lands = [r for c, r in cards if c == "land_card"]
    pop = [r for c, r in cards if c == "population_card"]
    parts = []
    if zone.startswith("influence:"):
        by_empire = ", ".join(f"{e} {sum(r['empire'] == e for r in lands)}" for e in EMPIRES)
        parts.append(f"lands {len(lands)}: {by_empire}")
    symbols = ", ".join(f"{s} {sum(r['population'] == s for r in pop)}" for s in SYMBOLS)
    empires = ", ".join(f"{e} {sum(r['empire'] == e for r in pop)}" for e in EMPIRES)
    icons = ", ".join(f"{k} icons {sum(r.get('bonus') == k for r in pop)}" for k in ("influence", "diplomat"))
    parts.append(f"population {len(pop)}: {symbols}; {empires}; {icons}")
    return " | ".join(parts)


def setup(table: Table, game, by: str) -> None:
    seats = table.seats
    n = len(seats)
    if not 2 <= n <= 4:
        raise TableError("Imperion is for 2 to 4 players")
    tag = "setup"

    def do(**e):
        table.apply({**e, "by": by, "tag": tag})

    pop = game.components["population_card"]
    land = game.components["land_card"]

    do(op="zone", zone="deck", visibility="hidden")
    do(op="zone", zone="pool", visibility="public")
    do(op="zone", zone="land_deck", visibility="hidden")
    do(op="zone", zone="lands", visibility="public")
    do(op="zone", zone="supply", visibility="public")
    for s in seats:
        do(op="zone", zone=f"hand:{s}", visibility="private", owner=s)
        do(op="zone", zone=f"played:{s}", visibility="public", owner=s)
        do(op="zone", zone=f"influence:{s}", visibility="public", owner=s)
        do(op="zone", zone=f"reserve:{s}", visibility="public", owner=s)

    # Tokens: the box's supply, then 5 armies and 2 diplomats each (1 with two players).
    do(op="add_tokens", zone="supply", kind="army", n=game.components["army_token"].total)
    do(op="add_tokens", zone="supply", kind="diplomat", n=game.components["diplomat_token"].total)
    for s in seats:
        do(op="tokens", kind="army", n=5, **{"from": "supply", "to": f"reserve:{s}"})
        do(op="tokens", kind="diplomat", n=1 if n == 2 else 2, **{"from": "supply", "to": f"reserve:{s}"})

    # Land cards: one shuffled land deck, 3 of them face up.
    do(op="add_cards", zone="land_deck", cards=[instance_id("land_card", str(r["id"]), c)
                                                for r in land.rows for c in range(land.copies(r))])
    do(op="shuffle", zone="land_deck")
    for _ in range(3):
        do(op="move", card="top", **{"from": "land_deck", "to": "lands"})

    # Population cards: shuffle, deal hands (5 each with four players, else 6), then the pool.
    cards = [instance_id("population_card", str(r["id"]), c)
             for r in pop.rows for c in range(pop.copies(r))]
    do(op="add_cards", zone="deck", cards=cards)
    do(op="shuffle", zone="deck")
    hand = 5 if n == 4 else 6
    _tiered_deal(table, game, do, hand)
    for _ in range(n):
        do(op="move", card="top", **{"from": "deck", "to": "pool"})

    do(op="note", kind="info", text=f"First player: {seats[0]}. Turn order is clockwise: {', '.join(seats)}.")


def _tiered_deal(table: Table, game, do, hand: int) -> None:
    """Each seat takes, from the top of the shuffled deck down, the first cards of each
    tier until it has its share: 3 low (1-15) and 3 high (16-30); with four players,
    3 low and 2 high. The rest is shuffled again, as what was skipped would
    otherwise sit lower. (rules.md: two decks, dealt from each.)"""
    rows = {str(r["id"]): r for r in game.components["population_card"].rows}
    tier = {iid: next(i for i, (lo, hi) in enumerate(TIERS) if lo <= int(rows[c["id"]]["power"]) <= hi)
            for iid, c in table.cards.items() if c["component"] == "population_card"}
    n = len(TIERS)
    for s in table.seats:
        per = [hand // n + (i < hand % n) for i in range(n)]  # the lower tiers take the rest
        for iid in list(table.zones["deck"]["cards"]):
            if per[tier[iid]]:
                per[tier[iid]] -= 1
                do(op="move", card=iid, **{"from": "deck", "to": f"hand:{s}"})
    do(op="shuffle", zone="deck")
