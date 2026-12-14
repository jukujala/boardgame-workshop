"""The table: game state as zones of cards and tokens, with no rules.

A table is a header (game, seats, seed) and an append-only log of moves. The
state is never stored: it is rebuilt by replaying the log, so a game can
always be replayed and the two cannot drift apart.

Zones hold an ordered list of card instances (index 0 is the top) and token
counts. Each zone has a visibility:

- public       everyone sees every card and token
- top_public   everyone sees the top card and the tokens; the rest is hidden
- private      only the owner sees it; others see counts
- hidden       nobody sees the cards or tokens, only how many cards

The referee (seat None) sees everything. Nothing here knows any game rule:
moves are checked only for what is physically possible (the card is in that
zone, there are enough tokens). A seat may name a specific card only if it can
see it, so moves cannot leak hidden information.

Seats are trusted, as players at a real table are. The checks stop a seat
from learning hidden information by accident, through a view, a log line or
an error message; they do not stop a seat that sets out to cheat (changing a
zone's visibility, adding to another seat's bid). Every move is logged with
who made it, so the referee can see and undo such a move.
"""

from __future__ import annotations

import copy
import random

VISIBILITIES = ("public", "top_public", "private", "hidden")
REFEREE = "referee"
SETUP = "setup"


class TableError(Exception):
    """A move that is not physically possible, or names something unknown."""


def instance_id(component: str, card_id: str, copy_no: int = 0) -> str:
    return f"{component}:{card_id}#{copy_no}"


