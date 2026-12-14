"""Text for people and agents: a seat's view and the log, with card fields spelled out.

A zone holding several kinds of card gets a count per kind. Cards stay in
pile order (the first is the top), since "top" and "bottom" moves depend on
it. A game's setup.py may make the text easier to read; all of these only
describe what a seat can see, and none knows the rules:

- card_text(component, row) -> str: a card in words, after its id, in place
  of the "field: value" list. For example "Egypt noble, power 30".
- zone_summary(zone, cards) -> str | None: one line of counts under a zone,
  where cards is a list of (component, row) for the cards the seat sees.
- GROUPED_ZONES: zone name prefixes, such as ("influence:",), for zones whose
  order means nothing. Their cards are listed grouped by kind.

A saved table may name a card whose row has since left the game's data: it
shows by its id, and zone summaries that would need it are skipped.
"""

from __future__ import annotations

from cardkit.project import Game
from cardkit.table.core import REFEREE, SETUP, Table


class CardInfo:
    """Card fields from the game's CSV rows, for display."""

    def __init__(self, game: Game, fields: dict[str, list[str]], hooks=None):
        self.fields = fields
        self.card_text = getattr(hooks, "card_text", None)
        self.zone_summary = getattr(hooks, "zone_summary", None)
        self.grouped_zones = tuple(getattr(hooks, "GROUPED_ZONES", ()))
        self.rows = {
            name: {str(r.get("id")): r for r in comp.rows}
            for name, comp in game.components.items() if comp.rendered
        }

    def name(self, table: Table, iid: str) -> str:
        """A card in words without its id, for lines a person reads."""
        info = table.cards[iid]
        row = self.rows.get(info["component"], {}).get(info["id"], {})
        if not row:
            return table.short(iid)
        if self.card_text:
            return self.card_text(info["component"], row)
        parts = [str(row[k]) for k in self.fields.get(info["component"], []) if row.get(k) not in (None, "")]
        return ", ".join(parts) or table.short(iid)

    def describe(self, table: Table, iid: str) -> str:
        info = table.cards[iid]
        row = self.rows.get(info["component"], {}).get(info["id"], {})
        if not row:
            return f"{table.short(iid)} (not in the game's data)"
        if self.card_text:
            return f"{table.short(iid)}: {self.card_text(info['component'], row)}"
        parts = [f"{k}: {row[k]}" for k in self.fields.get(info["component"], [])
                 if row.get(k) not in (None, "")]
        return f"{table.short(iid)}" + (f" ({', '.join(parts)})" if parts else "")

    def row(self, table: Table, iid: str) -> dict:
        info = table.cards[iid]
        return dict(self.rows.get(info["component"], {}).get(info["id"], {}))

    def summary(self, table: Table, zone: str, iids: list[str]) -> str | None:
        if not self.zone_summary or not iids:
            return None
        rows = [(table.cards[c]["component"], self.row(table, c)) for c in iids]
        if not all(row for _, row in rows):
            return None  # a card no longer in the game's data: no counts rather than wrong ones
        return self.zone_summary(zone, rows)

    def grouped(self, zone: str) -> bool:
        return zone.startswith(self.grouped_zones) if self.grouped_zones else False


def _kind(component: str, n: int) -> str:
    """'land_card' -> 'land cards'."""
    words = component.replace("_", " ")
    return words if n == 1 else words + "s"


def _zone_line(name: str, z: dict, is_commit: bool) -> str:
    vis = z["visibility"] + (f", {z['owner']}" if z["owner"] else "")
    parts = []
    if z["count"] is None:
        parts.append("cards hidden until the commit is revealed" if not is_commit else "cards hidden")
    elif z["count"] or not z["tokens"]:
        parts.append(f"{z['count']} card{'s' if z['count'] != 1 else ''}")
    if z["tokens"]:
        parts.append(", ".join(f"{k} {v}" for k, v in sorted(z["tokens"].items())))
    elif z["tokens"] is None and (is_commit or z["visibility"] in ("public", "top_public")):
        before = z.get("tokens_before")
        if before is not None:
            had = ", ".join(f"{k} {v}" for k, v in sorted(before.items())) or "no tokens"
            parts.append(f"{had} before the commit; what is left is hidden until it is revealed")
        else:
            parts.append("tokens hidden until the commit is revealed" if not is_commit else "tokens hidden")
    return f"{name} [{vis}]: {'; '.join(parts)}"


