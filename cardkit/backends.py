"""Renderer backends.

A backend turns a component's cards into images. Every backend has the same
signature:

    render(game, components, options, ids=None, force=False) -> RenderResult

A component chooses its backend in game.yaml with `backend: <name>`; the
default is "html" (Jinja2 templates + CSS, rendered by Chromium). A second
backend, e.g. Typst for text-heavy cards, is added by registering a function
in BACKENDS.
"""

from __future__ import annotations

from typing import Callable

from cardkit.browser import RenderOptions, RenderResult, render_pages
from cardkit.html import build_html
from cardkit.project import Component, Game, GameError


def html_backend(
    game: Game,
    components: list[Component],
    options: RenderOptions,
    ids: list[str] | None = None,
    force: bool = False,
) -> RenderResult:
    page_root = options.out_dir / "html" if options.face and options.out_dir else None
    html = build_html(game, [c.name for c in components], ids, face=options.face, page_root=page_root)
    # Render every card that built, even if others failed, so all problems show at once.
    result = render_pages(game, html, options, force=force) if html.pages else RenderResult()
    result.issues = html.issues + result.issues
    return result


BACKENDS: dict[str, Callable[..., RenderResult]] = {"html": html_backend}


def render(
    game: Game,
    only: list[str] | None = None,
    options: RenderOptions | None = None,
    ids: list[str] | None = None,
    force: bool = False,
) -> RenderResult:
    """Render the chosen components (default all), each with its own backend."""
    options = options or RenderOptions()
    groups: dict[str, list[Component]] = {}
    for comp in game.rendered_components(only):
        if comp.backend not in BACKENDS:
            raise GameError(f"component {comp.name}: unknown backend {comp.backend!r}; known: {sorted(BACKENDS)}")
        groups.setdefault(comp.backend, []).append(comp)
    total = RenderResult()
    for backend, comps in groups.items():
        r = BACKENDS[backend](game, comps, options, ids=ids, force=force)
        total.rendered += r.rendered
        total.cached += r.cached
        total.issues += r.issues
    return total
