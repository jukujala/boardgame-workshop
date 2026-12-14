"""cardkit art: style.md, prompt, slot, models, post-steps, generate, sheet, pick."""

import base64
import io
import json
import math

import pytest
import yaml
from conftest import write
from PIL import Image

from cardkit.art import models, post
from cardkit.art.models import get_model, read_dotenv
from cardkit.art.prompt import assemble
from cardkit.art.slot import Slot, resolve_slot, resolve_slots
from cardkit.art.work import (
    candidates_dir,
    list_candidates,
    read_provenance,
    set_asset_file,
    stale_assets,
)
from cardkit.check import check_style
from cardkit.cli import main
from cardkit.project import GameError, load_game

STYLE = """
    # Tiny style

    Prose for people. Never sent.

    ```art-style
    kind: art
    prompt: Gouache painting,
      flat colours.
    composition: Wide panorama.
    avoid: [text, frames]
    subject: "{name}: {text}"
    post: [{crop: {position: 0.5}}, {resize: 1}, {convert: webp}]
    ```

    ```art-style
    kind: icon
    prompt: Bold black glyph on white.
    background: transparent
    slot: {aspect: 1, width: 256}
    post: [trim, {pad: 0.1}, {recolour: "--ink"}]
    ```
"""


@pytest.fixture
def art_game(tiny_game, tmp_path, monkeypatch):
    """The tiny game with a land picture on each card and a style.md."""
    monkeypatch.setenv("CARDKIT_WORK_DIR", str(tmp_path / "work"))
    root = tiny_game
    gy = root / "game.yaml"
    gy.write_text(gy.read_text().replace("text:  {type: text}", "text:  {type: text}\n      pic:   {type: asset}"))
    csv = root / "data" / "cards.csv"
    lines = csv.read_text().splitlines()
    csv.write_text("\n".join([lines[0] + ",pic", lines[1] + ",sky", lines[2] + ",sea"]) + "\n")
    ay = root / "assets" / "assets.yaml"
    ay.write_text(ay.read_text() + (
        "  sky: {kind: art, description: A wide sky.}\n"
        "  sea:\n"
        "    kind: art\n"
        "    # the sea\n"
        "    description: A calm sea.\n"
        "  glyph: {kind: icon, description: A key.}\n"
    ))
    tpl = root / "components" / "card" / "template.html"
    tpl.write_text(tpl.read_text().replace(
        "{% endblock %}", '<div class="layer pic bleeds"><img src="{{ asset(card.pic) }}"></div>\n{% endblock %}'))
    style = root / "components" / "card" / "style.css"
    style.write_text(style.read_text() + "\n.pic { left: calc(-1 * var(--bleed)); width: calc(100% + 2 * var(--bleed)); top: 65%; height: 30%; }"
                     "\n.pic img { width: 100%; height: 100%; object-fit: cover; display: block; }\n")
    (root / "theme.css").write_text(".card { --ink: #102030; }\n.red { --tone: #ff0000; }\n.blue { --tone: #0000ff; }\n")
    write(root / "style.md", STYLE)
    return root


def test_prompt_assembly(art_game):
    game = load_game(str(art_game))
    p = assemble(game, "sky")
    assert p.text == (
        "Gouache painting, flat colours.\n\nComposition: Wide panorama.\n\n"
        "Subject: A wide sky.\nAlpha: Gain {coin}.\n\nAvoid: text, frames."
    )
    assert "Prose" not in p.text
    assert assemble(game, "sky").hash == p.hash  # deterministic
    noted = assemble(game, "sky", note="less fog")
    assert noted.text.endswith("Note: less fog") and noted.hash == p.hash
    # A style field is looked up from a column.
    sm = art_game / "style.md"
    sm.write_text(sm.read_text().replace('subject: "{name}: {text}"',
                  'subject: "{name} on {tone}."\nfields:\n  tone: {from: kind, red: crimson}'))
    lines = assemble(load_game(str(art_game)), "sky").text.split("\n")
    assert "Alpha on crimson." in lines
    assert any("no value for kind 'blue'" in i.message for i in assemble(load_game(str(art_game)), "sea").issues)
    sm.write_text(sm.read_text().replace('"{name} on {tone}."', '"{name}: {text}"'))
    # Fields in the prompt: one card per asset fills it; an asset no card uses cannot.
    sm.write_text(sm.read_text().replace("Gouache painting,", "Gouache painting on {tone},").replace(
        'subject: "{name}: {text}"', 'subject: "{name}: {text}"\nfields:\n  tone: {from: kind, red: crimson, blue: navy}'))
    assert assemble(load_game(str(art_game)), "sky").text.startswith("Gouache painting on crimson,")
    assert any("no card uses the asset" in i.message for i in check_style(load_game(str(art_game)))) is False
    sm.write_text(sm.read_text().replace("prompt: Bold black glyph", "prompt: Bold {tone} glyph"))
    assert any("no card uses the asset" in i.message for i in check_style(load_game(str(art_game))))
    write(art_game / "style.md", STYLE)
    # A subject field the component does not have is an error.
    sm = art_game / "style.md"
    sm.write_text(sm.read_text().replace("{name}: {text}", "{city}"))
    assert any("'city'" in i.message for i in assemble(load_game(str(art_game)), "sky").issues)


