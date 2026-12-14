"""Turn game data into one HTML page per card.

Pipeline for one card:

    CSV row --> card dict --> card.py derive() (optional) --> render dict (JSON)
            --> template.html + style.css --> build/html/<component>/<id>.html

The HTML is the real card: the preview server shows it as is, and the browser
backend screenshots it to PNG. Nothing here needs a browser.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import jinja2
from markupsafe import Markup

from cardkit import markup
from cardkit.assets import UnknownAsset
from cardkit.issues import Issue  # noqa: F401 - re-exported
from cardkit.project import Component, Game

PACKAGE_DIR = Path(__file__).resolve().parent
STATIC_DIR = PACKAGE_DIR / "static"
TEMPLATES_DIR = PACKAGE_DIR / "templates"
BACK_ID = "_back"


@dataclass
class Page:
    """One generated HTML page and what it depends on, for the render cache."""

    component: str
    card_id: str
    path: Path
    deps: set[Path] = field(default_factory=set)
    copies: int = 1


@dataclass
class HtmlBuild:
    pages: list[Page] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(i.level == "error" for i in self.issues)


def html_dir(game: Game) -> Path:
    return game.build_dir / "html"


def load_derive(comp: Component):
    """The optional derive(card, game) function from components/<name>/card.py."""
    path = comp.dir / "card.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location(f"cardkit_components.{comp.name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, "derive", None)


def make_env(comp: Component, game: Game) -> jinja2.Environment:
    loaders = [jinja2.FileSystemLoader(str(comp.dir))]
    if (game.root / "templates").is_dir():
        loaders.append(jinja2.FileSystemLoader(str(game.root / "templates")))
    loaders.append(jinja2.FileSystemLoader(str(TEMPLATES_DIR)))
    return jinja2.Environment(
        loader=jinja2.ChoiceLoader(loaders),
        undefined=jinja2.StrictUndefined,
        autoescape=jinja2.select_autoescape(["html"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )


class _PageContext:
    """URL helpers for one page; records every file the page uses."""

    def __init__(self, game: Game, page_dir: Path):
        self.game = game
        self.page_dir = page_dir
        self.deps: set[Path] = set()

    def rel(self, path: Path) -> str:
        self.deps.add(Path(path))
        return Path(os.path.relpath(path, self.page_dir)).as_posix()

    def asset_url(self, asset_id: str) -> str:
        if not asset_id:
            raise UnknownAsset(str(asset_id), self.game.assets.ids())
        return self.rel(self.game.assets.path(asset_id, self.game.build_dir))

    def icon(self, asset_id: str) -> str:
        return markup.icon_tag(asset_id, self.asset_url(asset_id))

    def rich(self, text) -> Markup:
        # One inline box, so a flex parent (.center) keeps spaces between icons and words.
        return Markup('<span class="rich">' + markup.render_inline(text, self.icon) + "</span>")

    def md(self, text) -> Markup:
        return Markup('<div class="rich">' + markup.render_block(text, self.icon) + "</div>")

    @staticmethod
    def qr(text) -> Markup:
        """A QR code of `text` as inline SVG, filling its box (keep the box square).
        No quiet zone: leave a light margin around the box."""
        import segno

        svg = segno.make(str(text), error="m").svg_inline(border=0, omitsize=True, svgclass="qr-code", dark="#000")
        return Markup(svg)


def write_shared_files(game: Game) -> dict[str, Path]:
    """Copy cardkit's CSS/JS into build/ and write the generated assets.css."""
    out = game.build_dir / "html" / "_shared"
    out.mkdir(parents=True, exist_ok=True)
    files = {}
    for name in ("card.css", "card.js"):
        target = out / name
        src = STATIC_DIR / name
        if not target.exists() or target.read_bytes() != src.read_bytes():
            shutil.copyfile(src, target)
        files[name] = target
    assets_css = out / "assets.css"
    content = game.assets.css(lambda p: Path(os.path.relpath(p, out)).as_posix())
    if not assets_css.exists() or assets_css.read_text() != content:
        assets_css.write_text(content)
    files["assets.css"] = assets_css
    return files


