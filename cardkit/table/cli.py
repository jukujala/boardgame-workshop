"""cardkit table ...: play a game on a table, as a seat or as the referee."""

from __future__ import annotations

import argparse
import json
import time

from cardkit.project import load_game
from cardkit.table import store
from cardkit.table.core import REFEREE, TableError
from cardkit.table.render import CardInfo, entry_text, view_text


def _cards(table) -> CardInfo:
    game = load_game(table.header["game"])
    return store.card_info(game)


def _seat(by: str) -> str | None:
    return None if by == REFEREE else by


def _report(table, entries, by) -> None:
    cards = _cards(table)
    for e in entries:
        line = entry_text(table, e, _seat(by), cards)
        if line:
            print(line)


def _parse_tokens(items: list[str] | None) -> dict[str, int]:
    out = {}
    for item in items or []:
        kind, _, n = item.partition("=")
        if not n.isdigit():
            raise TableError(f"tokens are kind=count, like army=3, not {item!r}")
        if int(n):
            out[kind] = int(n)
    return out


def cmd_new(args) -> int:
    path = store.create(args.game, args.players, name=args.name, seed=args.seed, mode=args.mode)
    table = store.load(path)
    print(f"table {table.header['name']} at {path}")
    print(f"seats {', '.join(table.seats)}; seed {table.header['seed']}; commit {table.header['commit']}")
    return 0


def cmd_list(args) -> int:
    for name in store.list_tables():
        print(name)
    return 0


def cmd_view(args) -> int:
    table = store.load(store.table_dir(args.table))
    seat = args.seat
    if seat and seat not in table.seats:
        raise TableError(f"no seat {seat!r}; seats are {table.seats}")
    if args.json:
        v = table.view(seat)
        cards = _cards(table)
        for name, z in v["zones"].items():
            if z["cards"] is not None:
                summary = cards.summary(table, name, [c for c in z["cards"] if c is not None])
                if summary:
                    z["summary"] = summary
                z["cards"] = [None if c is None else {**cards.row(table, c), "id": table.short(c)}
                              for c in z["cards"]]
        print(json.dumps(v, indent=2, ensure_ascii=False, default=str))
    else:
        print(view_text(table, seat, _cards(table)))
    return 0


def cmd_log(args) -> int:
    table = store.load(store.table_dir(args.table))
    if args.seat and args.seat not in table.seats:
        raise TableError(f"no seat {args.seat!r}; seats are {table.seats}")
    cards = _cards(table)
    entries = table.log[-args.last:] if args.last else table.log
    for e in entries:
        if args.notes and e["op"] != "note":
            continue
        line = entry_text(table, e, args.seat, cards)
        if line:
            print(line)
    return 0


def _apply(args, entry: dict) -> int:
    with store.locked(store.table_dir(args.table)) as table:
        e = table.apply({**entry, "by": args.by, "tag": args.tag})
    _report(table, [e], args.by)
    return 0


def cmd_move(args) -> int:
    entry = {"op": "move", "card": args.card, "from": args.src, "to": args.dst}
    if args.bottom:
        entry["position"] = "bottom"
    return _apply(args, entry)


def cmd_tokens(args) -> int:
    return _apply(args, {"op": "tokens", "kind": args.kind, "n": args.n, "from": args.src, "to": args.dst})


def cmd_shuffle(args) -> int:
    return _apply(args, {"op": "shuffle", "zone": args.zone})


def cmd_visibility(args) -> int:
    return _apply(args, {"op": "visibility", "zone": args.zone, "visibility": args.visibility})


def cmd_note(args) -> int:
    return _apply(args, {"op": "note", "kind": args.kind, "text": " ".join(args.text)})


def cmd_commit(args) -> int:
    with store.locked(store.table_dir(args.table)) as table:
        entries = table.commit(args.by, args.name, args.src, tokens=_parse_tokens(args.tokens),
                               cards=args.cards, tag=args.tag)
    _report(table, entries, args.by)
    return 0


def cmd_reveal(args) -> int:
    with store.locked(store.table_dir(args.table)) as table:
        waiting = [s for s in table.seats if f"{args.name}:{s}" not in table.commit_zones(args.name)
                   or table.zones[f"{args.name}:{s}"]["visibility"] != "private"]
        if waiting and not args.force:
            raise TableError(f"not committed yet: {', '.join(waiting)} (--force to reveal anyway)")
        entries = table.reveal(args.by, args.name, tag=args.tag)
    _report(table, entries, args.by)
    print(view_text_commits(table, args.name))
    return 0


def view_text_commits(table, name: str) -> str:
    cards = _cards(table)
    lines = []
    for z in table.commit_zones(name):
        d = table.zones[z]
        what = [cards.describe(table, c) for c in d["cards"]]
        what += [f"{k} {v}" for k, v in sorted(d["tokens"].items())]
        lines.append(f"{z}: {', '.join(what) or 'nothing'}")
    return "\n".join(lines)


