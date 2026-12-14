"""cardkit check: everything that can be wrong with a game, as a list of issues.

Levels: error (the build is wrong), warning (it builds but should be fixed
before print), info (worth knowing, e.g. placeholders in use).
"""

from __future__ import annotations

from collections import Counter

from cardkit.html import Issue, build_html
from cardkit.markup import asset_refs
from cardkit.project import Game, schema
from cardkit.rules import extract_rule_cards

MEDIA = {".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif", ".ttf", ".otf", ".woff", ".woff2"}


def check_game(game: Game, browser: bool = True) -> list[Issue]:
    issues: list[Issue] = []
    issues += check_data(game)
    issues += check_assets(game)
    issues += check_rules(game)
    issues += check_style(game)
    html = build_html(game)
    issues += html.issues
    if browser and html.pages:
        from cardkit.browser import render_pages

        issues += render_pages(game, html, screenshot=False).issues
    return _dedupe(issues)


def check_data(game: Game) -> list[Issue]:
    issues = []
    for comp in game.rendered_components():
        ids = Counter(r["id"] for r in comp.rows)
        for card_id, n in ids.items():
            if n > 1:
                issues.append(Issue("error", f"id {card_id!r} is used by {n} rows", comp.name))
        for row in comp.rows:
            count = row.get("count", 1)
            if count is not None and not isinstance(count, int):
                issues.append(Issue("error", f"count must be a whole number, got {count!r}", comp.name, row["id"]))
            for column, value in row.items():
                if isinstance(value, str):
                    for ref in asset_refs(value):
                        if ref not in game.assets:
                            issues.append(
                                Issue("error", f"column {column!r}: unknown asset {{{ref}}}", comp.name, row["id"])
                            )
        if not comp.rows:
            issues.append(Issue("warning", "no rows in the data file", comp.name))
    return issues


def check_assets(game: Game) -> list[Issue]:
    issues = []
    reg = game.assets
    # Card art named in a CSV asset column is described by its card (the style's subject template).
    card_assets = {row.get(col) for comp in game.rendered_components() for row in comp.rows
                   for col, spec in schema(comp).items() if spec.get("type") == "asset"}
    for asset_id in reg.ids():
        meta = reg.assets[asset_id]
        if meta.get("file") and reg.file(asset_id) is None:
            issues.append(Issue("warning", f"asset {asset_id!r}: file {meta['file']} not found, using a placeholder"))
        elif not meta.get("file"):
            issues.append(Issue("info", f"asset {asset_id!r} has no file yet, using a placeholder"))
        if not meta.get("description") and asset_id not in card_assets:
            issues.append(Issue("info", f"asset {asset_id!r} has no description"))
    for font in reg.fonts:
        if not (reg.assets_dir / font["file"]).exists():
            issues.append(Issue("error", f"font file {font['file']} not found"))
    known = {(reg.assets_dir / m["file"]).resolve() for m in reg.assets.values() if m.get("file")}
    known |= {(reg.assets_dir / f["file"]).resolve() for f in reg.fonts}
    for path in sorted(reg.assets_dir.rglob("*")):
        if path.is_file() and path.suffix.lower() in MEDIA and path.resolve() not in known:
            issues.append(Issue("info", f"file {path.relative_to(reg.assets_dir)} is not in assets.yaml"))
    return issues


def check_rules(game: Game) -> list[Issue]:
    rules_path = game.root / game.config.get("rules", "rules.md")
    if not rules_path.exists():
        return [Issue("warning", f"no rules file at {rules_path.name}")]
    text = rules_path.read_text()
    issues = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for ref in asset_refs(line):
            if ref not in game.assets:
                issues.append(Issue("error", f"{rules_path.name} line {lineno}: unknown asset {{{ref}}}"))
    try:
        cards = extract_rule_cards(text)
    except ValueError as e:
        return issues + [Issue("error", f"{rules_path.name}: {e}")]
    ids = Counter(c.get("id") for c in cards)
    for card_id, n in ids.items():
        if n > 1:
            issues.append(Issue("error", f"{rules_path.name}: rule card id {card_id!r} used {n} times"))
    for c in cards:
        for key in ("id", "title"):
            if not c.get(key):
                issues.append(Issue("error", f"{rules_path.name} line {c['line']}: rule card has no {key!r}"))
    return issues


def check_style(game: Game) -> list[Issue]:
    """style.md: valid blocks, known models and post-steps, anchors that exist, subject fields."""
    from cardkit.art.models import get_model
    from cardkit.art.post import parse_steps
    from cardkit.art.prompt import assemble
    from cardkit.art.style import load_style
    from cardkit.project import GameError

    guide = load_style(game)
    issues = list(guide.issues)
    name = guide.path.name
    kinds_used = {m.get("kind", "icon") for m in game.assets.assets.values()}
    for kind, style in guide.kinds.items():
        where = f"{name} line {style.line} (kind {kind})"
        if kind not in kinds_used:
            issues.append(Issue("info", f"{where}: no asset in assets.yaml has this kind"))
        try:
            if style.model:
                get_model(style.model)
            parse_steps(style.post)
        except GameError as e:
            issues.append(Issue("error", f"{where}: {e}"))
        for a in style.anchors:
            if not (game.root / a).exists():
                issues.append(Issue("error", f"{where}: anchor {a} not found"))
        for asset_id, meta in game.assets.assets.items():
            if meta.get("kind", "icon") == kind:  # subject and prompt fields fill from the cards
                issues += [i for i in assemble(game, asset_id, guide).issues if i.level == "error"]
    return issues


def _dedupe(issues: list[Issue]) -> list[Issue]:
    seen = set()
    out = []
    for i in issues:
        key = (i.level, i.message, i.component, i.card)
        if key not in seen:
            seen.add(key)
            out.append(i)
    return out
