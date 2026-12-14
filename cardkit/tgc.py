"""Upload exported card images to existing decks at The Game Crafter (TGC).

Setup and use: docs/tgc.md. API: https://www.thegamecrafter.com/developer/

One upload, for every component with an exports.tgc.deck_id:

1. Read the secrets file (api_key_id, username, password) and log in.
2. Check everything before changing anything: no two components share a
   deck; every quantity is one TGC accepts (1-99); every deck can be read,
   is the product the export target says (MiniDeck, EuroSquareDeck, ...),
   TGC wants the image size we made, and is empty unless replace=True.
3. Per deck: with replace, delete the deck's cards; upload the back and set
   it on the deck; upload each face and add it as a card with the card's
   count as its quantity; then delete the older images in the component's
   own file folder (<root>/cardkit/<game>/<component>/, made by cardkit),
   which nothing uses any more.
4. Log out, also after an error.

dry_run stops after step 2 and prints what would change.
"""

from __future__ import annotations

import json
import os
import stat
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

API = "https://www.thegamecrafter.com/api"
SITE = "https://www.thegamecrafter.com"
DOCS = "docs/tgc.md"
DEFAULT_SECRETS = "tgc_secrets.json"  # at the repo root, git-ignored
SECRET_KEYS = ("api_key_id", "username", "password")
ROOT_FOLDER = "cardkit"  # every upload goes under <your TGC files>/cardkit/<game>/<component>
PAUSE = 0.5  # s after each change: at most ~2 requests a second, TGC allows 4
MAX_QUANTITY = 99  # TGC's limit for one card's quantity


class TgcError(Exception):
    """A problem to show the user. Never contains a secret."""


@dataclass
class DeckUpload:
    """One component's images and the deck they go to."""

    game: str
    component: str
    deck_id: str | None
    identity: str  # TGC product the deck must be, e.g. MiniDeck
    image_px: tuple[int, int]
    faces: list[tuple[Path, int]] = field(default_factory=list)  # (png, quantity)
    back: Path | None = None


def load_secrets(path: str | Path) -> tuple[dict, list[str]]:
    """The three login values, and warnings about the file. Errors name the
    problem and point to the docs; they never echo a value."""
    p = Path(path)
    if not p.exists():
        raise TgcError(f"no secrets file at {p}. Create it as {DOCS} explains.")
    try:
        data = json.loads(p.read_text())
    except json.JSONDecodeError as e:
        raise TgcError(f"{p} is not valid JSON (line {e.lineno}). Format: {DOCS}.") from None
    if not isinstance(data, dict):
        raise TgcError(f"{p} must hold one JSON object with {', '.join(SECRET_KEYS)}. Format: {DOCS}.")
    missing = [k for k in SECRET_KEYS if not (isinstance(data.get(k), str) and data[k].strip())]
    if missing:
        raise TgcError(
            f"{p} is missing {', '.join(missing)}. api_key_id is the Public Key of your TGC API key; "
            f"username and password are your TGC login. See {DOCS}."
        )
    warnings = []
    mode = p.stat().st_mode
    if os.name == "posix" and mode & (stat.S_IRWXG | stat.S_IRWXO):
        warnings.append(f"{p} can be read by other users of this computer; run: chmod 600 {p}")
    return {k: data[k] for k in SECRET_KEYS}, warnings


class Api:
    """Thin TGC API client. http is the requests module or a stand-in for tests."""

    def __init__(self, http):
        self.http = http
        self.sid: str | None = None
        self.user_id: str | None = None

    def call(self, method: str, path: str, data: dict | None = None, files=None, **params):
        if self.sid:
            params["session_id"] = self.sid
        try:
            r = self.http.request(method, API + path, params=params, data=data, files=files, timeout=120)
        except Exception as e:  # noqa: BLE001 - network errors; the message never includes the URL or session id
            raise TgcError(f"TGC {method} {path}: network error ({type(e).__name__})") from None
        try:
            body = r.json()
        except ValueError:
            raise TgcError(f"TGC {method} {path}: HTTP {r.status_code}, not JSON") from None
        if "error" in body or r.status_code >= 400:
            err = body.get("error") or {}
            raise TgcError(f"TGC {method} {path}: {err.get('message') or f'HTTP {r.status_code}'}")
        return body["result"]

    def items(self, path: str):
        """Every item of a paged list. TGC's next_page_number points past the
        last page (2 when there is 1 page), so stop at total_pages."""
        page = 1
        while True:
            res = self.call("GET", path, _items_per_page=100, _page_number=page)
            yield from res["items"]
            if page >= int(res["paging"].get("total_pages") or 1):
                return
            page += 1

    def login(self, secrets: dict) -> None:
        # Credentials in the POST body, not the URL, so they stay out of logs.
        res = self.call("POST", "/session", data=dict(secrets))
        self.sid, self.user_id = res["id"], res["user_id"]

    def logout(self) -> None:
        if self.sid:
            try:
                self.call("DELETE", f"/session/{self.sid}")
            finally:
                self.sid = None


@contextmanager
def session(secrets: dict, http):
    api = Api(http)
    api.login(secrets)
    try:
        yield api
    finally:
        try:
            api.logout()
        except TgcError:
            pass  # the session expires on its own; do not hide the real error


def deck_url(game_id: str, identity: str, deck_id: str) -> str:
    return f"{SITE}/make/games/{game_id}/{identity}/{deck_id}"


