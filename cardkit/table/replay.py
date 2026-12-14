"""A read-only HTML page that steps through a table's log.

One self-contained file: the state after every move, for the referee and for
each seat, as JSON in the page. Cards show the PNGs from `cardkit build`
(paths relative to the page) and fall back to their name when the image is
missing, so a copied replay still reads.
"""

from __future__ import annotations

import html
import json
import os
from pathlib import Path

from cardkit.project import load_game
from cardkit.table import store
from cardkit.table.core import Table
from cardkit.table.render import entry_text


def replay_data(path: Path, out_dir: Path) -> dict:
    header = json.loads((path / "table.json").read_text())
    log = store.read_log(path)
    game = load_game(header["game"])
    full = Table.replay(header, log)
    info = store.card_info(game)
    png = game.build_dir / "png"

    def rel(p: Path) -> str:
        return os.path.relpath(p, out_dir)

    cards = {}
    for iid, c in full.cards.items():
        row = info.rows.get(c["component"], {}).get(c["id"], {})
        title = row.get("name") or row.get("city") or full.short(iid)
        cards[iid] = {"label": str(title), "text": info.describe(full, iid),
                      "img": rel(png / c["component"] / f"{c['id']}.png")}
    backs = {comp: rel(png / comp / "_back.png") for comp in {c["component"] for c in full.cards.values()}}

    seats = [None, *header["seats"]]
    steps = []
    table = Table(header)
    for entry in log:
        table.apply({k: v for k, v in entry.items() if k not in ("seq", "seen_by")})
        e = table.log[-1]
        step = {"by": e.get("by"), "op": e["op"], "zones": [z for z in (e.get("from"), e.get("to"), e.get("zone"))
                                                             if z] + e.get("zones", []), "views": {}, "text": {}}
        for seat in seats:
            key = seat or "all"
            v = table.view(seat)
            step["views"][key] = {
                n: {"cards": [c or f"back:{table.cards[table.zones[n]['cards'][i]]['component']}"
                              for i, c in enumerate(z["cards"] or [])],
                    "count": z["count"], "tokens": z["tokens"],
                    "visibility": z["visibility"], "owner": z["owner"],
                    "commit": bool(table.zones[n].get("commit"))}
                for n, z in v["zones"].items()}
            step["text"][key] = entry_text(table, e, seat, info)
        steps.append(step)
    return {"header": header, "cards": cards, "backs": backs,
            "steps": steps}


