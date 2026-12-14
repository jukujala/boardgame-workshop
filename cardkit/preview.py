"""cardkit preview: every card in a browser page, reloaded on save.

Card pages are the same HTML files the PNG renderer screenshots, so what you
see is what gets printed. Regenerating HTML takes milliseconds; no PNGs are
rendered while previewing.
"""

from __future__ import annotations

import html as htmllib
import json
import threading
import time
import webbrowser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cardkit.html import PACKAGE_DIR, build_html, html_dir
from cardkit.project import load_game
from cardkit.sizes import mm_to_css_px


class State:
    def __init__(self, game_arg):
        self.game_arg = game_arg
        self.version = 0
        self.payload: dict = {}
        self.cond = threading.Condition()

    def rebuild(self) -> None:
        try:
            game = load_game(self.game_arg)
            result = build_html(game)
            pages = []
            for page in result.pages:
                face = game.components[page.component].face
                pages.append(
                    {
                        "component": page.component,
                        "id": page.card_id,
                        "url": "/" + page.path.relative_to(game.root).as_posix(),
                        "copies": page.copies,
                        "w": mm_to_css_px(face["width"]),
                        "h": mm_to_css_px(face["height"]),
                    }
                )
            payload = {
                "title": game.title,
                "pages": pages,
                "issues": [str(i) for i in result.issues],
            }
        except Exception as e:  # noqa: BLE001 - show any error in the page, keep serving
            payload = {"title": "error", "pages": self.payload.get("pages", []), "issues": [f"ERROR   {e}"]}
        with self.cond:
            self.version += 1
            self.payload = payload
            self.cond.notify_all()


def _snapshot(root: Path) -> dict:
    out = {}
    for base in (root, PACKAGE_DIR / "static", PACKAGE_DIR / "templates"):
        for p in base.rglob("*"):
            if "build" in p.relative_to(base).parts or p.name.startswith(".") or "__pycache__" in p.parts:
                continue
            try:
                if p.is_file():
                    out[str(p)] = p.stat().st_mtime_ns
            except FileNotFoundError:
                pass
    return out


def _watch(state: State, root: Path) -> None:
    before = _snapshot(root)
    while True:
        time.sleep(0.3)
        now = _snapshot(root)
        if now != before:
            before = now
            t0 = time.time()
            state.rebuild()
            issues = state.payload["issues"]
            print(f"rebuilt in {time.time() - t0:.2f}s" + (f", {len(issues)} issues" if issues else ""), flush=True)
            for i in issues:
                print("  " + i, flush=True)