def _check(api: Api, plan: list[DeckUpload], replace: bool) -> tuple[dict[str, dict], list[str]]:
    """Each deck as TGC has it, and every reason not to upload."""
    decks, problems = {}, []
    owners: dict[str, list[str]] = {}
    for u in plan:
        owners.setdefault(u.deck_id, []).append(u.component)
        if not u.faces:  # e.g. a truncated CSV must not empty a deck
            problems.append(f"{u.component}: no cards to upload")
        for path, qty in u.faces:
            if not 1 <= qty <= MAX_QUANTITY:
                problems.append(f"{u.component}: card {path.stem} has count {qty}; TGC accepts 1 to {MAX_QUANTITY}")
    for deck_id, comps in owners.items():
        if len(comps) > 1:
            problems.append(f"{', '.join(comps)} all have deck_id {deck_id}; each component needs its own deck")
    for u in plan:
        try:
            deck = api.call("GET", f"/deck/{u.deck_id}")
        except TgcError as e:
            problems.append(f"{u.component}: cannot read deck {u.deck_id} ({e})")
            continue
        decks[u.deck_id] = deck
        if deck.get("identity") != u.identity:
            problems.append(
                f"{u.component}: deck {u.deck_id} is a {deck.get('identity')}, but exports.tgc makes {u.identity} images"
            )
            continue
        size = api.call("GET", f"/tgc/products/{u.identity}").get("size")
        want = f"{u.image_px[0]}x{u.image_px[1]}"
        if size != want:
            problems.append(f"{u.component}: TGC wants {size or 'an unknown size'} px for {u.identity}, the export makes {want}")
        n = int(deck.get("card_count") or 0)
        if n and not replace:
            problems.append(f"{u.component}: deck {u.deck_id} already has {n} cards; use --replace to replace them")
    return decks, problems


def _folder(api: Api, parent: str, name: str) -> str:
    for f in api.items(f"/folder/{parent}/folders"):
        if f["name"] == name:
            return f["id"]
    return api.call("POST", "/folder", data={"name": name, "user_id": api.user_id, "parent_id": parent})["id"]


def upload(
    plan: list[DeckUpload],
    secrets_path: str | Path,
    replace: bool = False,
    dry_run: bool = False,
    http=None,
    out: Callable[[str], None] | None = None,
    pause: float = PAUSE,
) -> None:
    """Upload the plan (see the module docstring). Raises TgcError, having
    changed nothing if the error is found by the checks."""
    if http is None:
        import requests as http
    if out is None:
        def out(line: str) -> None:
            print(line, flush=True)  # progress shows live, also when piped

    secrets, warnings = load_secrets(secrets_path)
    for w in warnings:
        out(f"warning: {w}")
    for u in plan:
        if not u.deck_id:
            out(f"{u.component}: no exports.tgc.deck_id in game.yaml, not uploaded")
    plan = [u for u in plan if u.deck_id]
    if not plan:
        return

    with session(secrets, http) as api:
        decks, problems = _check(api, plan, replace)
        if problems:
            raise TgcError("nothing uploaded:\n  " + "\n  ".join(problems))
        for u in plan:
            d = decks[u.deck_id]
            n = int(d.get("card_count") or 0)
            cards = sum(q for _, q in u.faces)
            verb = "would" if dry_run else "will"
            out(
                f"{u.component}: {d.get('identity')} '{d.get('name')}' has {n} cards; {verb} "
                + (f"delete them, " if n else "")
                + f"upload {len(u.faces)} faces ({cards} cards)"
                + (" and the back" if u.back else "")
            )
        if dry_run:
            out("dry run: nothing changed at TGC")
            return

        root = api.call("GET", f"/user/{api.user_id}")["root_folder_id"]
        base = _folder(api, _folder(api, root, ROOT_FOLDER), plan[0].game)
        for u in plan:
            if replace:
                for card in list(api.items(f"/deck/{u.deck_id}/cards")):
                    api.call("DELETE", f"/card/{card['id']}")
                    time.sleep(pause)
            folder = _folder(api, base, u.component)
            old_files = [f["id"] for f in api.items(f"/folder/{folder}/files")]

            def send(path: Path) -> str:
                with path.open("rb") as fh:
                    return api.call("POST", "/file", data={"name": path.name, "folder_id": folder}, files={"file": fh})["id"]

            if u.back:
                api.call("PUT", f"/deck/{u.deck_id}", data={"back_id": send(u.back)})
                out(f"{u.component}: back uploaded")
            for i, (path, qty) in enumerate(u.faces, 1):
                api.call(
                    "POST",
                    "/card",
                    data={"name": f"{u.component}_{path.stem}", "deck_id": u.deck_id, "quantity": qty, "face_id": send(path)},
                )
                out(f"{u.component}: {i}/{len(u.faces)} {path.name} x{qty}")
                time.sleep(pause)
            # Old images last: TGC refuses to delete a file a card or the deck back still uses.
            kept = 0
            for fid in old_files:
                try:
                    api.call("DELETE", f"/file/{fid}")
                except TgcError:
                    kept += 1
                time.sleep(pause)
            if kept:
                out(f"warning: {u.component}: {kept} old images still in use at TGC, left in its folder")

    out("Done. Proof each deck on TGC before ordering:")
    for u in plan:
        d = decks[u.deck_id]
        out(f"  {u.component}: {deck_url(d.get('game_id'), u.identity, u.deck_id)}")