def test_style_errors_are_checked(art_game):
    sm = art_game / "style.md"
    sm.write_text(sm.read_text().replace("{convert: webp}", "{sharpen: 2}") + "\n```art-style\nkind: back\n```\n")
    msgs = [i.message for i in check_style(load_game(str(art_game)))]
    assert any("unknown post-step 'sharpen'" in m for m in msgs)
    assert any("needs 'kind' and 'prompt'" in m for m in msgs)


def test_slots(art_game):
    game = load_game(str(art_game))
    slots = resolve_slots(game, ["sky", "back", "glyph", "coin"])
    # From use: the .pic box, bleeding sideways by the print target's 3 mm (3.43 mm of the face).
    assert slots["sky"].rule == "use"
    assert slots["sky"].width == 681 and abs(slots["sky"].height - 0.3 * 825) <= 1
    # A back covers the face plus bleed.
    assert (slots["back"].width, slots["back"].height) == (681, 906)
    # Used by no card: the kind default from style.md.
    assert slots["glyph"].rule == "kind default" and slots["glyph"].width == 256
    # An inline icon: height from the text, aspect from style.md (its width only follows the file).
    coin = slots["coin"]
    assert coin.rule == "kind default" and coin.boxes[0].inline and coin.aspect == 1
    assert coin.height == math.ceil(max(b.height for b in coin.boxes) - 1e-6)
    ay = art_game / "assets" / "assets.yaml"
    ay.write_text(ay.read_text().replace("sky: {kind: art,", "sky: {kind: art, aspect: 2,"))
    over = resolve_slot(load_game(str(art_game)), "sky")
    assert over.rule == "override" and over.aspect == 2 and over.width == 681


def test_imperion_backs_resolve_to_different_aspects():
    game = load_game("imperion")
    slots = resolve_slots(game, ["population_back", "land_back"])
    pop, land = slots["population_back"], slots["land_back"]
    assert pop.rule == land.rule == "use"
    assert abs(pop.aspect - 0.752) < 0.01 and abs(land.aspect - 1) < 0.01


def test_model_plans():
    slot = Slot(2.6, 970, 373, "use")
    sun = get_model("gpt-image-2.6-sunburst")
    plan = sun.plan(slot)
    w, h = plan.approx
    assert plan.tier == "1K" and w % 16 == 0 and h % 16 == 0 and abs(w / h - 2.6) < 0.05 and plan.covers
    assert sun.plan(slot, final=True).tier == "2K"
    # Beyond 3:1 the request is 3:1 and the crop does the rest.
    wide = sun.plan(Slot(5, 1000, 200, "use"))
    assert wide.approx[0] / wide.approx[1] <= 3
    nb = get_model("nano-banana-3")
    assert nb.plan(slot).aspect_ratio == "21:9" and nb.plan(Slot(0.75, 681, 906, "use")).aspect_ratio == "3:4"
    # A big slot needs a bigger tier.
    assert nb.plan(Slot(1, 3000, 3000, "use")).tier == "4K"
    with pytest.raises(GameError, match="unknown model"):
        get_model("nope")


def test_dotenv(tmp_path):
    env = tmp_path / ".env"
    env.write_text("# keys\nOPENAI_API_KEY='sk-1'\nexport OPENROUTER_API_KEY=or-2\n")
    assert read_dotenv(env) == {"OPENAI_API_KEY": "sk-1", "OPENROUTER_API_KEY": "or-2"}