def build_html(
    game: Game,
    only: list[str] | None = None,
    ids: list[str] | None = None,
    face: dict | None = None,
    page_root: Path | None = None,
) -> HtmlBuild:
    """Write a page per card. face ({width, height} in mm) overrides every
    component's face size, for exports that reflow the layout to another shape;
    give such pages their own page_root so they do not replace the raw cards'."""
    result = HtmlBuild()
    shared = write_shared_files(game)
    theme = game.root / game.config.get("theme", "theme.css")
    game_script = game.root / game.config["script"] if game.config.get("script") else None
    font_files = {game.assets.assets_dir / f["file"] for f in game.assets.fonts}
    json_dir = game.build_dir / "json"
    json_dir.mkdir(parents=True, exist_ok=True)

    for comp in game.rendered_components(only):
        result.issues += comp.issues
        # A data error in one row skips that card only; the rest still render
        # so their layout problems show. A component-level error skips all.
        if any(i.level == "error" and i.card is None for i in comp.issues):
            continue
        bad_rows = {i.card for i in comp.issues if i.level == "error"}
        template_path = comp.dir / "template.html"
        if not template_path.exists():
            result.issues.append(Issue("error", f"missing {template_path}", comp.name))
            continue
        env = make_env(comp, game)
        try:
            derive = load_derive(comp)
        except Exception as e:  # noqa: BLE001 - report any error in user code
            result.issues.append(Issue("error", f"card.py failed to load: {e!r}", comp.name))
            continue
        page_dir = (page_root or html_dir(game)) / comp.name
        page_dir.mkdir(parents=True, exist_ok=True)
        comp_face = face or comp.face
        render_dicts = []

        jobs = [(row["id"], "template.html", row) for row in comp.rows]
        back = _back_template(comp)
        if back:
            jobs.append((BACK_ID, back, {"id": BACK_ID}))

        for card_id, template_name, row in jobs:
            if ids and card_id not in ids and card_id != BACK_ID:
                continue
            if card_id in bad_rows:
                continue
            card = dict(row)
            if derive and card_id != BACK_ID:
                try:
                    card.update(derive(dict(card), game.config) or {})
                except Exception as e:  # noqa: BLE001
                    result.issues.append(Issue("error", f"card.py derive(): {e!r}", comp.name, card_id))
                    continue
            ctx = _PageContext(game, page_dir)
            stylesheets = [ctx.rel(shared["card.css"]), ctx.rel(shared["assets.css"])]
            if theme.exists():
                stylesheets.append(ctx.rel(theme))
            if (comp.dir / "style.css").exists():
                stylesheets.append(ctx.rel(comp.dir / "style.css"))
            # Game and component scripts, loaded before card.js so they can add hooks.
            scripts = [ctx.rel(p) for p in (game_script, comp.dir / "script.js") if p and p.exists()]
            try:
                html = env.get_template(template_name).render(
                    card=card,
                    component=comp.name,
                    face=comp_face,
                    game=game.config,
                    back_asset=comp.config.get("back"),
                    stylesheets=stylesheets,
                    scripts=scripts,
                    script=ctx.rel(shared["card.js"]),
                    asset=ctx.asset_url,
                    icon=lambda a, ctx=ctx: Markup(ctx.icon(a)),
                    rich=ctx.rich,
                    md=ctx.md,
                    qr=ctx.qr,
                )
            except UnknownAsset as e:
                result.issues.append(Issue("error", str(e), comp.name, card_id))
                continue
            except jinja2.TemplateError as e:
                where = f" (line {e.lineno})" if getattr(e, "lineno", None) else ""
                result.issues.append(Issue("error", f"template{where}: {e}", comp.name, card_id))
                continue
            except Exception as e:  # noqa: BLE001 - e.g. a filter applied to the wrong type
                result.issues.append(Issue("error", f"template: {e!r}", comp.name, card_id))
                continue
            path = page_dir / f"{card_id}.html"
            if not path.exists() or path.read_text() != html:
                path.write_text(html)
            ctx.deps |= font_files
            copies = comp.copies(row) if card_id != BACK_ID else 1
            result.pages.append(Page(comp.name, card_id, path, ctx.deps, copies))
            if card_id != BACK_ID:
                render_dicts.append(
                    {"component": comp.name, "id": card_id, "copies": copies, "card": card}
                )
        if not ids and not face:
            (json_dir / f"{comp.name}.json").write_text(
                json.dumps(render_dicts, indent=2, ensure_ascii=False, default=str)
            )
    return result


def _back_template(comp: Component) -> str | None:
    if (comp.dir / "back.html").exists():
        return "back.html"
    if comp.config.get("back"):
        return "back_image.html"
    return None