class Table:
    def __init__(self, header: dict):
        self.header = header
        self.zones: dict[str, dict] = {}
        self.cards: dict[str, dict] = {}  # instance id -> {"component", "id"}
        self.log: list[dict] = []

    # ------------------------------------------------------------ basics

    @property
    def seats(self) -> list[str]:
        return list(self.header["seats"])

    @classmethod
    def replay(cls, header: dict, log: list[dict], upto: int | None = None) -> "Table":
        table = cls(header)
        for entry in log[:upto]:
            table.apply({k: v for k, v in entry.items() if k not in ("seq", "seen_by")})
        return table

    def zone(self, name: str) -> dict:
        if name not in self.zones:
            raise TableError(f"no zone {name!r}; zones are {sorted(self.zones)}")
        return self.zones[name]

    def resolve_card(self, ref: str) -> str:
        """An instance id from 'population_card:6#0' or 'population_card:6' (first copy)."""
        if ref in self.cards:
            return ref
        if "#" not in ref and f"{ref}#0" in self.cards:
            return f"{ref}#0"
        raise TableError(f"no card {ref!r}")

    def short(self, iid: str) -> str:
        """Display id: drop '#0' when the design has only one copy."""
        base, _, n = iid.partition("#")
        return base if n == "0" and f"{base}#1" not in self.cards else iid

    # ------------------------------------------------------------ visibility

    def can_see_card(self, zone_name: str, index: int, seat: str | None) -> bool:
        z = self.zones[zone_name]
        vis = z["visibility"]
        if seat is None or seat in (REFEREE, SETUP):
            return True
        if vis == "public":
            return True
        if vis == "top_public":
            return index == 0
        if vis == "private":
            return z.get("owner") == seat
        return False

    def _pending_source(self, zone_name: str, seat: str) -> bool:
        """True if another seat's unrevealed commit came from this zone: counting what is
        left there would give the commit away."""
        return any(c.get("commit") and c["visibility"] == "private" and c.get("owner") != seat
                   and zone_name in c.get("sources", []) for c in self.zones.values())

    def can_see_tokens(self, zone_name: str, seat: str | None) -> bool:
        z = self.zones[zone_name]
        if seat is None or seat in (REFEREE, SETUP):
            return True
        if z.get("owner") == seat:
            return True
        if self._pending_source(zone_name, seat):
            return False
        return z["visibility"] in ("public", "top_public")

    def can_see_count(self, zone_name: str, seat: str | None) -> bool:
        """Whether a seat may know how many cards a zone holds. Hidden for an unrevealed
        commit and for the zone it came from, so the size of a commit stays secret."""
        z = self.zones[zone_name]
        if seat is None or seat in (REFEREE, SETUP) or z.get("owner") == seat:
            return True
        if z.get("commit") and z["visibility"] == "private":
            return False
        return not self._pending_source(zone_name, seat)

    def sees_whole_zone(self, zone_name: str, seat: str | None) -> bool:
        """Whether a seat sees every card a zone could hold, from its visibility alone."""
        z = self.zones[zone_name]
        if seat is None or seat in (REFEREE, SETUP):
            return True
        return z["visibility"] == "public" or (z["visibility"] == "private" and z.get("owner") == seat)

    def _check_card_zone(self, zone_name: str, by: str) -> None:
        # An unrevealed commit, or the zone it came from: no seat but its owner may take
        # from it or add to it, and the refusal is the same whatever it holds.
        if not self.can_see_count(zone_name, by):
            raise TableError(f"{by} cannot move cards in {zone_name!r} until the commit is revealed")

    def _check_token_source(self, zone_name: str, by: str) -> None:
        # Refuse before counting, so a failed move says nothing about a hidden amount.
        if not self.can_see_tokens(zone_name, by):
            raise TableError(f"{by} cannot see the tokens in {zone_name!r} now; "
                             f"only the owner or the referee can move them")

    def _seen_by(self, zone_name: str, index: int) -> list[str]:
        return [s for s in self.seats if self.can_see_card(zone_name, index, s)]

    # ------------------------------------------------------------ moves

    def apply(self, entry: dict) -> dict:
        """Apply one move and append it to the log. Returns the logged entry."""
        entry = copy.deepcopy(entry)
        op = entry.get("op")
        handler = getattr(self, f"_op_{op}", None)
        if handler is None:
            raise TableError(f"unknown move {op!r}")
        by = entry.get("by")
        if by not in (REFEREE, SETUP, *self.seats):
            raise TableError(f"unknown actor {by!r}; seats are {self.seats}, or {REFEREE}")
        saved = copy.deepcopy((self.zones, self.cards))
        try:
            handler(entry)
        except Exception:
            self.zones, self.cards = saved  # a failed move changes nothing
            raise
        entry["seq"] = len(self.log) + 1
        self.log.append(entry)
        return entry

    def _op_zone(self, e: dict) -> None:
        name, vis = e["zone"], e["visibility"]
        if name in self.zones:
            raise TableError(f"zone {name!r} already exists")
        if vis not in VISIBILITIES:
            raise TableError(f"visibility must be one of {VISIBILITIES}")
        if vis == "private" and e.get("owner") not in self.seats:
            raise TableError(f"a private zone needs an owner among {self.seats}")
        if e.get("owner") is not None and e["owner"] not in self.seats:
            raise TableError(f"owner must be one of {self.seats}")
        self.zones[name] = {"visibility": vis, "owner": e.get("owner"), "cards": [], "tokens": {},
                            "commit": bool(e.get("commit"))}

    def _op_add_cards(self, e: dict) -> None:
        z = self.zone(e["zone"])
        for iid in e["cards"]:
            if iid in self.cards:
                raise TableError(f"card {iid} already exists")
            component, _, rest = iid.partition(":")
            self.cards[iid] = {"component": component, "id": rest.partition("#")[0]}
            z["cards"].append(iid)
        e["seen_by"] = [s for s in self.seats
                        if all(self.can_see_card(e["zone"], i, s) for i in range(len(z["cards"])))]

    def _op_add_tokens(self, e: dict) -> None:
        z = self.zone(e["zone"])
        z["tokens"][e["kind"]] = z["tokens"].get(e["kind"], 0) + int(e["n"])

    def _op_move(self, e: dict) -> None:
        """'card' is a card id, or 'top'/'bottom'. The logged entry keeps the selector in
        'pick' and the card it found in 'card', and replay uses 'pick': a seat drawing from
        a hidden deck could not have named the card."""
        src, dst = self.zone(e["from"]), self.zone(e["to"])
        self._check_card_zone(e["from"], e["by"])
        self._check_card_zone(e["to"], e["by"])
        ref = e.get("pick") or e["card"]
        if ref in ("top", "bottom"):
            if not src["cards"]:
                raise TableError(f"zone {e['from']!r} is empty")
            index = 0 if ref == "top" else len(src["cards"]) - 1
            iid = src["cards"][index]
        else:
            iid = self.resolve_card(ref)
            index = src["cards"].index(iid) if iid in src["cards"] else None
            if index is None or not self.can_see_card(e["from"], index, e["by"]):
                if not self.sees_whole_zone(e["from"], e["by"]):
                    # Same answer whether the card is there or not: no peeking by asking.
                    raise TableError(f"{e['by']} can only take 'top' or 'bottom' or a card it sees "
                                     f"from {e['from']!r}")
                raise TableError(f"{self.short(iid)} is not in {e['from']!r}")
        seen = set(self._seen_by(e["from"], index))
        src["cards"].pop(index)
        if e.get("position", "top") == "bottom":
            dst["cards"].append(iid)
            seen |= set(self._seen_by(e["to"], len(dst["cards"]) - 1))
        else:
            dst["cards"].insert(0, iid)
            seen |= set(self._seen_by(e["to"], 0))
        if ref in ("top", "bottom"):
            e["pick"] = ref
        e["card"] = iid
        e["seen_by"] = [s for s in self.seats if s in seen]

    def _op_tokens(self, e: dict) -> None:
        src, dst = self.zone(e["from"]), self.zone(e["to"])
        kind, n = e["kind"], int(e["n"])
        if n <= 0:
            raise TableError("token count must be positive")
        self._check_token_source(e["from"], e["by"])
        have = src["tokens"].get(kind, 0)
        if have < n:
            raise TableError(f"{e['from']!r} has {have} {kind}, not {n}")
        src["tokens"][kind] = have - n
        if not src["tokens"][kind]:
            del src["tokens"][kind]
        dst["tokens"][kind] = dst["tokens"].get(kind, 0) + n
        e["seen_by"] = [s for s in self.seats
                        if self.can_see_tokens(e["from"], s) and self.can_see_tokens(e["to"], s)]

    def _op_shuffle(self, e: dict) -> None:
        z = self.zone(e["zone"])
        rng = random.Random(f"{self.header['seed']}:{len(self.log) + 1}")
        rng.shuffle(z["cards"])

    def _op_visibility(self, e: dict) -> None:
        if e["visibility"] not in VISIBILITIES:
            raise TableError(f"visibility must be one of {VISIBILITIES}")
        z = self.zone(e["zone"])
        if e["visibility"] == "private" and not z.get("owner"):
            raise TableError(f"{e['zone']!r} has no owner, so it cannot be private")
        z["visibility"] = e["visibility"]

    def _op_note(self, e: dict) -> None:
        if not str(e.get("text", "")).strip():
            raise TableError("a note needs text")

    # ------------------------------------------------------------ commits

    def _op_commit(self, e: dict) -> None:
        """Secretly put tokens and cards into <name>:<seat>. One log entry, whatever it holds,
        so that other seats learn only that the seat committed."""
        by, name, source = e["by"], e["name"], e["from"]
        if by not in self.seats:
            raise TableError("only a seat can commit")
        zone = f"{name}:{by}"
        z = self.zones.get(zone)
        if z is not None and not z.get("commit"):
            raise TableError(f"{zone!r} is a zone already; name the commit something else")
        if z is None:
            z = self.zones[zone] = {"visibility": "private", "owner": by, "cards": [], "tokens": {},
                                    "commit": True}
        elif z["visibility"] != "private":
            if z["cards"] or z["tokens"]:
                raise TableError(f"{zone!r} still holds the last revealed commit; clear it first")
            z["visibility"] = "private"
            z["sources"] = []
            z["before"] = {}
        z.setdefault("sources", [])
        z.setdefault("before", {})
        src = self.zone(source)
        if source not in z["sources"]:
            z["sources"].append(source)
            # what the source held before the commit: others saw it then, so they may go on
            # seeing it (view's tokens_before) while the commit hides what is left. Only if
            # others saw it: a public zone, and no other unrevealed commit came from it.
            if src["visibility"] in ("public", "top_public") and not any(
                    c is not z and c.get("commit") and c["visibility"] == "private"
                    and source in c.get("sources", []) for c in self.zones.values()):
                z["before"][source] = dict(src["tokens"])
        self._check_token_source(source, by)
        tokens = {k: int(n) for k, n in (e.get("tokens") or {}).items() if int(n)}
        if any(n < 0 for n in tokens.values()):
            raise TableError("token counts must not be negative")
        for kind, n in tokens.items():
            if src["tokens"].get(kind, 0) < n:
                raise TableError(f"{source!r} has {src['tokens'].get(kind, 0)} {kind}, not {n}")
        iids = []
        for ref in e.get("cards") or []:
            iid = self.resolve_card(ref)
            if iid not in src["cards"] or not self.can_see_card(source, src["cards"].index(iid), by):
                raise TableError(f"{ref} is not a card {by} sees in {source!r}")
            if iid in iids:
                raise TableError(f"{ref} is named twice")
            iids.append(iid)
        for kind, n in tokens.items():
            src["tokens"][kind] -= n
            if not src["tokens"][kind]:
                del src["tokens"][kind]
            z["tokens"][kind] = z["tokens"].get(kind, 0) + n
        for iid in iids:
            src["cards"].remove(iid)
            z["cards"].insert(0, iid)
        e["tokens"], e["cards"] = tokens, iids
        e["seen_by"] = [by]

    def _op_reveal(self, e: dict) -> None:
        zones = [n for n in self.commit_zones(e["name"]) if self.zones[n]["visibility"] == "private"]
        if not zones:
            raise TableError(f"no unrevealed commits named {e['name']!r}")
        for n in zones:
            self.zones[n]["visibility"] = "public"
        e["zones"] = zones

    def commit(self, by: str, name: str, source: str, tokens: dict[str, int] | None = None,
               cards: list[str] | None = None, tag: str | None = None) -> list[dict]:
        return [self.apply({"op": "commit", "name": name, "from": source, "tokens": tokens or {},
                            "cards": cards or [], "by": by, "tag": tag})]

    def commit_zones(self, name: str) -> list[str]:
        return [z for z, d in self.zones.items() if d.get("commit") and z.rpartition(":")[0] == name]

    def reveal(self, by: str, name: str, tag: str | None = None) -> list[dict]:
        return [self.apply({"op": "reveal", "name": name, "by": by, "tag": tag})]

    # ------------------------------------------------------------ views

    def tokens_before(self, zone_name: str, seat: str | None) -> dict | None:
        """For a zone whose tokens an unrevealed commit hides from this seat: the tokens it
        held before that commit, if the seat saw them then (a public zone). Else None."""
        if self.can_see_tokens(zone_name, seat) or self.zones[zone_name]["visibility"] not in ("public", "top_public"):
            return None
        for c in self.zones.values():
            if c.get("commit") and c["visibility"] == "private" and zone_name in c.get("before", {}):
                return dict(c["before"][zone_name])
        return None

    def view(self, seat: str | None = None) -> dict:
        """What a seat sees (None: everything). Plain JSON-serialisable data."""
        zones = {}
        for name, z in self.zones.items():
            if self.can_see_count(name, seat):
                count = len(z["cards"])
                cards = [iid if self.can_see_card(name, i, seat) else None for i, iid in enumerate(z["cards"])]
            else:
                count, cards = None, None
            zones[name] = {
                "visibility": z["visibility"],
                "owner": z.get("owner"),
                "count": count,
                "cards": cards,
                "tokens": dict(z["tokens"]) if self.can_see_tokens(name, seat) else None,
                "tokens_before": self.tokens_before(name, seat),
            }
        pending = {}
        for name, z in self.zones.items():
            if z.get("commit") and z["visibility"] == "private":
                pending.setdefault(name.rpartition(":")[0], []).append(z["owner"])
        return {"seat": seat, "seq": len(self.log), "seats": self.seats, "zones": zones,
                "pending_commits": pending}

    def entry_for(self, entry: dict, seat: str | None) -> dict:
        """A log entry as a seat saw it: what it could not see becomes None."""
        e = {k: v for k, v in entry.items() if k != "seen_by"}
        if seat is None or seat in (REFEREE, SETUP) or "seen_by" not in entry or seat in entry["seen_by"]:
            return e
        if e["op"] == "commit":
            e["tokens"], e["cards"] = None, None
        elif e["op"] == "move":
            e["card"] = None
        elif e["op"] == "add_cards":
            e["cards"] = len(e["cards"])
        elif e["op"] == "tokens":
            e["n"] = None
            e["kind"] = None
        return e
