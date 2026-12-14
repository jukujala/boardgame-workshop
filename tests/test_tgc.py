"""cardkit.tgc against a fake TGC server: no network."""

import json
import os
from pathlib import Path

import pytest
from PIL import Image

from cardkit.tgc import DeckUpload, TgcError, load_secrets, upload

PASSWORD = "s3cret-pw"


class Resp:
    def __init__(self, body, status=200):
        self.body, self.status_code = body, status

    def json(self):
        return self.body


class FakeTgc:
    """Just enough of TGC's API: decks, cards, folders, files, sessions."""

    def __init__(self, decks):
        self.decks = decks  # id -> {"identity", "name", "game_id", "cards": [...]}
        self.folders = {"ROOT": {"name": "root", "parent": None}}
        self.files = {}  # id -> folder
        self.calls = []
        self.sessions = set()
        self.fail_on = None  # (method, path) that returns an error
        self.n = 0

    def _id(self, prefix):
        self.n += 1
        return f"{prefix}{self.n}"

    def request(self, method, url, params=None, data=None, files=None, timeout=None):
        path = url.split("/api", 1)[1]
        params, data = dict(params or {}), dict(data or {})
        self.calls.append((method, path, params, data))
        if (method, path) == self.fail_on:
            return Resp({"error": {"code": 500, "message": "boom"}}, 500)
        parts = path.strip("/").split("/")
        if path == "/session" and method == "POST":
            sid = self._id("S")
            self.sessions.add(sid)
            return Resp({"result": {"id": sid, "user_id": "U"}})
        if parts[0] == "session" and method == "DELETE":
            self.sessions.discard(parts[1])
            return Resp({"result": {"success": 1}})
        if path == "/user/U":
            return Resp({"result": {"root_folder_id": "ROOT"}})
        if parts[0] == "tgc":
            size = {"MiniDeck": "600x825", "EuroSquareDeck": "900x900"}[parts[2]]
            return Resp({"result": {"size": size}})
        if parts[0] == "deck" and len(parts) == 2 and method == "GET":
            if parts[1] not in self.decks:
                return Resp({"error": {"code": 404, "message": "not found"}}, 404)
            d = self.decks[parts[1]]
            return Resp({"result": {**{k: v for k, v in d.items() if k != "cards"}, "card_count": len(d["cards"])}})
        if parts[0] == "deck" and method == "PUT":
            self.decks[parts[1]]["back_id"] = data["back_id"]
            return Resp({"result": {}})
        if parts[0] == "deck" and parts[-1] == "cards":
            return Resp(self._page([{"id": c["id"]} for c in self.decks[parts[1]]["cards"]]))
        if path == "/card" and method == "POST":
            card = {"id": self._id("C"), **data}
            self.decks[data["deck_id"]]["cards"].append(card)
            return Resp({"result": card})
        if parts[0] == "card" and method == "DELETE":
            for d in self.decks.values():
                d["cards"] = [c for c in d["cards"] if c["id"] != parts[1]]
            return Resp({"result": {"success": 1}})
        if parts[0] == "folder" and parts[-1] == "folders":
            kids = [{"id": i, "name": f["name"]} for i, f in self.folders.items() if f["parent"] == parts[1]]
            return Resp(self._page(kids))
        if parts[0] == "folder" and parts[-1] == "files":
            return Resp(self._page([{"id": i} for i, f in self.files.items() if f == parts[1]]))
        if path == "/folder" and method == "POST":
            fid = self._id("D")
            self.folders[fid] = {"name": data["name"], "parent": data["parent_id"]}
            return Resp({"result": {"id": fid}})
        if path == "/file" and method == "POST":
            fid = self._id("F")
            self.files[fid] = data["folder_id"]
            return Resp({"result": {"id": fid}})
        if parts[0] == "file" and method == "DELETE":
            used = {d.get("back_id") for d in self.decks.values()}
            used |= {c.get("face_id") for d in self.decks.values() for c in d["cards"]}
            if parts[1] in used:  # like TGC
                return Resp({"error": {"code": 400, "message": "This file is in use by one or more game components."}}, 400)
            del self.files[parts[1]]
            return Resp({"result": {"success": 1}})
        raise AssertionError(f"unexpected {method} {path}")

    def _page(self, items):
        # Like TGC: page size from _items_per_page, and next_page_number always one more,
        # even on the last page.
        params = self.calls[-1][2]
        per, page = int(params.get("_items_per_page", 25)), int(params.get("_page_number", 1))
        total_pages = max(1, -(-len(items) // per))
        return {"result": {"items": items[(page - 1) * per : page * per], "paging": {
            "total_items": len(items), "page_number": str(page), "total_pages": total_pages,
            "next_page_number": page + 1, "items_per_page": str(per)}}}

    def changes(self):
        return [c for c in self.calls if c[0] != "GET" and c[1] != "/session" and not c[1].startswith("/session/")]


@pytest.fixture
def secrets(tmp_path):
    p = tmp_path / "tgc_secrets.json"
    p.write_text(json.dumps({"api_key_id": "PUBKEY", "username": "me", "password": PASSWORD}))
    p.chmod(0o600)
    return p


@pytest.fixture
def plan(tmp_path):
    def png(name):
        p = tmp_path / name
        Image.new("RGB", (600, 825)).save(p)
        return p

    return [DeckUpload("tiny", "card", "DECK1", "MiniDeck", (600, 825), [(png("a.png"), 2), (png("b.png"), 1)], png("_back.png"))]


def deck(cards=()):
    return {"DECK1": {"identity": "MiniDeck", "name": "Cards", "game_id": "G1", "cards": list(cards)}}


def run(plan, secrets, server, **kw):
    lines = []
    upload(plan, secrets, http=server, out=lines.append, pause=0, **kw)
    return lines


def test_upload(plan, secrets):
    server = FakeTgc(deck())
    lines = run(plan, secrets, server)
    cards = server.decks["DECK1"]["cards"]
    assert [(c["name"], c["quantity"]) for c in cards] == [("card_a", 2), ("card_b", 1)]
    assert server.decks["DECK1"]["back_id"]
    # Files go to <root>/cardkit/<game>/<component>, not the root folder.
    names = {f["name"] for f in server.folders.values()}
    assert {"cardkit", "tiny", "card"} <= names
    assert "ROOT" not in server.files.values()
    # Login in the body, never in the URL; logged out at the end.
    login = server.calls[0]
    assert login[1] == "/session" and login[3]["password"] == PASSWORD and "password" not in login[2]
    assert not server.sessions
    assert any("G1/MiniDeck/DECK1" in line for line in lines)
    assert not any(PASSWORD in line for line in lines)


def test_checks_change_nothing(plan, secrets):
    server = FakeTgc({"DECK1": {**deck()["DECK1"], "identity": "EuroSquareDeck"}})
    with pytest.raises(TgcError, match="is a EuroSquareDeck, but exports.tgc makes MiniDeck"):
        run(plan, secrets, server)
    assert server.changes() == [] and not server.sessions

    server = FakeTgc(deck(cards=[{"id": "OLD"}]))
    with pytest.raises(TgcError, match="already has 1 cards; use --replace"):
        run(plan, secrets, server)
    assert server.changes() == []

    server = FakeTgc({})
    with pytest.raises(TgcError, match="cannot read deck"):
        run(plan, secrets, server)


def test_replace_and_dry_run(plan, secrets):
    server = FakeTgc(deck(cards=[{"id": "OLD"}]))
    lines = run(plan, secrets, server, replace=True, dry_run=True)
    assert server.changes() == [] and "dry run" in lines[-1]

    run(plan, secrets, server, replace=True)
    assert [c["name"] for c in server.decks["DECK1"]["cards"]] == ["card_a", "card_b"]
    # A second replace leaves one copy of each image in the component's folder.
    run(plan, secrets, server, replace=True)
    assert len(server.decks["DECK1"]["cards"]) == 2 and len(server.files) == 3


def test_logout_after_error(plan, secrets):
    server = FakeTgc(deck())
    server.fail_on = ("POST", "/card")
    with pytest.raises(TgcError, match="boom"):
        run(plan, secrets, server)
    assert not server.sessions


def test_secrets_file(tmp_path, secrets):
    with pytest.raises(TgcError, match="no secrets file"):
        load_secrets(tmp_path / "missing.json")
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"api_key_id": "", "username": "me", "password": PASSWORD}))
    with pytest.raises(TgcError, match="missing api_key_id. api_key_id is the Public Key") as e:
        load_secrets(bad)
    assert PASSWORD not in str(e.value)
    assert load_secrets(secrets)[1] == []
    if os.name == "posix":
        secrets.chmod(0o644)
        assert "chmod 600" in load_secrets(secrets)[1][0]


