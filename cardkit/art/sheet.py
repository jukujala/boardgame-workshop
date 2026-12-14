"""Contact sheet: every candidate inside the real card, next to the current file.

Art that looks good alone can fail under a title bar or next to the palette,
so each candidate is post-processed as `pick` would, put in place of the asset,
and the cards that use the asset are rendered with it. The sheet is a static
page in work/art/<game>/sheet.html.
"""

from __future__ import annotations

import dataclasses
import html
import os
import shutil
from pathlib import Path

from cardkit.art.slot import Slot, resolve_slots
from cardkit.art.style import StyleGuide, load_style
from cardkit.art.work import (
    Candidate,
    list_candidates,
    postprocess,
    preview_path,
    work_root,
)
from cardkit.assets import AssetRegistry
from cardkit.html import build_html
from cardkit.project import Game, GameError
from cardkit.sizes import mm_to_css_px

CARDS_PER_ASSET = 2


@dataclasses.dataclass
class Entry:
    label: str  # candidate name, or "current"
    image: Path  # post-processed file
    cards: list[Path]
    sidecar: dict


def _with_file(game: Game, asset_id: str, file: Path, build_root: Path) -> Game:
    reg = game.assets
    assets = {k: dict(v) for k, v in reg.assets.items()}
    assets[asset_id]["file"] = str(file.resolve())
    new_reg = AssetRegistry(reg.game_root, reg.assets_dir, assets, list(reg.fonts))
    return dataclasses.replace(game, assets=new_reg, build_root=build_root)


def _cards_for(slot: Slot) -> list[tuple[str, str]]:
    seen = []
    for b in slot.boxes:
        if (b.component, b.card_id) not in seen:
            seen.append((b.component, b.card_id))
    return seen[:CARDS_PER_ASSET]


def build_sheet(game: Game, asset_ids: list[str] | None = None, guide: StyleGuide | None = None) -> Path:
    from playwright.sync_api import sync_playwright

    guide = guide or load_style(game)
    root = work_root() / "art" / game.id
    if not asset_ids:
        asset_ids = sorted(p.name for p in root.iterdir() if p.is_dir() and not p.name.startswith("_")) if root.is_dir() else []
        asset_ids = [a for a in asset_ids if a in game.assets and list_candidates(game, a)]
    if not asset_ids:
        raise GameError(f"no candidates in {root}; run `cardkit art generate` or drop images there")
    slots = resolve_slots(game, asset_ids, guide)
    out_dir = root / "_sheet"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    jobs: list[tuple[str, Entry, Game, list[tuple[str, str]]]] = []
    sections = []
    for asset_id in asset_ids:
        slot = slots[asset_id]
        cards = _cards_for(slot)
        entries = []
        current = game.assets.file(asset_id)
        sources = ([("current", Candidate("current", current))] if current else []) + [
            (c.name, c) for c in list_candidates(game, asset_id)]
        for label, cand in sources:
            img = cand.path if label == "current" else postprocess(game, asset_id, cand, slot, guide, preview_path(cand))
            entry = Entry(label, img, [], cand.sidecar if label != "current" else {})
            entries.append(entry)
            if cards:
                g = _with_file(game, asset_id, img, out_dir / asset_id / label / "build")
                jobs.append((asset_id, entry, g, cards))
        sections.append((asset_id, slot, entries))

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(device_scale_factor=game.dpi / 96 / 2)  # half size is plenty
        tab = context.new_page()
        for asset_id, entry, g, cards in jobs:
            comps = sorted({c for c, _ in cards})
            ids = [i for _, i in cards]
            built = build_html(g, comps, ids)
            for page in built.pages:
                if (page.component, page.card_id) not in cards:
                    continue
                face = g.components[page.component].face
                tab.set_viewport_size({"width": int(mm_to_css_px(face["width"])) + 2,
                                       "height": int(mm_to_css_px(face["height"])) + 2})
                tab.goto(page.path.resolve().as_uri())
                tab.wait_for_function("window.__cardkit && window.__cardkit.ready", timeout=15000)
                png = out_dir / asset_id / entry.label / f"{page.component}-{page.card_id}.png"
                tab.locator(".card").screenshot(path=str(png), animations="disabled")
                entry.cards.append(png)
        browser.close()

    path = root / "sheet.html"
    path.write_text(_page(game, sections, path.parent))
    return path


def _rel(p: Path, base: Path) -> str:
    return html.escape(Path(os.path.relpath(p, base)).as_posix())


def _page(game: Game, sections, base: Path) -> str:
    esc = html.escape
    parts = [f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>{esc(game.title)}: art candidates</title>
<style>
body {{ font: 14px/1.4 system-ui, sans-serif; margin: 24px; background: #f4f2ee; color: #222; }}
h2 {{ margin: 32px 0 4px; }} .meta {{ color: #666; margin-bottom: 12px; }}
.grid {{ display: flex; flex-wrap: wrap; gap: 16px; }}
.cand {{ background: white; border-radius: 8px; padding: 10px; box-shadow: 0 1px 3px #0002; max-width: 520px; }}
.cand.current {{ outline: 2px dashed #999; }}
.cand h3 {{ margin: 0 0 6px; font-size: 15px; }}
.cards {{ display: flex; gap: 8px; align-items: flex-start; }}
.cards img {{ height: 260px; border-radius: 4px; }}
.raw {{ max-width: 100%; max-height: 160px; margin-top: 6px; background:
  repeating-conic-gradient(#ddd 0 25%, #fff 0 50%) 0 0 / 16px 16px; }}
code {{ background: #eee; padding: 1px 4px; border-radius: 3px; }}
details {{ color: #555; margin-top: 6px; }} pre {{ white-space: pre-wrap; font-size: 12px; }}
</style></head><body><h1>{esc(game.title)}: art candidates</h1>"""]
    for asset_id, slot, entries in sections:
        meta = game.assets.assets[asset_id]
        parts.append(f"<h2>{esc(asset_id)}</h2><div class='meta'>{esc(meta.get('description', ''))}<br>"
                     f"slot {esc(slot.describe())}</div><div class='grid'>")
        for e in entries:
            side = e.sidecar
            model = side.get("model", "manual" if e.label != "current" else "")
            title = "current file" if e.label == "current" else f"candidate {esc(e.label)} · {esc(model)}"
            info = []
            if side:
                cost = side.get("cost_usd")
                info.append(esc(f"{side.get('model', '?')} {side.get('request', {}).get('tier', '')}"
                                + (f" ${cost:.3f}" if cost is not None else "")))
                if side.get("note"):
                    info.append("note: " + esc(side["note"]))
            elif e.label != "current":
                info.append("manual")
            cards = "".join(f"<img src='{_rel(c, base)}'>" for c in e.cards)
            pick = "" if e.label == "current" else (
                f"<div><code>cardkit art pick {esc(game.id)} {esc(asset_id)} {esc(e.label)}</code></div>")
            prompt = (f"<details><summary>prompt</summary><pre>{esc(side['prompt'])}</pre></details>"
                      if side.get("prompt") else "")
            parts.append(f"<div class='cand{' current' if e.label == 'current' else ''}'><h3>{title}</h3>"
                         f"<div class='cards'>{cards}</div><img class='raw' src='{_rel(e.image, base)}'>"
                         f"<div>{' · '.join(info)}</div>{pick}{prompt}</div>")
        parts.append("</div>")
    parts.append("</body></html>")
    return "\n".join(parts)