def write_replay(path: Path, out: str | None = None) -> Path:
    out_path = Path(out) if out else path / "replay.html"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    data = replay_data(path, out_path.parent.resolve())
    title = html.escape(f"{data['header']['game']} {data['header']['name']}")
    page = PAGE.replace("__TITLE__", title).replace(
        "__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    out_path.write_text(page)
    return out_path


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Replay: __TITLE__</title>
<style>
  body { font: 14px/1.4 system-ui, sans-serif; margin: 0; background: #f4f1ea; color: #222; }
  header { position: sticky; top: 0; background: #fff; padding: 10px 16px; border-bottom: 1px solid #ccc;
           display: flex; gap: 12px; align-items: center; flex-wrap: wrap; z-index: 1; }
  header input[type=range] { flex: 1; min-width: 200px; }
  #move { font-family: ui-monospace, monospace; width: 100%; color: #333; }
  main { padding: 8px 16px 40px; }
  h2 { font-size: 15px; margin: 18px 0 6px; }
  .zone { background: #fff; border: 1px solid #ddd; border-radius: 6px; padding: 6px 8px; margin: 6px 0; }
  .zone.hot { border-color: #c60; box-shadow: 0 0 0 2px #fc9; }
  .zname { font-weight: 600; } .zmeta { color: #777; margin-left: 6px; }
  .cards { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 4px; }
  .card { width: 72px; text-align: center; font-size: 11px; }
  .card img { width: 72px; border-radius: 4px; display: block; }
  .card .alt { width: 72px; height: 96px; border: 1px solid #aaa; border-radius: 4px; display: flex;
               align-items: center; justify-content: center; padding: 2px; box-sizing: border-box; background: #eee; }
  .tok { display: inline-block; background: #333; color: #fff; border-radius: 10px; padding: 0 8px; margin-left: 6px; }
</style></head>
<body>
<header>
  <button id="prev">&larr;</button><button id="next">&rarr;</button>
  <input id="slider" type="range" min="0" value="0">
  <span id="pos"></span>
  <label>View as <select id="seat"></select></label>
  <div id="move"></div>
</header>
<main id="table"></main>
<script>
const D = __DATA__;
const $ = (id) => document.getElementById(id);
const slider = $("slider"), seatSel = $("seat");
slider.max = D.steps.length - 1;
for (const s of ["all", ...D.header.seats]) {
  const o = document.createElement("option"); o.value = s; o.textContent = s === "all" ? "everything" : s;
  seatSel.appendChild(o);
}
function cardEl(iid, zoneName, view) {
  const d = document.createElement("div"); d.className = "card";
  let src, label, title;
  const back = iid.startsWith("back:") ? iid.slice(5) : null;
  if (!back) { const c = D.cards[iid]; src = c.img; label = c.label; title = c.text; }
  else { src = D.backs[back]; label = "face down"; title = "hidden"; }
  const img = document.createElement("img");
  img.alt = label; img.title = title;
  img.onerror = () => { const a = document.createElement("div"); a.className = "alt"; a.textContent = label; img.replaceWith(a); };
  img.src = src;
  d.appendChild(img);
  if (!back) { const t = document.createElement("div"); t.textContent = label; d.appendChild(t); }
  return d;
}
function render() {
  const i = +slider.value, seat = seatSel.value, step = D.steps[i], view = step.views[seat];
  $("pos").textContent = `move ${i + 1} / ${D.steps.length}`;
  $("move").textContent = step.text[seat];
  const main = $("table"); main.innerHTML = "";
  const groups = [["Table", (z) => !z.owner], ...D.header.seats.map((s) => [s, (z) => z.owner === s])];
  for (const [title, pred] of groups) {
    const h = document.createElement("h2"); h.textContent = title; main.appendChild(h);
    for (const [name, z] of Object.entries(view)) {
      if (!pred(z)) continue;
      const box = document.createElement("div"); box.className = "zone" + (step.zones.includes(name) ? " hot" : "");
      box.innerHTML = `<span class="zname">${name}</span><span class="zmeta">${z.visibility}, ${z.count === null ? "cards hidden" : z.count + " card(s)"}</span>`;
      if (z.tokens === null && (z.commit || z.visibility === "public" || z.visibility === "top_public"))
        box.innerHTML += `<span class="tok">tokens hidden</span>`;
      else for (const [k, n] of Object.entries(z.tokens || {})) box.innerHTML += `<span class="tok">${k} ${n}</span>`;
      const row = document.createElement("div"); row.className = "cards";
      for (let k = 0; k < z.cards.length; ) {
        const iid = z.cards[k];
        let n = 1;
        if (iid.startsWith("back:")) while (z.cards[k + n] === iid) n++;
        const el = cardEl(iid, name, view);
        if (n > 1) { const t = document.createElement("div"); t.textContent = `× ${n}`; el.appendChild(t); }
        row.appendChild(el); k += n;
      }
      if (row.children.length) box.appendChild(row);
      main.appendChild(box);
    }
  }
}
slider.oninput = render; seatSel.onchange = render;
$("prev").onclick = () => { slider.value = Math.max(0, +slider.value - 1); render(); };
$("next").onclick = () => { slider.value = Math.min(+slider.max, +slider.value + 1); render(); };
document.addEventListener("keydown", (e) => {
  if (e.key === "ArrowLeft") $("prev").click();
  if (e.key === "ArrowRight") $("next").click();
});
slider.value = slider.max; render();
</script>
</body></html>
"""