class Handler(SimpleHTTPRequestHandler):
    state: State

    def log_message(self, fmt, *args):  # quiet
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/":
            return self._send(INDEX_HTML.replace("{{TITLE}}", htmllib.escape(self.state.payload.get("title", ""))), "text/html")
        if path == "/__state":
            with self.state.cond:
                body = json.dumps({"version": self.state.version, **self.state.payload})
            return self._send(body, "application/json")
        if path == "/__events":
            return self._events()
        return super().do_GET()

    def _send(self, body: str, ctype: str):
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _events(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        seen = self.state.version
        try:
            while True:
                with self.state.cond:
                    self.state.cond.wait_for(lambda: self.state.version != seen, timeout=15)
                    changed = self.state.version != seen
                    seen = self.state.version
                self.wfile.write(f"data: {seen}\n\n".encode() if changed else b": ping\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass


def serve(game_arg, port: int = 8000, open_browser: bool = True) -> None:
    game = load_game(game_arg)
    state = State(str(game.root))
    state.rebuild()
    html_dir(game).mkdir(parents=True, exist_ok=True)
    handler = type("BoundHandler", (Handler,), {"state": state})
    server = ThreadingHTTPServer(("127.0.0.1", port), partial(handler, directory=str(game.root)))
    server.daemon_threads = True
    threading.Thread(target=_watch, args=(state, game.root), daemon=True).start()
    url = f"http://127.0.0.1:{port}/"
    print(f"Previewing {game.title} at {url}  (Ctrl-C to stop)", flush=True)
    for i in state.payload["issues"]:
        print("  " + i)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


INDEX_HTML = r"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{{TITLE}} - cardkit preview</title>
<style>
  body { font: 14px system-ui, sans-serif; margin: 0; background: #e8e6e1; color: #222; }
  header { position: sticky; top: 0; z-index: 2; background: #fff; padding: 8px 16px;
           display: flex; gap: 20px; align-items: center; border-bottom: 1px solid #ccc; flex-wrap: wrap; }
  header h1 { font-size: 16px; margin: 0; }
  #issues { background: #fff3f0; color: #900; padding: 0 16px; margin: 0; font: 12px ui-monospace, monospace;
            white-space: pre-wrap; }
  #issues:empty { display: none; }
  #issues:not(:empty) { padding: 8px 16px; border-bottom: 1px solid #e99; }
  section { padding: 8px 16px; }
  h2 { font-size: 14px; margin: 12px 0 8px; }
  .grid { display: flex; flex-wrap: wrap; gap: 14px; }
  figure { margin: 0; }
  iframe { border: 0; display: block; background: transparent; box-shadow: 0 1px 4px rgba(0,0,0,.25); }
  figcaption { font-size: 11px; color: #555; margin-top: 3px; display: flex; justify-content: space-between; gap: 6px; }
  figcaption a { color: inherit; }
  .bad { color: #c00; font-weight: 600; }
  .flash { animation: flash .6s; }
  @keyframes flash { from { outline: 3px solid #4a90e2; } to { outline: 3px solid transparent; } }
</style></head>
<body>
<header>
  <h1>{{TITLE}}</h1>
  <label>Zoom <input id="zoom" type="range" min="0.5" max="3" step="0.1" value="1.3"></label>
  <label><input id="guides" type="checkbox"> Show problems</label>
  <label>Show <select id="filter"><option value="">all components</option></select></label>
  <span id="status"></span>
</header>
<pre id="issues"></pre>
<main id="main"></main>
<script>
const $ = (s) => document.querySelector(s);
const zoom = $("#zoom"), guides = $("#guides"), filter = $("#filter");
zoom.value = localStorage.ckZoom || zoom.value;
guides.checked = localStorage.ckGuides === "1";
filter.dataset.want = localStorage.ckFilter || "";
let layoutKey = "";

function applyView() {
  localStorage.ckZoom = zoom.value; localStorage.ckGuides = guides.checked ? "1" : "0";
  localStorage.ckFilter = filter.value;
  document.querySelectorAll("iframe").forEach((f) => { f.style.zoom = zoom.value; decorate(f); });
  document.querySelectorAll("section").forEach((s) => { s.hidden = filter.value && s.dataset.c !== filter.value; });
}
function decorate(frame) {
  try {
    const doc = frame.contentDocument;
    doc.body.classList.toggle("show-guides", guides.checked);
    const ck = frame.contentWindow.__cardkit;
    const cap = frame.parentElement.querySelector(".problems");
    if (ck && ck.ready) {
      const n = ck.issues.filter((i) => i.level === "error").length, w = ck.issues.length - n;
      cap.textContent = n ? n + " error" + (n > 1 ? "s" : "") : (w ? w + " warning" + (w > 1 ? "s" : "") : "");
      cap.title = ck.issues.map((i) => i.message).join("\n");
    } else setTimeout(() => decorate(frame), 150);
  } catch (e) {}
}
async function refresh(reloadFrames) {
  const st = await (await fetch("/__state")).json();
  $("#issues").textContent = st.issues.join("\n");
  const key = JSON.stringify(st.pages.map((p) => p.url));
  if (key !== layoutKey) {
    layoutKey = key;
    const main = $("#main"); main.innerHTML = "";
    const comps = [...new Set(st.pages.map((p) => p.component))];
    filter.length = 1;
    for (const c of comps) filter.add(new Option(c, c));
    filter.value = comps.includes(filter.dataset.want) ? filter.dataset.want : "";
    for (const c of comps) {
      const sec = document.createElement("section"); sec.dataset.c = c;
      const pages = st.pages.filter((p) => p.component === c);
      const total = pages.filter((p) => p.id !== "_back").reduce((a, p) => a + p.copies, 0);
      sec.innerHTML = `<h2>${c} <small>(${total} cards)</small></h2><div class="grid"></div>`;
      for (const p of pages) {
        const fig = document.createElement("figure");
        fig.innerHTML = `<iframe src="${p.url}" width="${Math.ceil(p.w)}" height="${Math.ceil(p.h)}" scrolling="no"></iframe>
          <figcaption><a href="${p.url}?guides" target="_blank">${p.id}${p.copies > 1 ? " ×" + p.copies : ""}</a><span class="problems bad"></span></figcaption>`;
        const frame = fig.querySelector("iframe");
        frame.onload = () => decorate(frame);
        sec.querySelector(".grid").appendChild(fig);
      }
      main.appendChild(sec);
    }
    applyView();
  } else if (reloadFrames) {
    document.querySelectorAll("iframe").forEach((f) => {
      f.contentWindow.location.reload(); f.classList.remove("flash"); void f.offsetWidth; f.classList.add("flash");
    });
  }
  $("#status").textContent = "updated " + new Date().toLocaleTimeString();
}
zoom.oninput = guides.onchange = applyView;
filter.onchange = () => { filter.dataset.want = filter.value; applyView(); };
refresh(false);
new EventSource("/__events").onmessage = () => refresh(true);
</script>
</body></html>
"""
