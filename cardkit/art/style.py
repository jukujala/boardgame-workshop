"""style.md: how every asset of a kind looks.

Prose for the human and the agent (world, palette, reasoning), plus one
fenced block per asset kind that cardkit reads:

    ```art-style
    kind: art
    prompt: Impressionist oil painting, loose brushwork, warm Mediterranean light.
    composition: Wide panorama, horizon in the upper third.
    avoid: [text, lettering, frames, borders, modern objects]
    subject: "{city}, {empire}. {flavor} Shown on a {card_colour} card."
    fields:                      # extra subject fields, looked up from a column
      card_colour: {from: empire, Egypt: sandstone, Greece: terracotta red}
    model: nano-banana-3
    background: opaque           # or transparent, for icons
    slot: {aspect: 2.6, width: 1000}   # fallback for assets no card uses yet
    post: [{crop: {position: 0.4}}, resize, {convert: webp}]
    anchors: []                  # accepted images, sent as references
    ```

`prompt` may name card fields too ({card_colour}), when each asset of the kind
belongs to one card. Only `kind` and `prompt` are required. `anchors` are paths relative to the
game folder. The prose around the blocks is never sent to a model.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml
from markdown_it import MarkdownIt

from cardkit.issues import Issue

BLOCK = "art-style"
KEYS = {"kind", "prompt", "composition", "avoid", "subject", "fields", "model", "background", "slot", "post", "anchors"}
_md = MarkdownIt("commonmark")


@dataclass
class KindStyle:
    kind: str
    prompt: str
    composition: str = ""
    avoid: list[str] = field(default_factory=list)
    subject: str = ""
    fields: dict = field(default_factory=dict)  # name -> {from: column, <value>: text, ...}
    model: str | None = None
    background: str | None = None
    slot: dict = field(default_factory=dict)
    post: list = field(default_factory=list)
    anchors: list[str] = field(default_factory=list)
    line: int = 0


@dataclass
class StyleGuide:
    path: Path
    kinds: dict[str, KindStyle] = field(default_factory=dict)
    issues: list[Issue] = field(default_factory=list)

    @property
    def exists(self) -> bool:
        return self.path.exists()


def style_path(game) -> Path:
    return game.root / game.config.get("style", "style.md")


def load_style(game) -> StyleGuide:
    """The game's style guide. A missing style.md is an empty guide, not an error."""
    guide = StyleGuide(style_path(game))
    if guide.exists:
        parse_style(guide.path.read_text(), guide)
    return guide


def parse_style(text: str, guide: StyleGuide) -> StyleGuide:
    name = guide.path.name
    for tok in _md.parse(text):
        if tok.type != "fence" or tok.info.strip() != BLOCK:
            continue
        line = tok.map[0] + 1
        where = f"{name} line {line}"
        try:
            data = yaml.safe_load(tok.content) or {}
        except yaml.YAMLError as e:
            guide.issues.append(Issue("error", f"{where}: {BLOCK} block is not valid YAML: {e}"))
            continue
        if not isinstance(data, dict):
            guide.issues.append(Issue("error", f"{where}: {BLOCK} block must be a YAML mapping"))
            continue
        unknown = sorted(set(data) - KEYS)
        if unknown:
            guide.issues.append(Issue("error", f"{where}: unknown key(s) {unknown}; known: {sorted(KEYS)}"))
        kind, prompt = data.get("kind"), data.get("prompt")
        if not kind or not prompt:
            guide.issues.append(Issue("error", f"{where}: {BLOCK} block needs 'kind' and 'prompt'"))
            continue
        if kind in guide.kinds:
            guide.issues.append(Issue("error", f"{where}: kind {kind!r} is defined twice"))
            continue
        avoid = data.get("avoid") or []
        if isinstance(avoid, str):
            avoid = [avoid]
        background = data.get("background")
        if background not in (None, "transparent", "opaque"):
            guide.issues.append(Issue("error", f"{where}: background must be transparent or opaque, got {background!r}"))
        fields = data.get("fields") or {}
        if not isinstance(fields, dict) or not all(isinstance(v, dict) and "from" in v for v in fields.values()):
            guide.issues.append(Issue("error", f"{where}: fields maps a name to {{from: <column>, <value>: <text>, ...}}"))
            fields = {}
        slot = data.get("slot") or {}
        if not isinstance(slot, dict) or set(slot) - {"aspect", "width", "height"}:
            guide.issues.append(Issue("error", f"{where}: slot takes aspect, width and height, got {slot!r}"))
            slot = {}
        guide.kinds[str(kind)] = KindStyle(
            kind=str(kind),
            prompt=" ".join(str(prompt).split()),
            composition=" ".join(str(data.get("composition") or "").split()),
            avoid=[str(a) for a in avoid],
            subject=str(data.get("subject") or ""),
            fields={k: {str(a): str(b) for a, b in v.items()} for k, v in fields.items()},
            model=data.get("model"),
            background=background,
            slot=slot,
            post=list(data.get("post") or []),
            anchors=[str(a) for a in data.get("anchors") or []],
            line=line,
        )
    return guide
