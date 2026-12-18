"""Exporters: fit the raw card faces to an export target.

A component lists its targets in game.yaml:

    exports:
      tgc:   {product: mini, fit: frame, frame_color: black, margin_px: 55, deck_id: ...}
      print: {width_mm: 44.45, fit: bleed, bleed_mm: 3}
      tts:   {}

Fit rules:

    raw    the raw face as is
    bleed  re-render the card page with bleed around the face, so backgrounds,
           lines and art marked as bleeding run past the cut. The face shape
           must match the trim (within 1%). Text and icons are checked against
           the target's safe zone.
    frame  put the face inside the product image minus margin_px (or margin_mm) on every side
           (default: bleed + safe zone), on a frame_color background. By default
           the raw face is scaled uniformly, so a face of another shape gets a
           wider border on two sides. With reflow: true the card is re-rendered
           with the face in the inner shape, so the border is even and nothing is
           stretched: the layout (in % and cqh) reflows and art is cropped anew.

Targets:

    tgc       The Game Crafter product images (trim + bleed at 300 DPI), optional upload
    pdf       print-and-play A4 sheets from the `print` target, with crop marks
    printenbind, mbprint, mpc
              print-ready files for a card printer (PRINTERS; docs/printers.md):
              PDF/X-1a with one card per page, or one PNG per card
    tts       Tabletop Simulator deck sheets of raw faces
    rulebook  rules.md to PDF via Typst

Ported from pycards.pdf, tts-utils and tgc-utils.
"""

from __future__ import annotations

import json
import logging
import math
import shutil
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from cardkit.backends import render
from cardkit.browser import RenderOptions, png_path
from cardkit.html import BACK_ID, _back_template
from cardkit.issues import Issue
from cardkit.project import Component, Game, GameError
from cardkit.sizes import INCH, TGC_DPI, TGC_PRODUCT_ALIASES, TGC_PRODUCTS, mm_to_px

log = logging.getLogger(__name__)

FITS = ("raw", "bleed", "frame")
SHAPE_TOLERANCE = 0.01


def export_dir(game: Game) -> Path:
    d = game.build_dir / "export"
    d.mkdir(parents=True, exist_ok=True)
    return d


@dataclass
class Target:
    """One export target of one component, resolved to physical numbers."""

    name: str
    comp: Component
    fit: str
    trim: tuple[float, float]  # mm
    bleed: float  # mm of the product
    safe: float  # mm of the product
    dpi: int
    conf: dict

    @property
    def k(self) -> float:
        """Product mm per face mm."""
        return self.trim[0] / self.comp.face["width"]

    @property
    def image_mm(self) -> tuple[float, float]:
        b = self.bleed if self.fit in ("bleed", "frame") else 0.0
        return (self.trim[0] + 2 * b, self.trim[1] + 2 * b)

    @property
    def image_px(self) -> tuple[int, int]:
        w, h = self.image_mm
        return (mm_to_px(w, self.dpi), mm_to_px(h, self.dpi))


def target(game: Game, comp: Component, name: str, defaults: dict | None = None) -> Target | None:
    """The component's target `name`, or None if it does not declare one and there is no default."""
    exports = comp.config.get("exports") or {}
    if name not in exports and defaults is None:
        return None
    conf = {**(defaults or {}), **(exports.get(name) or {})}
    fit = conf.get("fit", "raw")
    if fit not in FITS:
        raise GameError(f"{comp.name}.exports.{name}: fit must be one of {FITS}, got {fit!r}")
    face = comp.face
    if "product" in conf:
        conf["product"] = TGC_PRODUCT_ALIASES.get(conf["product"], conf["product"])
        if conf["product"] not in TGC_PRODUCTS:
            raise GameError(f"{comp.name}.exports.{name}: unknown product {conf['product']!r}; known: {sorted(TGC_PRODUCTS)}")
        p = TGC_PRODUCTS[conf["product"]]
        trim, bleed, safe, dpi = p["trim"], p["bleed"], p["safe"], TGC_DPI
    else:
        width = float(conf.get("width_mm", face["width"]))
        trim = (width, float(conf.get("height_mm", width * face["height"] / face["width"])))
        bleed = float(conf.get("bleed_mm", 0 if fit == "raw" else INCH / 8))
        safe = float(conf.get("safe_mm", INCH / 8))
        dpi = int(conf.get("dpi", game.dpi))
    t = Target(name, comp, fit, trim, bleed, safe, dpi, conf)
    if fit == "bleed":
        face_ratio = face["width"] / face["height"]
        trim_ratio = trim[0] / trim[1]
        if abs(face_ratio / trim_ratio - 1) > SHAPE_TOLERANCE:
            raise GameError(
                f"{comp.name}.exports.{name}: fit 'bleed' needs the face shape to match the trim, but the face is "
                f"{face['px'][0]}x{face['px'][1]} px ({face_ratio:.3f}) and the trim {trim[0]}x{trim[1]} mm "
                f"({trim_ratio:.3f}). Use fit: frame, or change the face size."
            )
    return t


