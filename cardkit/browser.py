"""HTML backend: render card pages to PNG with headless Chromium (Playwright).

One browser session renders every page. A page is re-rendered only when its
HTML, any file it uses (CSS, images, fonts) or the render options changed
since the last build.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlencode

from PIL import Image

from cardkit.html import HtmlBuild, Page
from cardkit.issues import Issue
from cardkit.project import Game
from cardkit.sizes import mm_to_css_px


@dataclass
class RenderOptions:
    """How to render. The defaults give the raw card face at the game's DPI.

    bleed and safe are in mm of the face. pixels_per_mm overrides the DPI, for
    exports that need an exact pixel size. face overrides the face size
    ({width, height} in mm) of every card rendered, so the layout reflows to
    another shape; the pages then go under out_dir/html.
    """

    scale: float = 1.0
    bleed: float = 0.0
    safe: float | None = None
    pixels_per_mm: float | None = None
    out_dir: Path | None = None  # default build/png
    label: str = ""  # prefix for issues, e.g. the export target
    face: dict | None = None  # {width, height} in mm; default each component's face

    def key(self) -> str:
        face = f" face={self.face['width']}x{self.face['height']}" if self.face else ""
        return f"scale={self.scale} bleed={self.bleed} safe={self.safe} ppmm={self.pixels_per_mm}{face}"

    def query(self) -> str:
        q = {}
        if self.bleed:
            q["bleed"] = f"{self.bleed}mm"
        if self.safe:
            q["safe"] = f"{self.safe}mm"
        return ("?" + urlencode(q)) if q else ""


@dataclass
class RenderResult:
    rendered: list[Path] = field(default_factory=list)
    cached: list[Path] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)


def png_path(game: Game, component: str, card_id: str, out_dir: Path | None = None) -> Path:
    return (out_dir or game.build_dir / "png") / component / f"{card_id}.png"


def _fit_screenshot(path: Path, css: list[float], ppmm: float) -> None:
    """Make a screenshot exactly the card's size (css: width and height in CSS px).

    Chromium paints the card to the nearest whole CSS pixel and rounds the
    screenshot up to one, which at print resolution is several image pixels of
    white page at the right and bottom edge. Cut those off, and repeat the
    card's last pixels where it was painted short of its size."""
    scale = ppmm * 25.4 / 96  # image px per CSS px
    want = [round(v * scale) for v in css]
    with Image.open(path) as img:
        painted = [min(w, int(round(v) * scale), have) for w, v, have in zip(want, css, img.size)]
        if img.size == tuple(want) and painted == want:
            return
        w, h = painted
        out = Image.new(img.mode, tuple(want))
        card = img.crop((0, 0, w, h))
        out.paste(card, (0, 0))
    if want[0] > w:
        out.paste(card.crop((w - 1, 0, w, h)).resize((want[0] - w, h)), (w, 0))
    if want[1] > h:
        out.paste(out.crop((0, h - 1, want[0], h)).resize((want[0], want[1] - h)), (0, h))
    out.save(path)


# Raise when the renderer's output changes, so cached images are made again.
RENDERER_VERSION = 2  # 2: screenshots cut to the card's exact size (_fit_screenshot)


def _page_hash(page: Page, dpi: int, options: RenderOptions) -> str:
    h = hashlib.sha256()
    h.update(f"renderer={RENDERER_VERSION} dpi={dpi} {options.key()}\n".encode())
    h.update(page.path.read_bytes())
    for dep in sorted(page.deps):
        try:
            h.update(dep.read_bytes() if dep.suffix in (".css", ".js") else b"")
            st = dep.stat()
            h.update(f"{dep}:{st.st_size}:{st.st_mtime_ns}\n".encode())
        except FileNotFoundError:
            h.update(f"{dep}:missing\n".encode())
    return h.hexdigest()


def render_pages(
    game: Game,
    html: HtmlBuild,
    options: RenderOptions | None = None,
    screenshot: bool = True,
    force: bool = False,
) -> RenderResult:
    """Load every page in Chromium, collect layout issues, and save PNGs.

    With screenshot=False this is a layout check only (used by `cardkit check`).
    """
    from playwright.sync_api import sync_playwright

    options = options or RenderOptions()
    result = RenderResult()
    out_root = options.out_dir or game.build_dir / "png"
    cache_file = out_root / "render_cache.json"
    cache = json.loads(cache_file.read_text()) if cache_file.exists() else {}
    dpi = game.dpi
    css_px_per_mm = mm_to_css_px(1)
    ppmm = options.pixels_per_mm or dpi / 25.4 * options.scale
    device_scale = ppmm / css_px_per_mm
    prefix = f"{options.label}: " if options.label else ""

    def add_issues(page, items):
        for i in items:
            result.issues.append(Issue(i["level"], prefix + i["message"], page.component, page.card_id))

    todo = []
    for page in html.pages:
        out = png_path(game, page.component, page.card_id, out_root)
        key = f"{page.component}/{page.card_id}"
        digest = _page_hash(page, dpi, options)
        if screenshot and not force and out.exists() and cache.get(key, {}).get("hash") == digest:
            result.cached.append(out)
            add_issues(page, cache[key].get("issues", []))
            continue
        todo.append((page, out, key, digest))

    if not todo:
        return result

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(device_scale_factor=device_scale)
        tab = context.new_page()
        current_size = None
        for page, out, key, digest in todo:
            face = options.face or game.components[page.component].face
            vw = int(mm_to_css_px(face["width"] + 2 * options.bleed)) + 2
            vh = int(mm_to_css_px(face["height"] + 2 * options.bleed)) + 2
            if current_size != (vw, vh):
                tab.set_viewport_size({"width": vw, "height": vh})
                current_size = (vw, vh)
            tab.goto(page.path.resolve().as_uri() + options.query())
            tab.wait_for_function("window.__cardkit && window.__cardkit.ready", timeout=15000)
            page_issues = tab.evaluate("window.__cardkit.issues")
            add_issues(page, page_issues)
            if screenshot:
                out.parent.mkdir(parents=True, exist_ok=True)
                tab.locator(".card").screenshot(path=str(out), animations="disabled")
                _fit_screenshot(out, [mm_to_css_px(face[side] + 2 * options.bleed) for side in ("width", "height")], ppmm)
                cache[key] = {"hash": digest, "issues": page_issues}
                result.rendered.append(out)
        browser.close()

    if screenshot:
        out_root.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(cache, indent=1))
    return result