def test_paging_stops_at_last_page(plan, secrets):
    """TGC's next_page_number points past the last page; a deck of 150 cards spans two pages."""
    server = FakeTgc(deck(cards=[{"id": f"OLD{i}"} for i in range(150)]))
    run(plan, secrets, server, replace=True)
    assert [c["name"] for c in server.decks["DECK1"]["cards"]] == ["card_a", "card_b"]
    pages = [c[2]["_page_number"] for c in server.calls if c[1] == "/deck/DECK1/cards"]
    assert pages == [1, 2]


def test_checks_quantity_shared_deck_and_size(plan, secrets, tmp_path):
    bad = [DeckUpload("tiny", "card", "DECK1", "MiniDeck", (600, 825), [(plan[0].faces[0][0], 100), (plan[0].faces[1][0], 0)])]
    server = FakeTgc(deck())
    with pytest.raises(TgcError) as e:
        run(bad, secrets, server)
    assert "card a has count 100" in str(e.value) and "card b has count 0" in str(e.value)
    assert server.changes() == []

    twin = DeckUpload("tiny", "other", "DECK1", "MiniDeck", (600, 825), list(plan[0].faces))
    with pytest.raises(TgcError, match="card, other all have deck_id DECK1"):
        run(plan + [twin], secrets, server)
    assert server.changes() == []

    wrong = [DeckUpload("tiny", "card", "DECK1", "MiniDeck", (825, 1125), list(plan[0].faces))]
    with pytest.raises(TgcError, match="TGC wants 600x825 px for MiniDeck, the export makes 825x1125"):
        run(wrong, secrets, server)
    assert server.changes() == []


def test_network_error_is_clean(plan, secrets):
    class Down(FakeTgc):
        def request(self, method, url, **kw):
            if "/deck/" in url:
                raise ConnectionError(f"cannot reach {url}?session_id=SECRET-SID")
            return super().request(method, url, **kw)

    server = Down(deck())
    with pytest.raises(TgcError) as e:
        run(plan, secrets, server)
    assert "network error (ConnectionError)" in str(e.value)
    assert "SECRET-SID" not in str(e.value) and "session_id" not in str(e.value)
    assert not server.sessions


def test_no_faces_changes_nothing(plan, secrets):
    server = FakeTgc(deck(cards=[{"id": "OLD"}]))
    empty = [DeckUpload("tiny", "card", "DECK1", "MiniDeck", (600, 825), [], plan[0].back)]
    with pytest.raises(TgcError, match="card: no cards to upload"):
        run(empty, secrets, server, replace=True)
    assert server.changes() == [] and server.decks["DECK1"]["cards"] == [{"id": "OLD"}]
