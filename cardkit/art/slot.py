"""Slot resolution: the aspect and pixel size an asset must fill.

Aspect and size belong to the asset, not its kind. The slot is the first of:

1. override:     `aspect` (width/height) and/or `size: {width, height}` (px)
                 on the asset in assets.yaml
2. use:          the box of every element that shows the asset in the rendered
                 card pages, with the component's print bleed. A component's
                 back is such an element (it covers face plus bleed).
                 Uses with different aspects are an error asking for an override.
3. kind default: `slot: {aspect, width | height}` in the kind's style block,
                 for assets no card uses yet, and the aspect of inline icons
                 (whose box width only follows the current file).

Pixels are at the game's render DPI.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from cardkit.art.style import StyleGuide, load_style
from cardkit.issues import Issue
from cardkit.project import Game, GameError
from cardkit.sizes import mm_to_css_px

ASPECT_TOLERANCE = 0.03  # uses whose aspects differ by more than this disagree


@dataclass
class Box:
    component: str
    card_id: str
    element: str
    width: float  # px at render DPI, bleed included where the element bleeds
    height: float
    inline: bool = False  # an inline text icon: its width follows the file, only its height is the layout's

    @property
    def aspect(self) -> float:
        return self.width / self.height


@dataclass
class Slot:
    aspect: float  # width / height
    width: int  # px at render DPI
    height: int
    rule: str  # override | use | kind default
    detail: str = ""
    boxes: list[Box] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)

    def describe(self) -> str:
        return f"{self.width}x{self.height} px, aspect {self.aspect:.3f}, from {self.rule}" + (
            f": {self.detail}" if self.detail else "")

    def to_dict(self) -> dict:
        return {"aspect": round(self.aspect, 4), "width": self.width, "height": self.height,
                "rule": self.rule, "detail": self.detail}


def component_bleed_mm(game: Game, comp) -> float:
    """The largest bleed (in mm of the face) among the component's `fit: bleed` exports."""
    from cardkit.export import target

    best = 0.0
    for name in comp.config.get("exports") or {}:
        t = target(game, comp, name)
        if t is not None and t.fit == "bleed":
            best = max(best, t.bleed / t.k)
    return best


_MEASURE_JS = """
(urls) => {
  const out = [];
  const norm = (u) => decodeURI(new URL(u, document.baseURI).href);
  const wanted = new Map(urls.map(([id, u]) => [norm(u), id]));
  for (const el of document.querySelectorAll('.card *')) {
    let src = el.tagName === 'IMG' ? el.getAttribute('src') : null;
    if (!src) {
      const m = /url\\(["']?([^"')]+)["']?\\)/.exec(getComputedStyle(el).backgroundImage || '');
      src = m ? m[1] : null;
    }
    if (!src) continue;
    const id = wanted.get(norm(src));
    if (id === undefined) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) continue;
    const cls = [...el.classList].filter((c) => !c.startsWith('icon-')).join('.');
    out.push({id, w: r.width, h: r.height, inline: el.classList.contains('icon'), el: el.tagName.toLowerCase() + (cls ? '.' + cls : '')});
  }
  return out;
}
"""


def measure(game: Game, asset_ids: list[str]) -> tuple[dict[str, list[Box]], list[Issue]]:
    """Boxes of every element showing each asset, measured in Chromium."""
    from playwright.sync_api import sync_playwright

    from cardkit.html import build_html

    html = build_html(game)
    issues = [i for i in html.issues if i.level == "error"]
    paths = {a: game.assets.path(a, game.build_dir).resolve() for a in asset_ids}
    by_path = {p: a for a, p in paths.items()}
    todo = []
    for page in html.pages:
        hits = [by_path[p] for p in {d.resolve() for d in page.deps} if p in by_path]
        if hits:
            todo.append((page, hits))
    boxes: dict[str, list[Box]] = {a: [] for a in asset_ids}
    if not todo:
        return boxes, issues
    px_per_css = game.dpi / 96
    with sync_playwright() as p:
        browser = p.chromium.launch()
        tab = browser.new_page()
        for page, hits in todo:
            comp = game.components[page.component]
            bleed = component_bleed_mm(game, comp)
            face = comp.face
            tab.set_viewport_size({"width": int(mm_to_css_px(face["width"] + 2 * bleed)) + 2,
                                   "height": int(mm_to_css_px(face["height"] + 2 * bleed)) + 2})
            tab.goto(page.path.resolve().as_uri() + (f"?bleed={bleed}mm" if bleed else ""))
            tab.wait_for_function("window.__cardkit && window.__cardkit.ready", timeout=15000)
            urls = [[a, paths[a].as_uri()] for a in hits]
            for m in tab.evaluate(_MEASURE_JS, urls):
                boxes[m["id"]].append(Box(page.component, page.card_id, m["el"],
                                          m["w"] * px_per_css, m["h"] * px_per_css, m["inline"]))
        browser.close()
    return boxes, issues


