"""A local page for one seat of a table: a person plays it in the browser.

`cardkit table serve <table> --seat P1` serves the page at 127.0.0.1. It
shows what P1 sees, with the card PNGs from `cardkit build`, and makes P1's
moves through the same table operations as the CLI: click a card, then the
zone it goes to; click a token chip to move tokens; commit a secret bid; ask
the referee a question. Without --seat it is a read-only spectator view of
everything, which is for the referee, not for players.

The page asks /api/state?since=<seq>, which answers when the log grows (or
after a while, so the page notices a lost server), so moves by the agents and
the referee show up without a reload. Everything the page receives is built
from Table.view(seat) and Table.entry_for, so it holds nothing the seat may
not see. The server binds to 127.0.0.1 and has no login: whoever can open
the page plays that seat, as anyone can pick up cards at a real table.
"""

from __future__ import annotations

import json
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from cardkit.project import load_game
from cardkit.table import store
from cardkit.table.core import Table, TableError
from cardkit.table.render import entry_line, entry_text

LOG_LINES = 200  # the page hides bookkeeping lines, so it keeps more
POLL_SECONDS = 20


def _log_size(path: Path) -> int:
    try:
        return (path / "log.jsonl").stat().st_size
    except FileNotFoundError:
        return 0


class Seat:
    """One served table and seat: builds the page's state and applies its moves."""

    def __init__(self, path: Path, seat: str | None):
        self.path = path
        table = store.load(path)
        if seat is not None and seat not in table.seats:
            raise TableError(f"no seat {seat!r}; seats are {table.seats}")
        self.seat = seat
        self.game = load_game(table.header["game"])
        self.info = store.card_info(self.game)
        self.png = self.game.build_dir / "png"

    def card(self, table: Table, iid: str) -> dict:
        c = table.cards[iid]
        row = self.info.rows.get(c["component"], {}).get(c["id"], {})
        return {"ref": table.short(iid), "component": c["component"],
                "label": str(row.get("name") or row.get("city") or table.short(iid)),
                "text": self.info.describe(table, iid),
                "img": f"/png/{c['component']}/{c['id']}.png"}

    def state(self) -> dict:
        table = store.load(self.path)
        v = table.view(self.seat)
        zones = {}
        for name, z in v["zones"].items():
            seen = [c for c in z["cards"] or [] if c is not None]
            backs = [table.cards[table.zones[name]["cards"][i]]["component"]
                     for i, c in enumerate(z["cards"] or []) if c is None]
            zones[name] = {
                "visibility": z["visibility"], "owner": z["owner"], "count": z["count"],
                "tokens": z["tokens"], "tokens_before": z["tokens_before"],
                "commit": bool(table.zones[name].get("commit")),
                "summary": self.info.summary(table, name, seen),
                "cards": None if z["cards"] is None else [
                    {"back": backs.pop(0)} if c is None else self.card(table, c) for c in z["cards"]],
            }
        lines = [entry_line(table, e, self.seat, self.info) for e in table.log[-LOG_LINES:]]
        tags = sorted({e["tag"] for e in table.log if e.get("tag") and e.get("by") not in ("setup",)})
        return {"prompt": self.prompt(table),"game": self.game.title, "name": table.header["name"], "seq": v["seq"],
                "seat": self.seat, "seats": v["seats"], "zones": zones,
                "pending_commits": v["pending_commits"], "log": [ln for ln in lines if ln["text"]], "tags": tags}

    def prompt(self, table: Table) -> dict | None:
        """The referee's last prompt to this seat (a note of kind 'prompt', 'to' the seat),
        while the seat has not moved since: what the page asks the person to do now."""
        for e in reversed(table.log):
            if self.seat and e.get("by") == self.seat:
                return None
            if e["op"] == "note" and e.get("kind") == "prompt" and e.get("to") == self.seat:
                return {"seq": e["seq"], "text": e["text"], "legal": self.legal(table, e.get("legal"))}
        return None

    def legal(self, table: Table, legal: dict | None) -> dict | None:
        """A prompt's legal moves (an engine's `legal` field, see TableRunner) with the
        card refs the page uses, so it can highlight what answers the prompt: a card's
        short id, and for "top" of a pile whose top card this seat sees (a land pile),
        that card's id too; "top" stays only for a face-down top (the deck)."""
        if not legal:
            return None

        def ref(m):
            c, zone = m["card"], m["from"]
            if c == "top":
                cards = table.zones.get(zone, {}).get("cards") or []
                return table.short(cards[0]) if cards and table.can_see_card(zone, 0, self.seat) else "top"
            return c if c == "bottom" else table.short(c)

        return {**legal, "moves": [{**m, "card": ref(m)} for m in legal.get("moves", [])]}

    def act(self, kind: str, body: dict) -> list[str]:
        """Apply one move as this seat; returns the log lines it made."""
        if self.seat is None:
            raise TableError("the spectator view cannot move; serve the table with --seat")
        tag = (body.get("tag") or "").strip() or None
        with store.locked(self.path) as table:
            if kind == "move":
                entry = {"op": "move", "card": body["card"], "from": body["from"], "to": body["to"]}
                if body.get("bottom"):
                    entry["position"] = "bottom"
                entries = [table.apply({**entry, "by": self.seat, "tag": tag})]
            elif kind == "tokens":
                entries = [table.apply({"op": "tokens", "kind": body["kind"], "n": int(body["n"]),
                                        "from": body["from"], "to": body["to"], "by": self.seat, "tag": tag})]
            elif kind == "commit":
                tokens = {k: int(n) for k, n in (body.get("tokens") or {}).items() if int(n)}
                entries = table.commit(self.seat, body["name"], body["from"], tokens=tokens,
                                       cards=body.get("cards") or [], tag=tag)
            elif kind == "note":
                text = (body.get("text") or "").strip()
                if not text:
                    raise TableError("a note needs text")
                entries = [table.apply({"op": "note", "kind": body.get("kind") or "question", "text": text,
                                        "by": self.seat, "tag": tag})]
            else:
                raise TableError(f"unknown action {kind!r}")
        return [entry_text(table, e, self.seat, self.info) for e in entries]