def test_post_steps(art_game):
    game = load_game(str(art_game))
    ctx = post.Context(Slot(1, 100, 100, "use"), game)
    # A black square on white with wide margins.
    img = Image.new("RGB", (300, 200), "white")
    img.paste((0, 0, 0), (100, 50, 160, 150))
    out = post.pad(post.trim(img, ctx), ctx, margin=0.1)
    assert out.size == (120, 120) and out.getpixel((0, 0))[3] == 0
    glyph = post.recolour(out, ctx, colour="--ink")
    assert glyph.getpixel((60, 60)) == (0x10, 0x20, 0x30, 255)
    assert glyph.getpixel((1, 1))[3] == 0
    assert post.theme_colour(game, ".red --tone") == (255, 0, 0)
    with pytest.raises(GameError, match="several values"):
        post.theme_colour(game, "--tone")
    # crop: position 0 keeps the top.
    tall = Image.new("RGB", (100, 300), "white")
    tall.paste((255, 0, 0), (0, 0, 100, 100))
    top = post.crop(tall, ctx, position=0)
    assert top.size == (100, 100) and top.getpixel((50, 50)) == (255, 0, 0)
    with pytest.raises(GameError, match="unknown post-step"):
        post.parse_steps(["blur"])
    assert post.parse_steps([{"convert": "webp"}]) == [("convert", {"format": "webp"})]


def test_set_asset_file(tmp_path):
    ay = tmp_path / "assets.yaml"
    ay.write_text(
        "# header\nassets:\n"
        "  a: {kind: art, file: art/a.png, description: \"A, b.\"}\n"
        "  b: {kind: art, description: B.}\n"
        "  c:\n    kind: back\n    # comment\n    description: C.\n"
        "  d:\n    kind: back\n    file: backs/old.png\n"
        "  e: {kind: icon}\n"
    )
    for asset, rel in [("a", "art/a.webp"), ("b", "art/b.webp"), ("c", "backs/c.png"), ("d", "backs/d.webp")]:
        set_asset_file(ay, asset, rel)
    data = yaml.safe_load(ay.read_text())["assets"]
    assert data["a"] == {"kind": "art", "file": "art/a.webp", "description": "A, b."}
    assert data["b"]["file"] == "art/b.webp" and data["c"]["file"] == "backs/c.png"
    assert data["d"]["file"] == "backs/d.webp" and "# comment" in ay.read_text() and "# header" in ay.read_text()
    assert data["e"] == {"kind": "icon"}


def _png(size, colour) -> str:
    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def test_generate_sheet_pick(art_game, monkeypatch, tmp_path, capsys):
    calls = []

    def fake_post(url, key, body):
        calls.append((url, body))
        w, h = map(int, body["size"].split("x"))
        return {"data": [{"b64_json": _png((w, h), (40 * i, 90, 160))} for i in range(body["n"])],
                "usage": {"input_tokens": 200, "output_tokens": 1000}}

    monkeypatch.setattr(models, "_post", fake_post)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    assert main(["art", "generate", str(art_game), "sky", "-n", "2", "--note", "more clouds"]) == 0
    url, body = calls[0]
    assert url.endswith("/images/generations") and body["model"] == "gpt-image-2.6-sunburst"
    assert body["prompt"].endswith("Note: more clouds") and body["n"] == 2
    assert body["quality"] == "high"  # the model's default, so the provider does not pick an expensive one
    # 200 text tokens at $5/M and 1000 image tokens at $30/M, for 2 images.
    assert "cost: $0.03 this run; $0.03 for 2 candidates of tiny" in capsys.readouterr().out
    game = load_game(str(art_game))
    cands = list_candidates(game, "sky")
    assert [c.name for c in cands] == ["1", "2"]
    side = cands[0].sidecar
    assert side["model"] == "gpt-image-2.6-sunburst" and side["note"] == "more clouds"
    assert side["prompt_hash"] == assemble(game, "sky").hash and side["slot"]["rule"] == "use"
    assert side["cost_usd"] == 0.0155

    # The manual route: any image dropped into the folder is a candidate.
    Image.new("RGB", (900, 300), "green").save(cands[0].path.parent / "chat.png")
    assert main(["art", "generate", str(art_game), "sky", "-n", "1", "--ref", str(cands[0].path)]) == 0
    assert calls[-1][0].endswith("/images/edits") and calls[-1][1]["images"][0]["image_url"].startswith("data:image/png")
    assert [c.name for c in list_candidates(game, "sky")] == ["1", "2", "3", "chat"]

    assert main(["art", "sheet", str(art_game), "sky", "--no-open"]) == 0
    sheet = tmp_path / "work" / "art" / "tiny" / "sheet.html"
    assert "candidate chat" in sheet.read_text()
    card = tmp_path / "work" / "art" / "tiny" / "_sheet" / "sky" / "2" / "card-a.png"
    assert card.exists()
    # The real build is untouched.
    assert not (art_game / "build" / "html" / "card" / "a.html").exists() or \
        "_sheet" not in (art_game / "build" / "html" / "card" / "a.html").read_text()

    assert main(["art", "pick", str(art_game), "sky", "2"]) == 0
    game = load_game(str(art_game))
    picked = art_game / "assets" / "art" / "sky.webp"
    assert game.assets.file("sky") == picked
    slot = resolve_slot(game, "sky")
    assert Image.open(picked).size == (slot.width, slot.height)  # crop and resize: 1
    prov = read_provenance(game)["sky"]
    assert prov["model"] == "gpt-image-2.6-sunburst" and prov["file"] == "art/sky.webp" and prov["note"] == "more clouds"
    assert stale_assets(game) == []

    # Picking a manual candidate records it as manual.
    assert main(["art", "pick", str(art_game), "sea", "chat"]) == 1  # no candidates for sea
    assert main(["art", "pick", str(art_game), "sky", "chat"]) == 0
    assert read_provenance(load_game(str(art_game)))["sky"]["model"] == "manual"

    # A changed description makes it stale.
    ay = art_game / "assets" / "assets.yaml"
    ay.write_text(ay.read_text().replace("A wide sky.", "A stormy sky."))
    assert stale_assets(load_game(str(art_game))) == [("sky", "prompt changed (style, description or card fields) since it was generated")]


