"""Prompt assembly: style block + asset description + filled subject template.

Plain code, no LLM in between, so the same inputs always give the same prompt.
"""

from __future__ import annotations

import hashlib
import string
from dataclasses import dataclass, field
from pathlib import Path

from cardkit.art.style import KindStyle, StyleGuide, load_style
from cardkit.issues import Issue
from cardkit.project import Game, GameError, schema


@dataclass
class Use:
    """One place an asset is used: a card's asset column, or a component's back."""

    component: str
    card_id: str | None  # None for a back
    column: str
    row: dict | None = None


@dataclass
class Prompt:
    asset_id: str
    kind: str
    text: str  # what is sent, including the note
    base_text: str  # without the note; its hash is the asset's provenance
    style: KindStyle | None
    references: list[Path] = field(default_factory=list)
    uses: list[Use] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)

    @property
    def hash(self) -> str:
        return prompt_hash(self.base_text)


def prompt_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def asset_uses(game: Game, asset_id: str) -> list[Use]:
    """Cards whose asset-typed columns name the asset, and components that use it as back.

    Icons referenced in card text ({farmer}) are not listed: they are not the
    subject of the card, and the subject template is not filled from them.
    """
    uses = []
    for comp in game.rendered_components():
        if comp.config.get("back") == asset_id:
            uses.append(Use(comp.name, None, "back"))
        cols = [c for c, spec in schema(comp).items() if spec.get("type") == "asset"]
        for row in comp.rows:
            for col in cols:
                if row.get(col) == asset_id:
                    uses.append(Use(comp.name, row["id"], col, row))
    return uses


def fill_subject(template: str, uses: list[Use], extra: dict | None = None) -> tuple[list[str], list[Issue]]:
    """One line per card using the asset. extra: the style's `fields`, each looked up from a column."""
    lines, issues = [], []
    if not template:
        return lines, issues
    fields = {f for _, f, _, _ in string.Formatter().parse(template) if f}
    for use in uses:
        if use.row is None:
            continue
        missing = sorted(f for f in fields if f not in use.row and f not in (extra or {}))
        if missing:
            issues.append(Issue("error", f"subject template uses {missing}, which {use.component} does not have",
                                use.component, use.card_id))
            continue
        values = {k: "" if v is None else str(v) for k, v in use.row.items()}
        for name, spec in (extra or {}).items():
            key = values.get(spec["from"], "")
            if name in fields and key not in spec:
                issues.append(Issue("error", f"field {name!r} has no value for {spec['from']} {key!r}",
                                    use.component, use.card_id))
            values[name] = spec.get(key, "")
        line = " ".join(template.format_map(values).split())
        if line and line not in lines:
            lines.append(line)
    return lines, issues


def _fill_prompt(style: KindStyle, uses: list[Use], issues: list[Issue]) -> str:
    """The style prompt, with card fields filled in if it names any ({card_colour})."""
    if not any(f for _, f, _, _ in string.Formatter().parse(style.prompt) if f):
        return style.prompt
    filled, problems = fill_subject(style.prompt, uses, style.fields)
    issues += problems
    if len(filled) == 1:
        return filled[0]
    if not problems:
        why = "no card uses the asset" if not filled else "its cards fill it differently"
        issues.append(Issue("error", f"the {style.kind} prompt names card fields, but {why}"))
    return style.prompt


def assemble(game: Game, asset_id: str, guide: StyleGuide | None = None, note: str | None = None,
             extra_refs: list[Path] | None = None) -> Prompt:
    if asset_id not in game.assets:
        raise GameError(f"unknown asset {asset_id!r}; known: {', '.join(game.assets.ids())}")
    guide = guide or load_style(game)
    meta = game.assets.assets[asset_id]
    kind = meta.get("kind", "icon")
    style = guide.kinds.get(kind)
    issues = list(guide.issues)
    if style is None:
        where = guide.path.name if guide.exists else f"{guide.path.name} (missing)"
        issues.append(Issue("warning", f"no art-style block for kind {kind!r} in {where}; the prompt is the description only"))
    uses = asset_uses(game, asset_id)
    subjects, subject_issues = fill_subject(style.subject if style else "", uses, style.fields if style else None)
    issues += subject_issues
    description = " ".join(str(meta.get("description") or "").split())
    if not description and not subjects:
        issues.append(Issue("warning", f"asset {asset_id!r} has no description and no card fills the subject template"))

    parts = []
    if style:
        parts.append(_fill_prompt(style, uses, issues))
        if style.composition:
            parts.append(f"Composition: {style.composition}")
    subject = "\n".join(x for x in [description, *subjects] if x)
    subject = f"Subject: {subject}" if subject else ""
    if subject:
        parts.append(subject)
    if style and style.avoid:
        parts.append("Avoid: " + ", ".join(style.avoid) + ".")
    base = "\n\n".join(parts)
    text = base + (f"\n\nNote: {' '.join(note.split())}" if note else "")

    refs = []
    for a in style.anchors if style else []:
        p = (game.root / a).resolve()
        if p.exists():
            refs.append(p)
        else:
            issues.append(Issue("error", f"{guide.path.name}: anchor {a} of kind {kind!r} not found"))
    for p in extra_refs or []:
        p = Path(p).resolve()
        if not p.exists():
            raise GameError(f"reference image {p} not found")
        refs.append(p)
    return Prompt(asset_id, kind, text, base, style, refs, uses, issues)