def _open_prompt(log: list, seat: str) -> dict | None:
    """The referee's last prompt to a seat, if the seat has not acted since."""
    for e in reversed(log):
        if e.get("by") == seat:
            return None
        if e["op"] == "note" and e.get("kind") == "prompt" and e.get("to") == seat:
            return e
    return None


def _wait_prompt(args, path) -> int:
    """`wait --prompt P2`: what a seat run by an agent waits on, safe to show that seat."""
    seat = args.prompt
    table = store.load(path)
    if seat not in table.seats:
        raise TableError(f"no seat {seat!r}; seats are {table.seats}")
    log = table.log
    start = args.after if args.after is not None else \
        max((e["seq"] for e in log if e.get("by") == seat), default=0)
    deadline = time.monotonic() + args.timeout
    while True:
        log = store.read_log(path)
        prompt = _open_prompt(log, seat)
        over = next((e for e in log if e["op"] == "note" and e.get("kind") == "score"), None)
        if over or (prompt and prompt["seq"] > start):
            table = store.load(path)
            _report(table, table.log[start:], seat)
            print("THE GAME IS OVER." if over else f"YOUR TURN: {prompt['text']}")
            print(f"seq {len(table.log)}")
            return 0
        if time.monotonic() >= deadline:
            print(f"no prompt to {seat} within {args.timeout:g} s; seq {len(log)}. Wait again.")
            return 1
        time.sleep(args.interval)


def cmd_wait(args) -> int:
    """Block until the log grows, or until a move by one of --by (of an --op); print the new moves.
    With --prompt SEAT: until the referee prompts that seat, shown as that seat sees it."""
    path = store.table_dir(args.table)
    if args.prompt:
        return _wait_prompt(args, path)
    table = store.load(path)
    for s in args.by or []:
        if s not in table.seats and s != REFEREE:
            raise TableError(f"no seat {s!r}; seats are {table.seats}")
    start = args.after if args.after is not None else len(table.log)
    deadline = time.monotonic() + args.timeout
    while True:
        log = store.read_log(path)
        new = log[start:]
        # a note by a seat waited for always ends the wait: it is usually a question for the referee
        if any((not args.by or e.get("by") in args.by)
               and (not args.op or e.get("op") in args.op or e.get("op") == "note") for e in new):
            table = store.load(path)
            _report(table, table.log[start:], REFEREE)
            print(f"seq {len(table.log)}")
            return 0
        if time.monotonic() >= deadline:
            what = (" " + "/".join(args.op) if args.op else "") + (" by " + ", ".join(args.by) if args.by else "")
            print(f"no move{what} after {start} "
                  f"within {args.timeout:g} s; seq {len(log)}")
            return 1
        time.sleep(args.interval)


def cmd_run(args) -> int:
    from cardkit.simulate import load_engine

    path = store.table_dir(args.table)
    table = store.load(path)
    game = load_game(table.header["game"])
    engine = load_engine(game)
    if not hasattr(engine, "run_table"):
        raise TableError(f"{game.id}'s engine.py has no run_table()")
    bots = {}
    for b in args.bot:
        seat, _, name = b.partition("=")
        if name not in engine.BOTS:
            raise TableError(f"--bot SEAT=NAME, NAME one of {', '.join(engine.BOTS)}")
        bots[seat] = name
    engine.run_table(path, game, bots)
    return 0


def cmd_serve(args) -> int:
    from cardkit.table.serve import serve

    serve(args.table, args.seat, port=args.port, open_browser=not args.no_open)
    return 0


def cmd_replay(args) -> int:
    from cardkit.table.replay import write_replay

    path = store.table_dir(args.table)
    out = write_replay(path, args.out)
    print(out)
    return 0


def cmd_rules(args) -> int:
    from cardkit.rules import extract_rule_cards, printable_markdown

    game = load_game(args.game)
    text = (game.root / game.config.get("rules", "rules.md")).read_text()
    if args.cards:
        for card in extract_rule_cards(text):
            print(f"## Rule card {card['id']}: {card.get('title', '')}\n\n{card['body']}\n")
    else:
        print(printable_markdown(text))
    return 0