def test_missing_key(art_game, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(models, "REPO_ROOT", art_game)  # no .env there
    assert main(["art", "generate", str(art_game), "sky", "--model", "nano-banana-3"]) == 1


def test_prompt_json(art_game, capsys):
    assert main(["art", "prompt", str(art_game), "glyph", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["slot"]["rule"] == "kind default" and out["kind"] == "icon"


def test_pad_keeps_translucent_pixels(art_game):
    ctx = post.Context(Slot(2, 100, 50, "use"), load_game(str(art_game)))
    img = Image.new("RGBA", (10, 10), (255, 100, 50, 128))
    assert post.pad(img, ctx).getpixel((10, 5)) == (255, 100, 50, 128)


def test_partial_failure_keeps_candidates(art_game, monkeypatch):
    calls = []

    def fake_post(url, key, body):
        calls.append(body)
        if len(calls) == 2:
            raise GameError("HTTP 502: upstream failed")
        return {"data": [{"b64_json": _png((1024, 400), "blue")}]}

    monkeypatch.setattr(models, "_post", fake_post)
    monkeypatch.setattr(models, "ThreadPoolExecutor", lambda max_workers: _Serial())
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    assert main(["art", "generate", str(art_game), "sky", "-n", "3", "--model", "nano-banana-3"]) == 1
    assert [c.name for c in list_candidates(load_game(str(art_game)), "sky")] == ["1", "2"]


class _Serial:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def map(self, f, items):
        return [f(i) for i in items]


def test_pick_with_custom_registry_and_shared_file(art_game):
    root = art_game
    (root / "assets" / "assets.yaml").rename(root / "assets" / "catalog.yaml")
    gy = root / "game.yaml"
    gy.write_text(gy.read_text().replace("title: Tiny", "title: Tiny\nassets: assets/catalog.yaml"))
    cat = root / "assets" / "catalog.yaml"
    # sky and sea share one file; picking sky must not delete it.
    cat.write_text(cat.read_text().replace("sky: {kind: art,", "sky: {kind: art, file: art/shared.png,")
                   .replace("    kind: art\n    # the sea", "    kind: art\n    file: art/shared.png\n    # the sea"))
    (root / "assets" / "art").mkdir()
    Image.new("RGB", (900, 300), "red").save(root / "assets" / "art" / "shared.png")
    game = load_game(str(root))
    d = candidates_dir(game, "sky")
    d.mkdir(parents=True)
    Image.new("RGB", (900, 300), "green").save(d / "mine.png")
    assert main(["art", "pick", str(root), "sky", "mine"]) == 0
    game = load_game(str(root))
    assert game.assets.assets["sky"]["file"] == "art/sky.webp"
    assert game.assets.file("sea") == root / "assets" / "art" / "shared.png"
