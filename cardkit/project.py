"""Load a game folder: game.yaml, data files and the asset registry.

Everything returned here is plain JSON-serialisable data (dicts, lists, str,
numbers), plus a few paths. No images or fonts are loaded.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from cardkit.assets import AssetRegistry
from cardkit.issues import Issue
from cardkit.sizes import resolve_face

REPO_ROOT = Path(__file__).resolve().parent.parent
GAMES_DIR = REPO_ROOT / "games"


class GameError(Exception):
    """A problem in the game definition files that stops loading."""


@dataclass
class Component:
    """One component type, such as population_card, and its rows of data."""

    name: str
    config: dict
    game_root: Path
    dpi: int = 300
    rows: list[dict] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)  # data problems found while loading

    @property
    def kind(self) -> str:
        return self.config.get("kind", "card")

    @property
    def rendered(self) -> bool:
        """True for components with a template, False for e.g. wooden cubes."""
        return self.kind == "card"

    @property
    def dir(self) -> Path:
        return self.game_root / "components" / self.name

    @property
    def backend(self) -> str:
        return self.config.get("backend", "html")

    @property
    def face(self) -> dict:
        """Face size: width and height in mm, and px at the game's render DPI."""
        return resolve_face(self.config, self.dpi)

    def copies(self, row: dict) -> int:
        count = row.get("count", self.config.get("count", 1))
        return int(count) if count not in (None, "") else 1

    @property
    def total(self) -> int:
        if not self.rendered:
            return int(self.config.get("quantity", 0))
        return sum(self.copies(r) for r in self.rows)


@dataclass
class Game:
    root: Path
    config: dict
    components: dict[str, Component]
    assets: AssetRegistry
    build_root: Path | None = None  # default <game>/build; the art contact sheet builds elsewhere

    @property
    def id(self) -> str:
        return self.root.name

    @property
    def title(self) -> str:
        return self.config.get("title", self.id)

    @property
    def build_dir(self) -> Path:
        return self.build_root or self.root / "build"

    @property
    def assets_file(self) -> Path:
        return self.root / self.config.get("assets", "assets/assets.yaml")

    @property
    def dpi(self) -> int:
        return int(self.config.get("render", {}).get("dpi", 300))

    def rendered_components(self, only: list[str] | None = None) -> list[Component]:
        comps = [c for c in self.components.values() if c.rendered]
        if only:
            unknown = set(only) - {c.name for c in comps}
            if unknown:
                raise GameError(
                    f"unknown component(s) {sorted(unknown)}; "
                    f"rendered components are {[c.name for c in comps]}"
                )
            comps = [c for c in comps if c.name in only]
        return comps


def find_game(name_or_path: str | None) -> Path:
    """Resolve a game argument: a path to a folder with game.yaml, or a name under games/."""
    if name_or_path is None:
        # Inside a game folder?
        for p in [Path.cwd(), *Path.cwd().parents]:
            if (p / "game.yaml").exists():
                return p
        games = sorted(p.parent for p in GAMES_DIR.glob("*/game.yaml"))
        if len(games) == 1:
            return games[0]
        raise GameError(
            f"name a game: one of {[g.name for g in games]}" if games else "no games found"
        )
    p = Path(name_or_path)
    if (p / "game.yaml").exists():
        return p.resolve()
    if (GAMES_DIR / name_or_path / "game.yaml").exists():
        return GAMES_DIR / name_or_path
    raise GameError(f"no game.yaml at {p} or {GAMES_DIR / name_or_path}")


def load_game(name_or_path: str | None = None) -> Game:
    root = find_game(name_or_path)
    config = yaml.safe_load((root / "game.yaml").read_text()) or {}
    assets = AssetRegistry.load(root, config.get("assets", "assets/assets.yaml"))
    dpi = int((config.get("render") or {}).get("dpi", 300))
    components = {}
    for name, cconf in (config.get("components") or {}).items():
        comp = Component(name=name, config=cconf or {}, game_root=root, dpi=dpi)
        if comp.rendered:
            try:
                comp.face
            except ValueError as e:
                raise GameError(f"component {name}: {e}") from e
            comp.rows = load_rows(root, comp, assets)
        components[name] = comp
    return Game(root=root, config=config, components=components, assets=assets)


# ---------------------------------------------------------------- data files


