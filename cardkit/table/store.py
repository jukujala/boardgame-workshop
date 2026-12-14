"""Tables on disk: work/table/<game>/<name>/ holds table.json (header) and log.jsonl.

There is no state file: every command replays the log. A lock file makes
commands from several seats at once (simultaneous bids) safe.

Replaying costs time linear in the log for each command, so quadratic over a
game. A card game of a few hundred moves replays in milliseconds; a long board
game would want a snapshot (state at move n, checked against the log) here.
"""

from __future__ import annotations

import contextlib
import datetime
import fcntl
import importlib.util
import json
import os
import subprocess
from pathlib import Path

from cardkit.project import REPO_ROOT, Game, load_game
from cardkit.table.core import SETUP, Table, TableError

TABLES_DIR = REPO_ROOT / "work" / "table"


def table_dir(ref: str) -> Path:
    """A table folder from a path, or a name under work/table/<game>/."""
    p = Path(ref)
    if (p / "table.json").exists():
        return p
    found = sorted(TABLES_DIR.glob(f"*/{ref}/table.json"))
    if len(found) == 1:
        return found[0].parent
    if not found:
        raise TableError(f"no table {ref!r}; tables: {', '.join(list_tables()) or 'none'}")
    raise TableError(f"table name {ref!r} is in several games; give the path")


def list_tables() -> list[str]:
    return sorted(p.parent.name for p in TABLES_DIR.glob("*/*/table.json"))


def _commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT,
                              capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def read_log(path: Path) -> list[dict]:
    log_file = path / "log.jsonl"
    if not log_file.exists():
        return []
    text = log_file.read_text()
    if not text.endswith("\n"):  # a reader without the lock can see a line still being written
        text = text[: text.rfind("\n") + 1]
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def load(path: Path) -> Table:
    header = json.loads((path / "table.json").read_text())
    return Table.replay(header, read_log(path))


@contextlib.contextmanager
def locked(path: Path):
    """Replay the table under a lock; append whatever the block adds to the log."""
    with open(path / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        table = load(path)
        before = len(table.log)
        yield table
        new = table.log[before:]
        if new:
            with open(path / "log.jsonl", "a") as f:
                for entry in new:
                    f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def load_setup(game: Game):
    path = game.root / "setup.py"
    if not path.exists():
        raise TableError(f"{game.id} has no setup.py, so it cannot be put on a table")
    spec = importlib.util.spec_from_file_location(f"cardkit_setup.{game.id}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def create(game_ref: str, players: int, name: str | None = None, seed: int | None = None,
           mode: str = "players") -> Path:
    """Make a table and run the game's setup.py on it."""
    game = load_game(game_ref)
    setup = load_setup(game)
    seats = [f"P{i}" for i in range(1, players + 1)]
    today = datetime.date.today().isoformat()
    if name is None:
        n = 1
        while (TABLES_DIR / game.id / f"{today}-{n}").exists():
            n += 1
        name = f"{today}-{n}"
    path = TABLES_DIR / game.id / name
    if path.exists():
        raise TableError(f"table {name!r} already exists at {path}")
    header = {
        "game": game.id,
        "name": name,
        "seats": seats,
        "seed": seed if seed is not None else int.from_bytes(os.urandom(4), "big"),
        "commit": _commit(),
        "created": datetime.datetime.now().isoformat(timespec="seconds"),
        "mode": mode,
    }
    table = Table(header)
    setup.setup(table, game, SETUP)
    path.mkdir(parents=True)
    (path / "table.json").write_text(json.dumps(header, indent=2) + "\n")
    with open(path / "log.jsonl", "w") as f:
        for entry in table.log:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return path


def card_info(game: Game):
    """How cards and zones read in text: FIELDS and the optional hooks from setup.py."""
    from cardkit.table.render import CardInfo

    try:
        hooks = load_setup(game)
    except TableError:
        hooks = None
    return CardInfo(game, card_fields(game), hooks)


def card_fields(game: Game) -> dict[str, list[str]]:
    """Columns shown for each component's cards: setup.py's FIELDS, or all but flavor and art."""
    try:
        fields = getattr(load_setup(game), "FIELDS", None)
    except TableError:
        fields = None
    if fields:
        return fields
    out = {}
    for comp in game.components.values():
        cols = comp.config.get("columns") or {}
        out[comp.name] = [c for c, spec in cols.items()
                          if c != "flavor" and not ((spec or {}).get("type") == "asset" and c == "art")]
    return out