class Handler(BaseHTTPRequestHandler):
    seat: Seat

    def log_message(self, fmt, *args):  # keep the terminal for the referee
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, data) -> None:
        self._send(code, json.dumps(data, ensure_ascii=False).encode(), "application/json")

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/":
            title = f"{self.seat.game.title}: {self.seat.seat or 'spectator'}"
            self._send(200, PAGE.replace("__TITLE__", title).encode(), "text/html; charset=utf-8")
        elif url.path == "/api/state":
            since = parse_qs(url.query).get("since", [None])[0]
            if since is not None:
                size = _log_size(self.seat.path)
                state = self.seat.state()
                deadline = time.monotonic() + POLL_SECONDS
                while state["seq"] == int(since) and time.monotonic() < deadline:
                    time.sleep(0.3)
                    if _log_size(self.seat.path) != size:
                        size = _log_size(self.seat.path)
                        state = self.seat.state()
                self._json(200, state)
            else:
                self._json(200, self.seat.state())
        elif url.path.startswith("/png/"):
            parts = url.path.split("/")[2:]
            if len(parts) != 2 or ".." in parts or not parts[1].endswith(".png"):
                return self._send(404, b"not found", "text/plain")
            f = self.seat.png / parts[0] / parts[1]
            if not f.is_file():
                return self._send(404, b"not found", "text/plain")
            self._send(200, f.read_bytes(), "image/png")
        else:
            self._send(404, b"not found", "text/plain")

    def do_POST(self):
        url = urlparse(self.path)
        if not url.path.startswith("/api/"):
            return self._send(404, b"not found", "text/plain")
        # a page on another site can POST here too, but not as application/json without a
        # preflight this server never answers
        if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
            return self._json(415, {"error": "send application/json"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            lines = self.seat.act(url.path.removeprefix("/api/"), body)
        except (TableError, KeyError, ValueError) as e:
            msg = str(e) if isinstance(e, TableError) else f"bad request: {e}"
            return self._json(400, {"error": msg})
        self._json(200, {"ok": True, "lines": lines})


def serve(table_ref: str, seat: str | None, port: int = 8100, open_browser: bool = True) -> None:
    path = store.table_dir(table_ref)
    handler = type("SeatHandler", (Handler,), {"seat": Seat(path, seat)})
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    server.daemon_threads = True
    url = f"http://127.0.0.1:{port}/"
    who = f"seat {seat}" if seat else "spectator (everything)"
    print(f"Table {path.name} as {who} at {url}  (Ctrl-C to stop)", flush=True)
    if not (handler.seat.png).exists():
        print(f"  no card images yet: run `uv run cardkit build {handler.seat.game.id}`", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>__TITLE__</title>
<style>
  body { font: 14px/1.4 system-ui, sans-serif; margin: 0; background: #f4f1ea; color: #222; }
  header { position: sticky; top: 0; background: #fff; padding: 8px 16px; border-bottom: 1px solid #ccc;
           display: flex; gap: 12px; align-items: center; flex-wrap: wrap; z-index: 2; }
  header h1 { font-size: 16px; margin: 0; }
  #status { flex: 1; min-width: 240px; color: #555; }
  #status.err { color: #b00; } #status.sel { color: #a50; font-weight: 600; }
  #status.prompt { color: #fff; background: #1a5fb4; padding: 4px 8px; border-radius: 4px; font-weight: 600; }
  .layout { display: flex; gap: 16px; padding: 8px 16px 40px; align-items: flex-start; }
  main { flex: 1; min-width: 0; }
  aside { width: 360px; position: sticky; top: 60px; }
  h2 { font-size: 15px; margin: 14px 0 6px; }
  .group { display: flex; flex-wrap: wrap; gap: 8px; align-items: flex-start; }
  .zone { background: #fff; border: 1px solid #ddd; border-radius: 6px; padding: 6px 8px; cursor: pointer;
          min-width: 120px; max-width: 100%; box-sizing: border-box; }
  .tok.before { background: #777; }
  .zone.target:hover { border-color: #a50; box-shadow: 0 0 0 2px #fc9; }
  .zone.mine { background: #fffdf6; }
  .zname { font-weight: 600; } .zmeta { color: #777; margin-left: 6px; } .summary { color: #555; font-size: 12px; }
  .cards { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 4px; }
  .card { width: 96px; text-align: center; font-size: 11px; cursor: pointer; }
  .card img { width: 96px; border-radius: 5px; display: block; }
  .card .alt { width: 96px; height: 128px; border: 1px solid #aaa; border-radius: 5px; display: flex;
               align-items: center; justify-content: center; padding: 3px; box-sizing: border-box; background: #eee; }
  .card.selected img, .card.selected .alt { outline: 3px solid #e70; }
  .tok { display: inline-block; background: #333; color: #fff; border-radius: 10px; padding: 0 8px; margin-left: 6px; cursor: pointer; }
  .tok.selected { background: #e70; }
  .card.legal img, .card.legal .alt { outline: 3px solid #1a5fb4; }
  .tok.legal { background: #1a5fb4; }
  .zone.legal { border-color: #1a5fb4; box-shadow: 0 0 0 2px #9cf; }
  .panel.legal { border-color: #1a5fb4; box-shadow: 0 0 0 2px #9cf; }
  #quick button { margin-left: 4px; }
  .panel { background: #fff; border: 1px solid #ddd; border-radius: 6px; padding: 8px; margin-bottom: 10px; }
  .panel h3 { font-size: 13px; margin: 0 0 6px; }
  #log { font: 13px system-ui, sans-serif; max-height: 45vh; overflow: auto; }
  #log div { padding: 2px 0; border-bottom: 1px solid #eee; white-space: pre-wrap; }
  #log div.minor { color: #888; font-size: 12px; }
  #log div.round { font-weight: 600; }
  .logopt { font-weight: normal; font-size: 12px; margin-left: 1em; }
  input, select, button, textarea { font: inherit; } textarea { width: 100%; box-sizing: border-box; }
  #big { position: fixed; inset: 0; background: rgba(0,0,0,.6); display: none; align-items: center; justify-content: center; z-index: 5; }
  #big img { max-height: 90vh; max-width: 90vw; border-radius: 10px; }
</style></head>
<body>
<header>
  <h1 id="title"></h1>
  <label>Tag <input id="tag" list="tags" size="12" placeholder="e.g. play_card"></label>
  <datalist id="tags"></datalist>
  <span id="status"></span>
  <span id="quick"></span>
  <button id="cancel">Cancel</button>
</header>
<div class="layout">
  <main id="table"></main>
  <aside>
    <div class="panel" id="commitPanel">
      <h3>Secret bid</h3>
      <div>From <select id="cfrom"></select></div>
      <div id="ctokens"></div>
      <div><button id="commit">Commit</button> <span class="summary">selected cards go in too</span></div>
    </div>
    <div class="panel"><h3>Ask the referee</h3>
      <textarea id="note" rows="2" placeholder="a rules question, or 'done'"></textarea>
      <button id="send">Send</button></div>
    <div class="panel"><h3>Log <label class="logopt"><input type="checkbox" id="minor"> show bookkeeping</label></h3><div id="log"></div></div>
  </aside>
</div>
<div id="big"><img></div>
<script>
const $ = (id) => document.getElementById(id);
let S = null, sel = null;  // sel: {type: "card", ref, from} or {type: "tokens", kind, n, from}
const BID = "bid";    // every bid is a commit of this name; the referee reveals it
let busy = false;     // a request is on its way: clicks wait for it, so a double click moves once
let notice = null;    // the last result or error: [text, cls], shown until the next click
let prompted = null;  // the seq of the last prompt shown: a new one replaces the notice

function status(text, cls) { const s = $("status"); s.textContent = text; s.className = cls || ""; }
function hint() {
  if (!S.seat) return status("Spectator view: everything, read-only.");
  if (busy) return status("Sending…");
  if (!sel && notice) return status(...notice);
  if (!sel && S.prompt) return status(S.prompt.text, "prompt");
  if (!sel) return status(S.pending_commits && Object.keys(S.pending_commits).length
    ? "Committed, not revealed: " + Object.entries(S.pending_commits).map(([n, s]) => n + " by " + s.join(", ")).join("; ")
    : "Click a card or a token, then the zone it goes to. Right-click a card to see it large.");
  if (sel.type === "card") status(`Move ${sel.ref} from ${sel.from}: click the zone it goes to.`, "sel");
  else status(`Move ${sel.n} ${sel.kind} from ${sel.from}: click the zone they go to.`, "sel");
}
function start() { notice = null; return !busy && S.seat; }  // a click that may begin an action
async function post(kind, body) {
  if (busy) return false;
  busy = true; sel = null;  // the selection is used up now, before anything is awaited
  body.tag = $("tag").value;
  let ok = false;
  try {
    render();
    const r = await fetch("/api/" + kind, {method: "POST", headers: {"Content-Type": "application/json"},
                                          body: JSON.stringify(body)});
    const d = await r.json();
    ok = r.ok;
    notice = ok ? [d.lines.join("  |  "), ""] : [d.error, "err"];
  } catch (e) {
    notice = ["Could not reach the server: " + e, "err"];
  } finally {
    busy = false;
  }
  if (ok) await refresh(); else render();
  return ok;
}
function cardEl(c, zone, i, z) {
  const d = document.createElement("div"); d.className = "card";
  const img = document.createElement("img");
  const label = c.back ? "face down" : c.label;
  img.alt = label; img.title = c.back ? "face down" : c.text;
  img.onerror = () => { const a = document.createElement("div"); a.className = "alt"; a.textContent = label; img.replaceWith(a); };
  img.src = c.back ? `/png/${c.back}/_back.png` : c.img;
  d.appendChild(img);
  if (!c.back) { const t = document.createElement("div"); t.textContent = c.label; d.appendChild(t); }
  // a run of face-down cards shows once; it can give its top card, or the pile's bottom card
  let end = i; while (c.back && end + 1 < z.cards.length && z.cards[end + 1].back === c.back) end++;
  let ref = c.back ? (i === 0 ? "top" : end === z.cards.length - 1 ? "bottom" : null) : c.ref;
  if (sel && sel.type === "card" && sel.from === zone && sel.ref === ref) d.classList.add("selected");
  else if (!sel && ref && legalMoves().some((m) => m.from === zone && m.card === ref)) d.classList.add("legal");
  d.onclick = (ev) => {
    ev.stopPropagation();
    if (!start()) return;
    if (sel) return moveTo(zone);
    if (!ref) { notice = ["Only the top or bottom of a face-down pile can be taken.", "err"]; return render(); }
    sel = {type: "card", ref, from: zone}; render();
  };
  d.oncontextmenu = (ev) => { if (c.back) return; ev.preventDefault(); $("big").querySelector("img").src = c.img; $("big").style.display = "flex"; };
  return d;
}
// what answers the referee's prompt (its `legal` field), highlighted in blue
function legal() { return (S.prompt && S.prompt.legal) || {}; }
function legalMoves() { return legal().moves || []; }
function legalTokens() { return legal().tokens || []; }
function legalTarget(zone) {
  if (!sel) return false;
  if (sel.type === "card") return legalMoves().some((m) => m.from === sel.from && m.card === sel.ref && m.to === zone);
  return legalTokens().some((t) => t.from === sel.from && t.kind === sel.kind && t.n === sel.n && t.to === zone);
}
function moveTo(zone) {
  if (!sel || busy) return;
  if (sel.from === zone) { sel = null; render(); return; }
  if (sel.type === "card") post("move", {card: sel.ref, from: sel.from, to: zone});
  else post("tokens", {kind: sel.kind, n: sel.n, from: sel.from, to: zone});
}
function zoneEl(name, z) {
  const box = document.createElement("div");
  box.className = "zone" + (z.owner && z.owner === S.seat ? " mine" : "") + (sel ? " target" : "")
    + (legalTarget(name) ? " legal" : "");
  const count = z.count === null ? "cards hidden" : `${z.count} card${z.count === 1 ? "" : "s"}`;
  box.innerHTML = `<span class="zname"></span><span class="zmeta"></span>`;
  box.querySelector(".zname").textContent = name;
  box.querySelector(".zmeta").textContent = `${z.visibility}${z.owner ? ", " + z.owner : ""}, ${count}`;
  if (z.tokens === null && z.tokens_before) {  // what a public zone held before its owner's bid
    const had = Object.entries(z.tokens_before).map(([k, n]) => `${k} ${n}`).join(", ") || "no tokens";
    const t = document.createElement("span"); t.className = "tok before"; t.textContent = had + " before the bid";
    t.title = "What is left here stays hidden until the bid is revealed."; box.appendChild(t);
  } else if (z.tokens === null && (z.commit || z.visibility === "public" || z.visibility === "top_public")) {
    const t = document.createElement("span"); t.className = "tok"; t.textContent = "tokens hidden"; box.appendChild(t);
  } else for (const [k, n] of Object.entries(z.tokens || {})) {
    const t = document.createElement("span"); t.className = "tok"; t.textContent = `${k} ${n}`;
    const offer = legalTokens().filter((x) => x.from === name && x.kind === k);
    if (sel && sel.type === "tokens" && sel.from === name && sel.kind === k) t.classList.add("selected");
    else if (!sel && offer.length) t.classList.add("legal");
    t.onclick = (ev) => {
      ev.stopPropagation();
      if (!start()) return;
      if (sel) return moveTo(name);
      const m = prompt(`How many ${k} from ${name}?`, offer.length ? String(offer[0].n) : "1");
      if (!m || !(+m > 0)) return;
      sel = {type: "tokens", kind: k, n: +m, from: name}; render();
    };
    box.appendChild(t);
  }
  if (z.summary) { const s = document.createElement("div"); s.className = "summary"; s.textContent = z.summary; box.appendChild(s); }
  const row = document.createElement("div"); row.className = "cards";
  (z.cards || []).forEach((c, i) => {
    if (c.back && i > 0 && z.cards[i - 1].back === c.back) return;  // shown with its run
    const el = cardEl(c, name, i, z);
    if (c.back) {
      let n = 1; while (i + n < z.cards.length && z.cards[i + n].back === c.back) n++;
      const t = document.createElement("div");
      t.textContent = `${n} face down` + (i === 0 ? " (takes the top)" : i + n === z.cards.length ? " (takes the bottom)" : "");
      el.appendChild(t);
    }
    row.appendChild(el);
  });
  if (row.children.length) box.appendChild(row);
  box.onclick = () => moveTo(name);
  return box;
}
function render() {
  $("title").textContent = `${S.game} · ${S.name} · ${S.seat ? "you are " + S.seat : "spectator"} · move ${S.seq}`;
  const main = $("table"); main.innerHTML = "";
  const order = S.seat ? [S.seat, ...S.seats.filter((s) => s !== S.seat)] : S.seats;
  const groups = [["Table", (z) => !z.owner], ...order.map((s) => [s === S.seat ? s + " (you)" : s, (z) => z.owner === s])];
  for (const [title, pred] of groups) {
    const h = document.createElement("h2"); h.textContent = title; main.appendChild(h);
    const row = document.createElement("div"); row.className = "group"; main.appendChild(row);
    for (const [name, z] of Object.entries(S.zones)) if (pred(z)) row.appendChild(zoneEl(name, z));
  }
  const log = $("log"), atEnd = log.scrollTop + log.clientHeight >= log.scrollHeight - 4;
  const all = $("minor").checked;
  log.replaceChildren(...S.log.filter((l) => all || !l.minor).map((l) => {
    const d = document.createElement("div");
    d.textContent = l.text;
    d.className = l.minor ? "minor" : /^(Round \d|Score after|Game over)/.test(l.text) ? "round" : "";
    return d;
  }));
  if (atEnd) log.scrollTop = 1e9;
  $("tags").replaceChildren(...S.tags.map((t) => { const o = document.createElement("option"); o.value = t; return o; }));
  // the commit panel: your own zones that hold tokens
  $("commitPanel").style.display = S.seat ? "" : "none";
  const mine = Object.entries(S.zones).filter(([n, z]) => z.owner === S.seat && !z.commit);
  // rebuilt only when what it offers changes, so a refresh does not take the focus or the typing
  const from = $("cfrom"), keep = from.value, names = mine.map(([n]) => n);
  if (from.dataset.key !== names.join("|")) {
    from.dataset.key = names.join("|");
    from.replaceChildren(...names.map((n) => { const o = document.createElement("option"); o.textContent = n; return o; }));
    if (names.includes(keep)) from.value = keep;
    else { const r = mine.find(([n, z]) => z.tokens && Object.keys(z.tokens).length); if (r) from.value = r[0]; }
  }
  const z = S.zones[from.value], tokens = (z && z.tokens) || {};
  const kinds = Object.keys(tokens), ct = $("ctokens");
  if (ct.dataset.key !== from.value + "|" + kinds.join("|")) {
    ct.dataset.key = from.value + "|" + kinds.join("|");
    ct.replaceChildren(...kinds.map((k) => {
      const l = document.createElement("label"), i = document.createElement("input");
      i.name = k; i.type = "number"; i.min = 0; i.value = 0; i.style.width = "4em";
      l.append(k + " ", i, " "); return l;
    }));
    if (!kinds.length) ct.innerHTML = "<span class='summary'>no tokens there</span>";
  }
  for (const i of ct.querySelectorAll("input")) i.max = tokens[i.name];
  // a bid the prompt asks for: the panel is highlighted and set to the zone it comes from
  const c = legal().commit;
  $("commitPanel").classList.toggle("legal", !!c);
  if (c && from.value !== c.from && names.includes(c.from)) { from.value = c.from; return render(); }
  if (c) for (const i of ct.querySelectorAll("input")) if (i.name in c.tokens) i.max = c.tokens[i.name];
  // notes the prompt accepts, as buttons
  const notes = legal().notes || [], q = $("quick");
  if (q.dataset.key !== notes.join("|")) {
    q.dataset.key = notes.join("|");
    q.replaceChildren(...notes.map((text) => {
      const b = document.createElement("button"); b.textContent = text;
      b.onclick = () => { if (start()) post("note", {kind: "decision", text}); };
      return b;
    }));
  }
  $("cancel").style.display = sel ? "" : "none";
  hint();
}
async function refresh(since) {
  const r = await fetch("/api/state" + (since !== undefined ? "?since=" + since : ""));
  const s = await r.json();
  if (S && s.seq === S.seq) return;  // the long poll ran out with nothing new
  S = s;
  if (S.prompt && S.prompt.seq !== prompted) { prompted = S.prompt.seq; notice = null; }  // a new ask
  render();
}
async function loop() {
  for (;;) {
    try { await refresh(S ? S.seq : undefined); }
    catch (e) { status("Lost the server; retrying.", "err"); await new Promise((r) => setTimeout(r, 2000)); }
  }
}
$("cancel").onclick = () => { notice = null; sel = null; render(); };
$("cfrom").onchange = render;
$("commit").onclick = () => {
  if (!start()) return;
  const tokens = Object.fromEntries([...$("ctokens").querySelectorAll("input")].map((i) => [i.name, +i.value || 0]));
  const cards = sel && sel.type === "card" && sel.from === $("cfrom").value ? [sel.ref] : [];
  const what = Object.entries(tokens).filter(([k, n]) => n).map(([k, n]) => `${n} ${k}`).concat(cards).join(", ") || "nothing";
  if (confirm(`Bid ${what}? Nobody sees it until it is revealed.`))
    post("commit", {name: BID, from: $("cfrom").value, tokens, cards}).then((ok) => {
      if (ok) { $("ctokens").querySelectorAll("input").forEach((i) => { i.value = 0; }); }
    });
};
$("minor").checked = localStorage.getItem("cardkit-log-minor") === "1";
$("minor").onchange = () => { localStorage.setItem("cardkit-log-minor", $("minor").checked ? "1" : ""); render(); };
$("send").onclick = async () => { if (start() && await post("note", {kind: "question", text: $("note").value})) $("note").value = ""; };
$("big").onclick = () => { $("big").style.display = "none"; };
document.addEventListener("keydown", (e) => { if (e.key !== "Escape") return; $("big").style.display = "none"; if (!busy) { notice = null; sel = null; render(); } });
refresh().then(loop);
</script>
</body></html>
"""