def _card_ids(comp: Component, game: Game, with_back: bool = True) -> list[str]:
    ids = [r["id"] for r in comp.rows]
    # From the config, not from a file left in build/ by an earlier build.
    if with_back and _back_template(comp):
        ids.append(BACK_ID)
    return ids


def fitted_images(game: Game, t: Target) -> tuple[dict[str, Path], list[Issue]]:
    """Image of every card (and the back) for this target, by card id."""
    comp = t.comp
    ids = _card_ids(comp, game)
    if t.fit == "raw":
        paths = {i: png_path(game, comp.name, i) for i in ids}
        return {i: p for i, p in paths.items() if p.exists()}, []
    out_dir = export_dir(game) / "_fitted" / t.name
    if t.fit == "bleed":
        opts = RenderOptions(
            bleed=t.bleed / t.k,
            safe=t.safe / t.k,
            pixels_per_mm=t.dpi / INCH * t.k,
            out_dir=out_dir,
            label=t.name,
        )
        result = render(game, [comp.name], opts)
        paths, missing = _produced(game, t, ids, result, out_dir)
        for path in paths.values():
            _ensure_size(path, t.image_px)
        return paths, result.issues + missing
    # frame
    full = t.image_px
    if t.conf.get("margin_px") is not None:
        margin = int(t.conf["margin_px"])
    else:
        margin = mm_to_px(float(t.conf.get("margin_mm", t.bleed + t.safe)), t.dpi)
    inner = (full[0] - 2 * margin, full[1] - 2 * margin)
    color = t.conf.get("frame_color", "black")
    issues: list[Issue] = []
    faces = {i: png_path(game, comp.name, i) for i in ids}
    if t.conf.get("reflow"):
        faces, issues = _reflowed_faces(game, t, ids, inner, out_dir / "_reflow")
    paths = {}
    for card_id in faces:
        img = Image.open(faces[card_id]).convert("RGB")
        s = min(inner[0] / img.width, inner[1] / img.height)
        size = (round(img.width * s), round(img.height * s))
        canvas = Image.new("RGB", full, color)
        canvas.paste(img.resize(size, Image.LANCZOS), ((full[0] - size[0]) // 2, (full[1] - size[1]) // 2))
        path = out_dir / comp.name / f"{card_id}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(path)
        paths[card_id] = path
    return paths, issues


def _reflowed_faces(
    game: Game, t: Target, ids: list[str], inner: tuple[int, int], out_dir: Path
) -> tuple[dict[str, Path], list[Issue]]:
    """Re-render the cards with the face in the shape of `inner` px: same height
    in mm as the raw face, width to match, screenshot at exactly `inner`."""
    face = t.comp.face
    height = face["height"]
    width = height * inner[0] / inner[1]
    # px as resolve_face gives it: at the game's DPI, so templates read the same fields.
    reflowed = {"width": width, "height": height, "px": (mm_to_px(width, game.dpi), face["px"][1])}
    opts = RenderOptions(
        face=reflowed,
        pixels_per_mm=inner[1] / height,
        out_dir=out_dir,
        label=t.name,
    )
    result = render(game, [t.comp.name], opts)
    paths, missing = _produced(game, t, ids, result, out_dir)
    for path in paths.values():
        _ensure_size(path, inner)
    return paths, result.issues + missing


def _produced(game: Game, t: Target, ids: list[str], result, out_dir: Path) -> tuple[dict[str, Path], list[Issue]]:
    """The images of `ids` that this render wrote or found current in its cache.
    A card whose page failed (e.g. a template error) is left out with an error,
    never replaced by a stale image from an earlier export."""
    fresh = set(result.rendered) | set(result.cached)
    paths, missing = {}, []
    for card_id in ids:
        path = png_path(game, t.comp.name, card_id, out_dir)
        if path in fresh:
            paths[card_id] = path
        else:
            missing.append(Issue("error", f"{t.name}: card was not rendered; left out of the export", t.comp.name, card_id))
    return paths, missing


def _ensure_size(path: Path, px: tuple[int, int]) -> None:
    """Chromium can be a pixel off from rounding; make the image exactly the product size."""
    img = Image.open(path)
    if img.size != px:
        img.convert("RGB").resize(px, Image.LANCZOS).save(path)


def _copies(comp: Component, paths: dict[str, Path]) -> list[Path]:
    out = []
    for row in comp.rows:
        if row["id"] in paths:  # a card that failed to render is reported, not exported
            out += [paths[row["id"]]] * comp.copies(row)
    return out


# ------------------------------------------------------------------ PDF


A4 = (210.0, 297.0)
PAGE_MARGIN = 10.0
MARK = 4.0  # crop mark length, mm


def export_pdf(game: Game, backs: bool = False) -> tuple[list[Path], list[Issue]]:
    """Print-and-play PDF from each component's `print` target (default: raw face size)."""
    from playwright.sync_api import sync_playwright

    pages, issues = [], []
    for comp in game.rendered_components():
        t = target(game, comp, "print", defaults={"fit": "raw"})
        paths, found = fitted_images(game, t)
        issues += found
        cards = _copies(comp, paths)
        if not cards:
            continue
        cw, ch = t.image_mm
        cols = int((A4[0] - 2 * PAGE_MARGIN) // cw)
        rows = int((A4[1] - 2 * PAGE_MARGIN) // ch)
        if cols < 1 or rows < 1:
            raise GameError(f"{comp.name} does not fit on A4")
        per_page = cols * rows
        x0, y0 = (A4[0] - cols * cw) / 2, (A4[1] - rows * ch) / 2
        bleed = (cw - t.trim[0]) / 2
        back_png = paths.get(BACK_ID)
        for start in range(0, len(cards), per_page):
            chunk = cards[start : start + per_page]
            pages.append(_pdf_page(chunk, cols, x0, y0, cw, ch, bleed, mirror=False))
            if backs and back_png:
                pages.append(_pdf_page([back_png] * len(chunk), cols, x0, y0, cw, ch, bleed, mirror=True))

    out = export_dir(game) / "print_and_play.pdf"
    html_path = out.with_suffix(".html")
    html_path.write_text(
        "<!DOCTYPE html><html><head><meta charset='utf-8'><style>"
        "@page { size: A4; margin: 0 } body { margin: 0 }"
        ".page { position: relative; width: 210mm; height: 297mm; page-break-after: always; overflow: hidden }"
        ".page img { position: absolute; display: block }"
        ".mark { position: absolute; background: black }"
        "</style></head><body>" + "".join(pages) + "</body></html>"
    )
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(html_path.resolve().as_uri(), wait_until="load")
        page.pdf(path=str(out), width="210mm", height="297mm", print_background=True)
        browser.close()
    return [out], issues


def _pdf_page(cards, cols, x0, y0, cw, ch, bleed, mirror) -> str:
    """Cards keep their bleed; crop marks in the page margin mark the trim."""
    parts = ['<div class="page">']
    for i, png in enumerate(cards):
        r, c = divmod(i, cols)
        if mirror:  # long-edge duplex: backs mirror left-right
            c = cols - 1 - c
        parts.append(
            f'<img src="{png.resolve().as_uri()}" style="left:{x0 + c * cw}mm; top:{y0 + r * ch}mm; '
            f'width:{cw}mm; height:{ch}mm">'
        )
    used_rows = (len(cards) + cols - 1) // cols
    used_cols = min(len(cards), cols)
    xs = sorted({x0 + c * cw + bleed for c in range(used_cols)} | {x0 + (c + 1) * cw - bleed for c in range(used_cols)})
    ys = sorted({y0 + r * ch + bleed for r in range(used_rows)} | {y0 + (r + 1) * ch - bleed for r in range(used_rows)})
    if mirror:
        xs = sorted(A4[0] - x for x in xs)
    top, bottom = y0, y0 + used_rows * ch
    left, right = (A4[0] - x0 - used_cols * cw, A4[0] - x0) if mirror else (x0, x0 + used_cols * cw)
    w = 0.25
    for x in xs:
        parts.append(f'<div class="mark" style="left:{x - w / 2}mm; top:{top - MARK - 1}mm; width:{w}mm; height:{MARK}mm"></div>')
        parts.append(f'<div class="mark" style="left:{x - w / 2}mm; top:{bottom + 1}mm; width:{w}mm; height:{MARK}mm"></div>')
    for y in ys:
        parts.append(f'<div class="mark" style="top:{y - w / 2}mm; left:{left - MARK - 1}mm; height:{w}mm; width:{MARK}mm"></div>')
        parts.append(f'<div class="mark" style="top:{y - w / 2}mm; left:{right + 1}mm; height:{w}mm; width:{MARK}mm"></div>')
    parts.append("</div>")
    return "".join(parts)


# ------------------------------------------------------------------ card printers


@dataclass(frozen=True)
class Printer:
    """A card printer that takes print-ready files, one card per page or image.

    docs/printers.md compares the printers: what they make besides cards and
    how files reach them.
    """

    label: str
    url: str
    files: str  # "pdf": PDF/X-1a in Fogra39L CMYK; "png": one RGB image per card
    backs: str = "separate"  # pdf: "separate" file with one back page, or "interleaved" front, back, ...
    black: tuple[float, float, float, float] = (70, 50, 30, 100)  # rich black for pure black, CMYK %


PRINTERS = {
    "printenbind": Printer("Print&Bind", "https://www.printenbind.nl/en/card/card-deck", "pdf"),
    "mbprint": Printer(
        "MB Print", "https://mbprint.pl/en/produkt/custom-game-cards-printing/", "pdf",
        backs="interleaved", black=(30, 30, 0, 100),
    ),
    "mpc": Printer("MakePlayingCards", "https://www.makeplayingcards.com/", "png"),
}


def export_printer(game: Game, name: str) -> tuple[list[Path], list[Issue]]:
    """Print-ready files for components with an exports.<name> target, <name> in PRINTERS.

    Files go to build/export/<name>/, per component and size (<comp>_<W>x<H>mm):
      pdf, backs separate:     <stem>_fronts.pdf (one page per copy, CSV order) and <stem>_back.pdf
      pdf, backs interleaved:  <stem>.pdf with front, back, front, back, ...
      png:                     <stem>/front_001.png ... (one per copy) and <stem>/back.png
    PDFs are trim plus bleed as PDF/X-1a:2001 in Fogra39L CMYK (cardkit/pdfx.py).
    """
    from cardkit.pdfx import ink, write_pdfx

    printer = PRINTERS[name]
    out_dir = export_dir(game) / name
    if out_dir.exists():  # the folder holds exactly this export's files
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    written, issues = [], []
    for comp in game.rendered_components():
        t = target(game, comp, name)
        if t is None:
            continue
        if t.fit == "raw" or "width_mm" not in t.conf:
            raise GameError(f"{comp.name}.exports.{name}: needs width_mm, and fit: frame or bleed")
        paths, found = fitted_images(game, t)
        issues += found
        fronts, back = _copies(comp, paths), paths.get(BACK_ID)
        if back is None and printer.files == "pdf":
            if printer.backs == "interleaved":  # the printer would read card 2 as the back of card 1
                raise GameError(f"{comp.name}.exports.{name}: {printer.label} needs a back for every card; none was rendered")
            issues.append(Issue("warning", f"{name}: no back was rendered; only fronts exported", comp.name))
        stem = f"{comp.name}_{t.trim[0]:g}x{t.trim[1]:g}mm"
        title = f"{game.root.name} {stem}"
        black = ink(printer.black)
        if printer.files == "png":
            folder = out_dir / stem
            folder.mkdir()
            images = {f"front_{n:03d}.png": src for n, src in enumerate(fronts, 1)}
            if back:
                images["back.png"] = back
            for file, src in images.items():
                with Image.open(src) as img:
                    img.convert("RGB").save(folder / file, dpi=(t.dpi, t.dpi))
                written.append(folder / file)
        elif printer.backs == "interleaved":
            path = out_dir / f"{stem}.pdf"
            pages = [p for front in fronts for p in ([front, back] if back else [front])]
            write_pdfx(path, pages, t.image_mm, t.bleed, title, black)
            written.append(path)
        else:
            for part, images in {"fronts": fronts, "back": [back] if back else []}.items():
                if images:
                    path = out_dir / f"{stem}_{part}.pdf"
                    write_pdfx(path, images, t.image_mm, t.bleed, title, black)
                    written.append(path)
    return written, issues


# ------------------------------------------------------------------ TTS

TTS_MAX_COLS, TTS_MAX_ROWS = 10, 7
TTS_MAX_PX = 8192  # downscale only sheets larger than this


def tts_grid(slots: int, w: int, h: int) -> tuple[int, int]:
    """Smallest sheet (by its longer side) with room for `slots` cards, at most 10x7, at least 2x2."""
    best = None
    for cols in range(2, TTS_MAX_COLS + 1):
        rows = max(2, math.ceil(slots / cols))
        if rows > TTS_MAX_ROWS:
            continue
        side = max(cols * w, rows * h)
        if best is None or (side, cols * rows) < best[0]:
            best = ((side, cols * rows), (cols, rows))
    return best[1] if best else (TTS_MAX_COLS, TTS_MAX_ROWS)


def export_tts(game: Game) -> tuple[list[Path], list[Issue]]:
    """Deck sheets for Tabletop Simulator's Custom Deck, from the raw faces.

    Each sheet holds up to 69 cards and is sized to the card count, so cards
    keep their full resolution. The last slot is the hidden-card image (the
    back). In TTS: Objects > Components > Custom > Deck; face = a sheet, back =
    the back image, width and height and number from decks.json.
    """
    out_dir = export_dir(game) / "tts"
    out_dir.mkdir(parents=True, exist_ok=True)
    written, summary, issues = [], {}, []
    for comp in game.rendered_components():
        t = target(game, comp, "tts", defaults={"fit": "raw"})
        paths, found = fitted_images(game, t)
        issues += found
        cards = _copies(comp, paths)
        if not cards:
            continue
        imgs = {p: Image.open(p).convert("RGB") for p in set(cards)}
        w, h = next(iter(imgs.values())).size
        back_img = Image.open(paths[BACK_ID]).convert("RGB") if BACK_ID in paths else Image.new("RGB", (w, h), "grey")
        per_sheet = TTS_MAX_COLS * TTS_MAX_ROWS - 1
        sheets = []
        for n, start in enumerate(range(0, len(cards), per_sheet)):
            chunk = cards[start : start + per_sheet]
            cols, rows = tts_grid(len(chunk) + 1, w, h)
            sheet = Image.new("RGB", (cols * w, rows * h), "black")
            for i in range(cols * rows):
                img = imgs[chunk[i]] if i < len(chunk) else back_img
                sheet.paste(img.resize((w, h)) if img.size != (w, h) else img, ((i % cols) * w, (i // cols) * h))
            scale = min(1.0, TTS_MAX_PX / max(sheet.size))
            if scale < 1:
                sheet = sheet.resize((int(sheet.width * scale), int(sheet.height * scale)), Image.LANCZOS)
            path = out_dir / f"{comp.name}_sheet{n + 1}.png"
            sheet.save(path)
            written.append(path)
            sheets.append({"file": path.name, "cards": len(chunk), "width": cols, "height": rows})
        back_path = out_dir / f"{comp.name}_back.png"
        back_img.save(back_path)
        written.append(back_path)
        summary[comp.name] = {"sheets": sheets, "back": back_path.name}
    (out_dir / "decks.json").write_text(json.dumps(summary, indent=2))
    return written, issues


# ------------------------------------------------------------------ TGC


def export_tgc(
    game: Game,
    upload: bool = False,
    secrets: str | None = None,
    replace: bool = False,
    dry_run: bool = False,
    only: list[str] | None = None,
) -> tuple[list[Path], list[Issue]]:
    """Images at The Game Crafter's product size, for components with an exports.tgc target.

    With upload=True (or dry_run=True), cardkit.tgc.upload sends them to each
    component's deck_id: see that module and docs/tgc.md. An export with
    errors is never uploaded. only: these components (default all), e.g. to
    upload one deck.
    """
    from cardkit import tgc

    out_root = export_dir(game) / "tgc"
    written, issues, plan = [], [], []
    # One deck per component, across all components: -c must not hide a shared deck.
    owners: dict[str, list[str]] = {}
    for comp in game.rendered_components():
        t = target(game, comp, "tgc")
        if t is not None and t.conf.get("deck_id"):
            owners.setdefault(t.conf["deck_id"], []).append(comp.name)
    for deck_id, comps in owners.items():
        if len(comps) > 1:
            issues.append(Issue("error", f"tgc: {', '.join(comps)} all have deck_id {deck_id}; each component needs its own deck"))
    for comp in game.rendered_components(only):
        t = target(game, comp, "tgc")
        if t is None:
            continue
        if "product" not in t.conf:
            raise GameError(f"{comp.name}.exports.tgc: needs a product, one of {sorted(TGC_PRODUCTS)}")
        paths, found = fitted_images(game, t)
        issues += found
        out_dir = out_root / comp.name
        out_dir.mkdir(parents=True, exist_ok=True)
        for old in out_dir.glob("*.png"):  # the folder holds exactly this export's cards
            old.unlink()
        copies = {r["id"]: comp.copies(r) for r in comp.rows}
        u = tgc.DeckUpload(
            game=game.root.name,
            component=comp.name,
            deck_id=t.conf.get("deck_id"),
            identity=TGC_PRODUCTS[t.conf["product"]]["identity"],
            image_px=t.image_px,
        )
        for card_id, src in paths.items():
            img = Image.open(src).convert("RGB")
            if img.size != t.image_px:
                img = img.resize(t.image_px, Image.LANCZOS)
            path = out_dir / f"{card_id}.png"
            img.save(path)
            written.append(path)
            if card_id == BACK_ID:
                u.back = path
            else:
                u.faces.append((path, copies[card_id]))
        plan.append(u)
    if upload or dry_run:
        if any(i.level == "error" for i in issues):
            # Never change the remote decks from an export with errors; warnings are fine.
            issues.append(Issue("error", "tgc: upload skipped, fix the errors above first"))
        else:
            try:
                tgc.upload(plan, secrets or tgc.DEFAULT_SECRETS, replace=replace, dry_run=dry_run)
            except tgc.TgcError as e:
                issues.append(Issue("error", f"tgc: {e}"))
    return written, issues


# ------------------------------------------------------------------ rulebook


def export_rulebook(game: Game) -> tuple[list[Path], list[Issue]]:
    from cardkit.rules import build_rulebook

    out = export_dir(game) / "rulebook.pdf"
    warnings = build_rulebook(game, out)
    return [out], [Issue("warning", w) for w in warnings]