def load_rows(root: Path, comp: Component, assets: AssetRegistry | None = None) -> list[dict]:
    source = comp.config.get("data")
    if not source:
        raise GameError(f"component {comp.name}: no 'data' file in game.yaml")
    path = root / source
    if not path.exists():
        raise GameError(f"component {comp.name}: data file {path} does not exist")
    if path.suffix == ".csv":
        raw_rows = read_csv(path)
        rows = apply_schema(comp, raw_rows, source, assets)
    elif path.suffix == ".md":
        from cardkit.rules import extract_rule_cards

        rows = extract_rule_cards(path.read_text())
    else:
        raise GameError(f"component {comp.name}: unsupported data file type {path.suffix}")
    for i, row in enumerate(rows):
        if row.get("id") in (None, ""):
            raise GameError(f"{source} row {i + 2}: missing 'id'")
        row["id"] = str(row["id"])
    return rows


def read_csv(path: Path) -> list[dict]:
    """Rows as dicts of stripped strings. Types come from the schema, never guessed."""
    with path.open(newline="", encoding="utf-8") as f:
        return [
            {k.strip(): (v or "").strip() for k, v in raw.items() if k and k.strip()}
            for raw in csv.DictReader(f)
        ]


# ---------------------------------------------------------------- schema
#
# components.<name>.columns in game.yaml:
#
#   columns:
#     name:       {type: text, required: true}
#     empire:     {type: enum, values: [Egypt, Greece, Persia]}
#     power:      {type: int, required: true}
#     population: {type: asset}
#
# Types: text, int, float, bool, enum, asset. Columns not declared stay text.

TYPES = ("text", "int", "float", "bool", "enum", "asset")
BUILTIN_COLUMNS = {"id": {"type": "text", "required": True}, "count": {"type": "int"}}
_INT = re.compile(r"^-?\d+$")
_FLOAT = re.compile(r"^-?(\d+\.?\d*|\.\d+)$")
_BOOL = {"true": True, "yes": True, "1": True, "false": False, "no": False, "0": False}


def schema(comp: Component) -> dict[str, dict]:
    declared = {k: (v or {}) for k, v in (comp.config.get("columns") or {}).items()}
    return {**BUILTIN_COLUMNS, **declared}


def apply_schema(comp: Component, raw_rows: list[dict], source: str, assets: AssetRegistry | None) -> list[dict]:
    cols = schema(comp)
    for name, spec in cols.items():
        if spec.get("type", "text") not in TYPES:
            comp.issues.append(Issue("error", f"column {name!r}: unknown type {spec.get('type')!r}; use one of {TYPES}", comp.name))
    present = set(raw_rows[0]) if raw_rows else set()
    for name, spec in cols.items():
        if raw_rows and name not in present and (spec.get("required") or name == "id"):
            comp.issues.append(Issue("error", f"{source}: required column {name!r} is missing", comp.name))
    if comp.config.get("columns") is not None:
        for name in sorted(present - set(cols)):
            comp.issues.append(Issue("info", f"column {name!r} is not declared in game.yaml, read as text", comp.name))
    rows = []
    for raw in raw_rows:
        row = {}
        for name, value in raw.items():
            spec = cols.get(name, {"type": "text"})
            row[name], problem = convert(value, spec, assets)
            if problem:
                comp.issues.append(Issue("error", f"column {name!r}: {problem}", comp.name, raw.get("id")))
        rows.append(row)
    return rows


def convert(value: str, spec: dict, assets: AssetRegistry | None = None):
    """Returns (value, problem). An empty cell is None."""
    kind = spec.get("type", "text")
    if value == "":
        return None, ("a value is required" if spec.get("required") else None)
    if kind == "int":
        return (int(value), None) if _INT.match(value) else (value, f"{value!r} is not a whole number")
    if kind == "float":
        return (float(value), None) if _FLOAT.match(value) else (value, f"{value!r} is not a number")
    if kind == "bool":
        v = _BOOL.get(value.lower())
        return (v, None) if v is not None else (value, f"{value!r} is not true/false")
    if kind == "enum":
        values = [str(v) for v in spec.get("values", [])]
        return (value, None) if value in values else (value, f"{value!r} is not one of {values}")
    if kind == "asset":
        if assets is not None and value not in assets:
            return value, f"unknown asset {value!r}"
        return value, None
    return value, None