def view_text(table: Table, seat: str | None, cards: CardInfo) -> str:
    v = table.view(seat)
    who = f"You are {seat}." if seat else "Referee view: everything."
    lines = [f"Table {table.header['name']} ({table.header['game']}), move {v['seq']}. "
             f"Seats: {', '.join(v['seats'])}. {who}"]
    for name, seats in v["pending_commits"].items():
        lines.append(f"Committed to '{name}', not yet revealed: {', '.join(seats)}.")

    order = [s for s in v["seats"] if s == seat] + [s for s in v["seats"] if s != seat]
    groups = [("Table", [n for n, z in v["zones"].items() if not z["owner"]])]
    for s in order:
        title = f"{s} (you)" if s == seat else s
        groups.append((title, [n for n, z in v["zones"].items() if z["owner"] == s]))

    for title, names in groups:
        lines.append(f"\n## {title}")
        for name in names:
            z = v["zones"][name]
            lines.append(_zone_line(name, z, table.zones[name].get("commit", False)))
            seen = [c for c in z["cards"] or [] if c is not None]
            summary = cards.summary(table, name, seen)
            if summary:
                lines.append(f"  ({summary})")
            hidden = sum(1 for c in z["cards"] or [] if c is None)
            present = {table.cards[c]["component"] for c in seen}
            kinds = [k for k in cards.rows if k in present] + sorted(present - set(cards.rows))
            if len(kinds) > 1 and not hidden and cards.grouped(name):
                # Order means nothing here: list each kind together, as a player sorts
                # lands from population cards at a glance.
                for kind in kinds:
                    group = [c for c in seen if table.cards[c]["component"] == kind]
                    lines.append(f"  {_kind(kind, len(group))} ({len(group)}):")
                    lines.extend(f"    - {cards.describe(table, c)}" for c in group)
                continue
            if len(kinds) > 1:
                counts = ", ".join(
                    f"{_kind(k, n)} {n}" for k in kinds
                    for n in [sum(table.cards[c]["component"] == k for c in seen)])
                lines.append(f"  ({counts}{', in pile order, top first' if len(seen) > 1 else ''})")
            for i, iid in enumerate(z["cards"] or []):
                if iid is None:
                    continue
                label = "top: " if i == 0 and z["visibility"] == "top_public" else ""
                lines.append(f"  - {label}{cards.describe(table, iid)}")
            if hidden:
                lines.append(f"  - {hidden} face-down card{'s' if hidden != 1 else ''}")
    return "\n".join(lines)


def zone_words(table: Table, zone: str) -> str:
    """'influence:P1' -> "P1's influence", 'land:Egypt' -> 'land Egypt', 'deck' -> 'deck'."""
    kind, _, owner = zone.partition(":")
    if not owner:
        return zone
    return f"{owner}'s {kind}" if owner in table.seats else f"{kind} {owner}"


