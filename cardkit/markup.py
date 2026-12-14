"""Card text markup.

Card text is Markdown with one addition: {asset_id} puts an asset inline,
sized to the surrounding text. "{farmer}{arrow} 2x {influence}" renders as
icons and text on one line, and wraps like text.

    **bold**, *italic*, line breaks, lists (in block mode)
"""

from __future__ import annotations

import html
import re
from typing import Callable

from markdown_it import MarkdownIt

ASSET_REF = re.compile(r"\{([A-Za-z0-9_]+)\}")

# breaks: a newline in a CSV cell is a line break on the card.
_md = MarkdownIt("commonmark", {"html": True, "breaks": True, "typographer": True}).enable(
    ["replacements", "smartquotes"]
)


def asset_refs(text: str) -> list[str]:
    return ASSET_REF.findall(text or "")


# An icon together with the punctuation and icons touching it, e.g. "({farmer})."
# or "{farmer}{arrow}", must not break across lines.
_ICON_WORD = re.compile(r"[^\s{}*_]*(?:\{[A-Za-z0-9_]+\}[^\s{}*_]*)+")


def expand_assets(text: str, icon_html: Callable[[str], str]) -> str:
    def word(m: re.Match) -> str:
        inner = ASSET_REF.sub(lambda a: icon_html(a.group(1)), m.group(0))
        return f'<span class="nobr">{inner}</span>'

    return _ICON_WORD.sub(word, text)


def icon_tag(asset_id: str, url: str) -> str:
    return (
        f'<img class="icon icon-{asset_id}" src="{html.escape(url, quote=True)}" '
        f'alt="{asset_id}">'
    )


def render_inline(text, icon_html: Callable[[str], str]) -> str:
    """One paragraph of card text, no wrapping <p>."""
    if text is None:
        return ""
    return _md.renderInline(expand_assets(str(text), icon_html))


def render_block(text, icon_html: Callable[[str], str]) -> str:
    """Several paragraphs or lists of card text."""
    if text is None:
        return ""
    return _md.render(expand_assets(str(text), icon_html))