def resolve_slots(game: Game, asset_ids: list[str], guide: StyleGuide | None = None,
                  measure_uses: bool = True) -> dict[str, Slot]:
    """Slot of each asset. Raises GameError for an asset no rule applies to."""
    guide = guide or load_style(game)
    for a in asset_ids:
        if a not in game.assets:
            raise GameError(f"unknown asset {a!r}; known: {', '.join(game.assets.ids())}")
    measured, measure_issues = measure(game, asset_ids) if measure_uses else ({}, [])
    return {a: _resolve(game, a, guide, measured.get(a, []), measure_issues) for a in asset_ids}


def resolve_slot(game: Game, asset_id: str, guide: StyleGuide | None = None) -> Slot:
    return resolve_slots(game, [asset_id], guide)[asset_id]


def _ceil(x: float) -> int:
    return math.ceil(x - 1e-6)


def _from_use(boxes: list[Box]) -> tuple[float, float, float, list[Issue]]:
    """Aspect and the largest size over all uses, and an error if they disagree."""
    aspects = [b.aspect for b in boxes]
    lo, hi = min(aspects), max(aspects)
    issues = []
    if hi / lo - 1 > ASPECT_TOLERANCE:
        by = {}
        for b in boxes:
            by.setdefault(f"{b.component} {b.element}", b.aspect)
        listed = ", ".join(f"{k} {v:.2f}" for k, v in by.items())
        issues.append(Issue("error", f"uses disagree on the aspect ({listed}); set aspect in assets.yaml"))
    aspect = max(boxes, key=lambda b: b.width * b.height).aspect
    w = max(max(b.width, b.height * aspect) for b in boxes)  # cover every use at that aspect
    return aspect, w, w / aspect, issues


def _resolve(game: Game, asset_id: str, guide: StyleGuide, boxes: list[Box], measure_issues) -> Slot:
    meta = game.assets.assets[asset_id]
    kind_slot = (guide.kinds[meta.get("kind", "icon")].slot
                 if meta.get("kind", "icon") in guide.kinds else {})
    size = meta.get("size") or {}
    fixed = [b for b in boxes if not b.inline]
    inline_h = max((b.height for b in boxes if b.inline), default=0.0)
    used = _from_use(fixed) if fixed else None
    uses = sorted({f"{b.component}/{b.card_id} {b.element}" for b in boxes})
    use_text = ", ".join(uses[:3]) + (f" and {len(uses) - 3} more" if len(uses) > 3 else "")

    if "aspect" in meta or size:
        if "aspect" in meta:
            aspect = float(meta["aspect"])
        else:
            aspect = float(size["width"]) / float(size["height"])
        if size.get("width"):
            w = float(size["width"])
        elif size.get("height"):
            w = float(size["height"]) * aspect
        elif used or inline_h:
            w = max(used[1] if used else 0, (used[2] if used else 0) * aspect, inline_h * aspect)
        else:
            w = _default_width(kind_slot, aspect)
        detail = "assets.yaml" + (f"; size from use: {use_text}" if boxes and not size else "")
        return Slot(aspect, _ceil(w), _ceil(w / aspect), "override", detail, boxes)

    if used:
        aspect, w, _, issues = used
        w = max(w, inline_h * aspect)
        return Slot(aspect, _ceil(w), _ceil(w / aspect), "use", use_text, boxes, issues=issues)

    if inline_h:  # only inline icons, whose width just follows the current file
        if not kind_slot.get("aspect"):
            raise GameError(
                f"asset {asset_id!r} is shown only as an inline icon, whose width follows the file; "
                f"set aspect in assets.yaml or slot: {{aspect}} in the art-style block of kind {meta.get('kind', 'icon')!r}")
        aspect = float(kind_slot["aspect"])
        return Slot(aspect, _ceil(inline_h * aspect), _ceil(inline_h), "kind default",
                    f"aspect from style.md; height from use: {use_text}", boxes)

    if kind_slot.get("aspect"):
        aspect = float(kind_slot["aspect"])
        w = _default_width(kind_slot, aspect)
        return Slot(aspect, _ceil(w), _ceil(w / aspect), "kind default",
                    f"style.md slot of kind {meta.get('kind', 'icon')!r}; no card uses the asset", boxes)
    errors = [i for i in measure_issues if i.level == "error"]
    why = " (some cards failed to build)" if errors else ""
    raise GameError(
        f"asset {asset_id!r}: no slot. No card shows it{why}; set aspect in assets.yaml "
        f"or slot: {{aspect, width}} in the art-style block of kind {meta.get('kind', 'icon')!r}"
    )


def _default_width(kind_slot: dict, aspect: float) -> float:
    if kind_slot.get("width"):
        return float(kind_slot["width"])
    if kind_slot.get("height"):
        return float(kind_slot["height"]) * aspect
    return 1024 * math.sqrt(aspect)  # about a megapixel