def entry_line(table: Table, entry: dict, seat: str | None, cards: CardInfo) -> dict:
    """A log entry as a person reads it on the page: {"seq", "text", "minor"}. Minor lines
    are bookkeeping a person can hide: whatever setup or the referee does with tokens or
    zones (the referee's round note says the bids), and prompts (shown in their own panel).
    Card moves, commits, round results, scores, notes, and anything a player does, are not."""
    e = table.entry_for(entry, seat)
    by, op = e.get("by"), e["op"]
    house = by in (SETUP, REFEREE)
    minor = by == SETUP
    w = lambda z: zone_words(table, z)
    if op == "move":
        what = cards.name(table, e["card"]) if e["card"] else "a face-down card"
        bottom = " (bottom)" if e.get("position") == "bottom" else ""
        text = f"{by}: {w(e['from'])} → {w(e['to'])}{bottom}: {what}"
    elif op == "tokens":
        what = f"{e['n']} {e['kind']}" if e["n"] is not None else "some tokens"
        text = f"{by}: {w(e['from'])} → {w(e['to'])}: {what}"
        minor = house
    elif op == "commit":
        if e["tokens"] is None:
            text = f"{by} commits to {e['name']} (hidden)"
        else:
            what = [f"{n} {k}" for k, n in sorted(e["tokens"].items())]
            what += [cards.name(table, c) for c in e["cards"]]
            text = f"{by} commits {', '.join(what) or 'nothing'} to {e['name']}"
    elif op == "note":
        kind = e.get("kind") or "note"
        if kind == "prompt":
            text, minor = f"to {e.get('to')}: {e['text']}", True
        elif by == REFEREE and kind in ("info", "score"):
            text = e["text"]
        else:
            text = f"{by} ({kind}): {e['text']}"
    elif op == "reveal":
        text, minor = f"{by} reveals {e['name']}: {', '.join(w(z) for z in e['zones'])}", house
    elif op == "shuffle":
        text, minor = f"{by} shuffles {w(e['zone'])}", house
    elif op == "visibility":
        text, minor = f"{by} makes {w(e['zone'])} {e['visibility']}", house
    elif op == "add_tokens":
        text, minor = f"{by} puts {e['n']} {e['kind']} in {w(e['zone'])}", house
    elif op == "add_cards":
        n = e["cards"] if isinstance(e["cards"], int) else len(e["cards"])
        text, minor = f"{by} puts {n} card{'s' if n != 1 else ''} in {w(e['zone'])}", house
    elif op == "zone":
        text, minor = f"{by} creates {w(e['zone'])} ({e['visibility']})", house
    else:
        text, minor = f"{by} {op}", house
    return {"seq": e["seq"], "text": text, "minor": minor}


def entry_text(table: Table, entry: dict, seat: str | None, cards: CardInfo) -> str:
    e = table.entry_for(entry, seat)
    by = e.get("by")
    tag = f" [{e['tag']}]" if e.get("tag") else ""
    op = e["op"]
    if op == "move":
        what = cards.describe(table, e["card"]) if e["card"] else "a face-down card"
        where = " (bottom)" if e.get("position") == "bottom" else ""
        text = f"{by} moves {what} from {e['from']} to {e['to']}{where}"
    elif op == "tokens":
        what = f"{e['n']} {e['kind']}" if e["n"] is not None else "some tokens"
        text = f"{by} moves {what} from {e['from']} to {e['to']}"
    elif op == "shuffle":
        text = f"{by} shuffles {e['zone']}"
    elif op == "visibility":
        text = f"{by} makes {e['zone']} {e['visibility']}"
    elif op == "zone":
        text = f"{by} creates zone {e['zone']} [{e['visibility']}]"
    elif op == "add_cards":
        n = e["cards"] if isinstance(e["cards"], int) else len(e["cards"])
        text = f"{by} puts {n} card(s) in {e['zone']}"
    elif op == "add_tokens":
        text = f"{by} puts {e['n']} {e['kind']} in {e['zone']}"
    elif op == "commit":
        if e["tokens"] is None:
            text = f"{by} commits to {e['name']} (hidden)"
        else:
            what = [f"{n} {k}" for k, n in sorted(e["tokens"].items())]
            what += [cards.describe(table, c) for c in e["cards"]]
            text = f"{by} commits {', '.join(what) or 'nothing'} to {e['name']} from {e['from']}"
    elif op == "reveal":
        text = f"{by} reveals {e['name']}: {', '.join(e['zones'])}"
    elif op == "note":
        kind = e.get("kind") or "note"
        text = f"{by} {kind}: {e['text']}"
    else:
        text = f"{by} {op}"
    return f"{e['seq']:4}. {text}{tag}"