def register(sub) -> None:
    table = sub.add_parser("table", help="play a game on a table: state, moves, views, log (no rules)")
    tsub = table.add_subparsers(dest="table_cmd", required=True)

    def actor(p):
        p.add_argument("table", help="table name (see 'table list') or folder")
        p.add_argument("--by", required=True, help=f"the seat making the move (P1, P2, ...) or {REFEREE}")
        p.add_argument("--tag", help="what the move means in the game, e.g. play_card, bid, take_pool")

    p = tsub.add_parser("new", help="a new table, set up by the game's setup.py")
    p.add_argument("game")
    p.add_argument("--players", type=int, required=True)
    p.add_argument("--name", help="default: <date>-<n>")
    p.add_argument("--seed", type=int, help="shuffles are reproducible from the seed")
    p.add_argument("--mode", default="players", choices=["players", "bookkeeping"],
                   help="who makes the mechanical moves: the players, or the referee")
    p.set_defaults(func=cmd_new)

    p = tsub.add_parser("list", help="tables under work/table/")
    p.set_defaults(func=cmd_list)

    p = tsub.add_parser("view", help="what one seat sees; without --seat, everything (referee)")
    p.add_argument("table")
    p.add_argument("--seat")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_view)

    p = tsub.add_parser("log", help="the moves so far, as a seat saw them")
    p.add_argument("table")
    p.add_argument("--seat")
    p.add_argument("--last", type=int, help="only the last N moves")
    p.add_argument("--notes", action="store_true", help="only notes: rulings, mistakes, questions")
    p.set_defaults(func=cmd_log)

    p = tsub.add_parser("move", help="move a card between zones")
    actor(p)
    p.add_argument("card", help="card id as shown in the view, or 'top' / 'bottom' of the source zone")
    p.add_argument("src", metavar="from")
    p.add_argument("dst", metavar="to")
    p.add_argument("--bottom", action="store_true", help="put it at the bottom (default: top)")
    p.set_defaults(func=cmd_move)

    p = tsub.add_parser("tokens", help="move tokens between zones")
    actor(p)
    p.add_argument("kind")
    p.add_argument("n", type=int)
    p.add_argument("src", metavar="from")
    p.add_argument("dst", metavar="to")
    p.set_defaults(func=cmd_tokens)

    p = tsub.add_parser("shuffle", help="shuffle a zone")
    actor(p)
    p.add_argument("zone")
    p.set_defaults(func=cmd_shuffle)

    p = tsub.add_parser("visibility", help="set a zone's visibility (public, top_public, private, hidden)")
    actor(p)
    p.add_argument("zone")
    p.add_argument("visibility")
    p.set_defaults(func=cmd_visibility)

    p = tsub.add_parser("commit", help="secretly commit tokens or cards (a bid) to <name>:<seat>")
    actor(p)
    p.add_argument("name", help="what is being committed, e.g. bid")
    p.add_argument("--from", dest="src", required=True, help="zone the tokens or cards come from")
    p.add_argument("--tokens", nargs="*", help="kind=count, e.g. army=3")
    p.add_argument("--cards", nargs="*", help="card ids")
    p.set_defaults(func=cmd_commit)

    p = tsub.add_parser("reveal", help="reveal every seat's commit <name> at once")
    actor(p)
    p.add_argument("name")
    p.add_argument("--force", action="store_true", help="reveal even if some seats have not committed")
    p.set_defaults(func=cmd_reveal)

    p = tsub.add_parser("note", help="record a ruling, mistake, question or other note")
    actor(p)
    p.add_argument("--kind", default="note", choices=["note", "ruling", "mistake", "question", "info", "score"])
    p.add_argument("text", nargs="+")
    p.set_defaults(func=cmd_note)

    p = tsub.add_parser("wait", help="block until the log grows (or a seat moves), then print the new moves")
    p.add_argument("table")
    p.add_argument("--by", nargs="*", help="wait for a move by one of these seats; earlier moves print too")
    p.add_argument("--op", nargs="*", help="only a move of one of these ops (or a note) ends the wait, e.g. commit; "
                   "the others print with it")
    p.add_argument("--prompt", metavar="SEAT", help="for a seat played by an agent: wait until the referee "
                   "(cardkit table run) prompts this seat, or the game ends; prints the moves since the seat "
                   "last acted, as it sees them, then the prompt")
    p.add_argument("--after", type=int, help="the seq to wait past (default: the current one); "
                   "note the seq before telling the person to move, so a quick move is not missed")
    p.add_argument("--timeout", type=float, default=600, help="seconds; exit 1 if nothing came (default 600)")
    p.add_argument("--interval", type=float, default=0.5, help=argparse.SUPPRESS)
    p.set_defaults(func=cmd_wait)

    p = tsub.add_parser("run", help="the game's engine.py referees the table: bots play their seats, "
                                    "people decide on the seat page, the engine keeps the books")
    p.add_argument("table")
    p.add_argument("--bot", action="append", default=[], metavar="SEAT=NAME",
                   help="a bot plays this seat, e.g. P2=greedy; a seat without one is a person's")
    p.set_defaults(func=cmd_run)

    p = tsub.add_parser("serve", help="a page in the browser for a person playing one seat (without --seat: spectator)")
    p.add_argument("table")
    p.add_argument("--seat", help="the seat the person plays; leave out for a read-only view of everything")
    p.add_argument("--port", type=int, default=8100)
    p.add_argument("--no-open", action="store_true", help="do not open a browser")
    p.set_defaults(func=cmd_serve)

    p = tsub.add_parser("replay", help="a read-only HTML page that steps through the log")
    p.add_argument("table")
    p.add_argument("-o", "--out", help="default: <table>/replay.html")
    p.set_defaults(func=cmd_replay)

    p = tsub.add_parser("rules", help="the rules as players read them (no design notes); --cards: rule cards")
    p.add_argument("game")
    p.add_argument("--cards", action="store_true")
    p.set_defaults(func=cmd_rules)

