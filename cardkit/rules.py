"""rules.md: rule cards, and the printed rulebook (Typst backend).

rules.md is ordinary Markdown with two extra kinds of block:

    > [!design]
    > Designer notes. Never printed.

    ```rule-card
    id: I
    title: Setup
    ---
    Card body in Markdown, with {asset} icons.
    ```

Rule-card blocks become rows of a component whose data file is rules.md.
Both kinds are removed from the printed rulebook.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml
from markdown_it import MarkdownIt
from markdown_it.token import Token

from cardkit.markup import ASSET_REF

RULE_CARD = "rule-card"
DESIGN_MARK = re.compile(r"^\s*\[!design\]", re.IGNORECASE)

_md = MarkdownIt("commonmark", {"typographer": True}).enable(["replacements", "smartquotes"])


def extract_rule_cards(text: str) -> list[dict]:
    cards = []
    for tok in _md.parse(text):
        if tok.type == "fence" and tok.info.strip() == RULE_CARD:
            head, sep, body = tok.content.partition("\n---\n")
            if not sep:
                raise ValueError(f"rule-card at line {tok.map[0] + 1}: needs a '---' line after id and title")
            meta = yaml.safe_load(head) or {}
            meta = {k: str(v) if k == "id" else v for k, v in meta.items()}
            meta["body"] = body.strip()
            meta["line"] = tok.map[0] + 1
            cards.append(meta)
    return cards


# ------------------------------------------------------------ printable rules


def printable_tokens(text: str) -> list[Token]:
    """Tokens of rules.md without design notes, rule-card blocks or HTML comments."""
    tokens = _md.parse(text)
    out: list[Token] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.type == "blockquote_open" and _is_design_note(tokens, i):
            depth = 0
            while True:
                if tokens[i].type == "blockquote_open":
                    depth += 1
                elif tokens[i].type == "blockquote_close":
                    depth -= 1
                    if depth == 0:
                        break
                i += 1
        elif tok.type == "fence" and tok.info.strip() == RULE_CARD:
            pass
        elif tok.type == "html_block":
            pass
        else:
            out.append(tok)
        i += 1
    return out


def printable_markdown(text: str) -> str:
    """rules.md as players read it: the Markdown source without design notes,
    rule-card blocks or HTML comments (the blocks printable_tokens drops)."""
    tokens = _md.parse(text)
    lines = text.splitlines()
    drop: set[int] = set()
    for i, tok in enumerate(tokens):  # at any depth, as printable_tokens: also inside lists
        if tok.map is None:
            continue
        if (tok.type == "blockquote_open" and _is_design_note(tokens, i)) or \
           (tok.type == "fence" and tok.info.strip() == RULE_CARD) or tok.type == "html_block":
            drop.update(range(*tok.map))
    kept = [line for n, line in enumerate(lines) if n not in drop]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip() + "\n"


def _is_design_note(tokens: list[Token], i: int) -> bool:
    for tok in tokens[i + 1 : i + 4]:
        if tok.type == "inline":
            return bool(DESIGN_MARK.match(tok.content))
    return False


_TYPST_SPECIAL = re.compile(r"([\\*_#$@<>\[\]`~])")


def _typst_text(s: str, icon) -> str:
    parts = []
    last = 0
    for m in ASSET_REF.finditer(s):
        parts.append(_TYPST_SPECIAL.sub(r"\\\1", s[last : m.start()]).replace("//", "/\\/"))
        parts.append(icon(m.group(1)))
        last = m.end()
    parts.append(_TYPST_SPECIAL.sub(r"\\\1", s[last:]).replace("//", "/\\/"))
    return "".join(parts)


def _inline_to_typst(children: list[Token], icon) -> str:
    out = []
    for c in children:
        if c.type == "text":
            out.append(_typst_text(c.content, icon))
        elif c.type == "strong_open":
            out.append("#strong[")
        elif c.type == "em_open":
            out.append("#emph[")
        elif c.type in ("strong_close", "em_close"):
            out.append("]")
        elif c.type == "code_inline":
            out.append("#raw(" + _typst_string(c.content) + ")")
        elif c.type == "softbreak":
            out.append(" ")
        elif c.type == "hardbreak":
            out.append(" \\\n")
        elif c.type == "link_open":
            out.append(f"#link({_typst_string(c.attrGet('href') or '')})[")
        elif c.type == "link_close":
            out.append("]")
        elif c.type == "html_inline":
            pass
        else:
            out.append(_typst_text(c.content, icon))
    text = "".join(out)
    # A line starting with these would become a heading, list or enum in Typst.
    return re.sub(r"^([=+\-]|\d+\.)", r"\\\1", text)


def _typst_string(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def markdown_to_typst(text: str, icon) -> str:
    """Convert printable Markdown to Typst markup. icon(asset_id) gives Typst for an icon."""
    out: list[str] = []
    lists: list[str] = []  # stack of "-" or "+"
    for tok in printable_tokens(text):
        t = tok.type
        if t == "heading_open":
            out.append("=" * int(tok.tag[1]) + " ")
        elif t == "heading_close":
            out.append("\n\n")
        elif t == "bullet_list_open":
            lists.append("-")
        elif t == "ordered_list_open":
            lists.append("+")
        elif t in ("bullet_list_close", "ordered_list_close"):
            lists.pop()
            if not lists:
                out.append("\n")
        elif t == "list_item_open":
            out.append("  " * (len(lists) - 1) + lists[-1] + " ")
        elif t == "paragraph_close":
            out.append("\n" if lists else "\n\n")
        elif t == "inline":
            out.append(_inline_to_typst(tok.children or [], icon))
        elif t == "fence" or t == "code_block":
            out.append("```\n" + tok.content + "```\n\n")
        elif t == "hr":
            out.append("#line(length: 100%)\n\n")
        elif t == "blockquote_open":
            out.append("#quote(block: true)[\n")
        elif t == "blockquote_close":
            out.append("]\n\n")
    return "".join(out)


RULEBOOK_PREAMBLE = """\
#set page(paper: "a4", margin: (x: 22mm, y: 20mm), numbering: "1")
#set text(font: ("Tinos", "Libertinus Serif"), size: 11pt, lang: "en")
#set par(justify: true, leading: 0.62em)
#show heading.where(level: 1): it => align(center, text(size: 22pt, it.body))
#show heading: set block(above: 1.4em, below: 0.7em)
"""


def build_rulebook(game, out_path: Path) -> list[str]:
    """Compile rules.md to PDF with Typst. Returns warnings."""
    import typst

    rules_path = game.root / game.config.get("rules", "rules.md")
    warnings: list[str] = []

    def icon(asset_id: str) -> str:
        if asset_id not in game.assets:
            warnings.append(f"rules.md: unknown asset {{{asset_id}}}")
            return _typst_text("{" + asset_id + "}", lambda a: a)
        path = game.assets.path(asset_id, game.build_dir).resolve()
        rel = "/" + path.relative_to(game.root.resolve()).as_posix()
        return f'#box(baseline: 22%, image({_typst_string(rel)}, height: 1.25em))'

    body = markdown_to_typst(rules_path.read_text(), icon)
    preamble = game.config.get("rulebook", {}).get("preamble", RULEBOOK_PREAMBLE)
    src = out_path.with_suffix(".typ")
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text(preamble + "\n" + body)
    fonts_dir = game.assets.assets_dir / "fonts"
    typst.compile(
        str(src),
        output=str(out_path),
        root=str(game.root),
        font_paths=[str(fonts_dir)] if fonts_dir.is_dir() else [],
    )
    return warnings
