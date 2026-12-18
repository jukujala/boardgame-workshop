"""End-to-end: HTML, browser render, check, compare, exports. Needs Chromium."""

import json

import pytest
from PIL import Image, ImageChops

from cardkit.backends import render
from cardkit.browser import RenderOptions, png_path, render_pages
from cardkit.check import check_game
from cardkit.cli import main
from cardkit.compare import compare_dirs, reference_pairs
from cardkit.export import export_pdf, export_printer, export_tgc, export_tts, target, tts_grid
from cardkit.html import build_html
from cardkit.project import GameError, load_game


def test_raw_render(tiny_game):
    game = load_game(str(tiny_game))
    html = build_html(game)
    assert html.ok, html.issues
    assert {(p.component, p.card_id) for p in html.pages} == {("card", "a"), ("card", "b"), ("card", "_back")}
    assert (game.build_dir / "placeholders" / "back.svg").exists()
    dicts = json.loads((game.build_dir / "json" / "card.json").read_text())
    assert dicts[0]["card"]["name"] == "Alpha" and dicts[0]["card"]["power"] == 3

    result = render_pages(game, html)
    assert len(result.rendered) == 3
    # The raw card is exactly the face, no border.
    assert Image.open(png_path(game, "card", "a")).size == (600, 825)
    messages = [(i.card, i.message) for i in result.issues]
    assert any(card == "b" and "overflows" in m for card, m in messages)
    assert not any(card == "a" for card, m in messages)
    # No safe-zone checks on the raw card.
    assert not any("safe zone" in m for _, m in messages)

    again = render_pages(game, build_html(game))
    assert not again.rendered and len(again.cached) == 3


def test_scale(tiny_game):
    game = load_game(str(tiny_game))
    out = game.build_dir / "png@2x"
    render(game, options=RenderOptions(scale=2, out_dir=out), ids=["a"])
    assert Image.open(png_path(game, "card", "a", out)).size == (1200, 1650)


def test_check_reports_problems(tiny_game):
    csv = tiny_game / "data" / "cards.csv"
    csv.write_text(csv.read_text() + "a,Dup,red,1,{nope},1\n")
    issues = check_game(load_game(str(tiny_game)))
    text = "\n".join(str(i) for i in issues)
    assert "id 'a' is used by 2 rows" in text
    assert "unknown asset {nope}" in text
    assert "has no file yet" in text


def test_check_layout_on_every_element(tiny_game):
    style = tiny_game / "components" / "card" / "style.css"
    style.write_text(style.read_text().replace("top: 10%; height: 10%", "top: 95%; height: 10%"))
    issues = check_game(load_game(str(tiny_game)))
    assert any("cut by the card edge: div.title" in i.message for i in issues)
    # .full-bleed runs past the edge on purpose and is not reported.
    assert not any("div.bg" in i.message for i in issues)


def test_schema_error_skips_only_that_card(tiny_game):
    csv = tiny_game / "data" / "cards.csv"
    csv.write_text(csv.read_text().replace("a,Alpha,red", "a,Alpha,purple"))
    game = load_game(str(tiny_game))
    result = render(game)
    assert any(i.card == "a" and "'purple' is not one of" in i.message for i in result.issues)
    # Card b still renders, so its own layout problem (overflow) is reported in the same run.
    assert png_path(game, "card", "b").exists() and not png_path(game, "card", "a").exists()
    assert any(i.card == "b" and "overflows" in i.message for i in result.issues)


def test_template_error_is_reported(tiny_game):
    tpl = tiny_game / "components" / "card" / "template.html"
    tpl.write_text(tpl.read_text().replace("card.name", "card.missing_column"))
    html = build_html(load_game(str(tiny_game)))
    assert not html.ok
    assert any("missing_column" in i.message for i in html.issues)


def test_compare(tiny_game):
    game = load_game(str(tiny_game))
    render(game)
    ref = tiny_game / "reference" / "card"
    ref.mkdir(parents=True)
    Image.open(png_path(game, "card", "a")).save(ref / "a.png")
    Image.new("RGB", (600, 825), "white").save(ref / "b.png")
    results = {c.card_id: c.score for c in compare_dirs(game, reference_pairs(game))}
    assert results["a"] == 0
    assert results["b"] > 10
    assert (game.build_dir / "compare" / "worst.png").exists()


def test_export_fits(tiny_game):
    game = load_game(str(tiny_game))
    render(game)
    raw = Image.open(png_path(game, "card", "a")).convert("RGB")

    # frame: uniform scale onto a black border at the product's pixel size.
    tgc, _ = export_tgc(game)
    img = Image.open([p for p in tgc if p.name == "a.png"][0]).convert("RGB")
    assert img.size == (600, 825)
    assert img.getpixel((2, 2)) == (0, 0, 0)

    # bleed: re-rendered with the background running to the image edge.
    pdf, issues = export_pdf(game)
    assert pdf[0].stat().st_size > 1000
    bleed = Image.open(game.build_dir / "export" / "_fitted" / "print" / "card" / "a.png").convert("RGB")
    t = target(game, game.components["card"], "print")
    assert bleed.size == t.image_px
    r, g, b = bleed.getpixel((1, 1))
    assert r > 150 and g < 60  # the red .full-bleed background
    assert any("safe zone" in i.message and i.message.startswith("print:") for i in issues)

    # tts: raw faces, unchanged.
    tts, _ = export_tts(game)
    sheet = Image.open([p for p in tts if "sheet1" in p.name][0]).convert("RGB")
    assert ImageChops.difference(sheet.crop((0, 0, 600, 825)), raw).getbbox() is None


def _frame_widths(img: Image.Image) -> tuple[int, int]:
    """Black border at the left and top, measured through the middle."""
    w, h = img.size
    left = next(x for x in range(w) if img.getpixel((x, h // 2)) != (0, 0, 0))
    top = next(y for y in range(h) if img.getpixel((w // 2, y)) != (0, 0, 0))
    return left, top


def test_frame_reflow(tiny_game):
    gy = tiny_game / "game.yaml"
    gy.write_text(gy.read_text().replace("fit: frame, frame_color: black,", "fit: frame, frame_color: black, margin_px: 55,"))
    game = load_game(str(tiny_game))
    render(game)

    # Uniform scale: a 600x825 face inside 490x715 gets a wider border top and bottom.
    tgc, _ = export_tgc(game)
    left, top = _frame_widths(Image.open([p for p in tgc if p.name == "a.png"][0]).convert("RGB"))
    assert left == 55 and top > 70

    # reflow: re-rendered in the inner shape, so the border is even.
    gy.write_text(gy.read_text().replace("margin_px: 55,", "margin_px: 55, reflow: true,"))
    game = load_game(str(tiny_game))
    tgc, issues = export_tgc(game)
    img = Image.open([p for p in tgc if p.name == "a.png"][0]).convert("RGB")
    assert img.size == (600, 825)
    assert _frame_widths(img) == (55, 55)
    face = game.build_dir / "export" / "_fitted" / "tgc" / "_reflow" / "card" / "a.png"
    assert Image.open(face).size == (490, 715)
    # The raw cards are untouched, and layout issues of the reflowed render are reported.
    assert Image.open(png_path(game, "card", "a")).size == (600, 825)
    assert any(i.message.startswith("tgc:") and i.card == "b" for i in issues)


def _reflow(tiny_game, tts=False):
    gy = tiny_game / "game.yaml"
    text = gy.read_text().replace("fit: frame, frame_color: black,", "fit: frame, frame_color: black, reflow: true,")
    if tts:
        text = text.replace("print: {width_mm", "tts: {product: mini, fit: frame, reflow: true}\n      print: {width_mm")
    gy.write_text(text)


def _fix_overflow(tiny_game):
    csv = tiny_game / "data" / "cards.csv"
    csv.write_text("id,name,kind,power,text,count\na,Alpha,red,3,Gain {coin}.,2\nb,Beta,blue,4,Short.,1\n")


def test_tgc_upload_needs_no_errors(tiny_game, monkeypatch):
    calls = []
    monkeypatch.setattr("cardkit.tgc.upload", lambda plan, secrets, **kw: calls.append(plan))
    _reflow(tiny_game)

    # Card b overflows: an error, so nothing is uploaded.
    _, issues = export_tgc(load_game(str(tiny_game)), upload=True)
    assert calls == []
    assert any("upload skipped" in i.message for i in issues)

    # Without errors (warnings are fine), the upload goes ahead.
    _fix_overflow(tiny_game)
    _, issues = export_tgc(load_game(str(tiny_game)), upload=True)
    assert not any(i.level == "error" for i in issues), issues
    assert len(calls) == 1


def test_reflow_face_px_and_failed_pages(tiny_game):
    _reflow(tiny_game)
    _fix_overflow(tiny_game)
    tpl = tiny_game / "components" / "card" / "template.html"
    tpl.write_text(tpl.read_text().replace("{{ card.name }}", "{{ card.name }} {{ face.px[0] }}"))
    tgc, issues = export_tgc(load_game(str(tiny_game)))
    assert not any(i.level == "error" for i in issues), issues
    assert {"a.png", "b.png"} <= {p.name for p in tgc}

    # A page that fails to build is reported and left out, not replaced by the earlier image.
    tpl.write_text(tpl.read_text().replace("{{ face.px[0] }}", "{{ card.missing_field }}"))
    tgc, issues = export_tgc(load_game(str(tiny_game)))
    assert any(i.level == "error" and i.card == "a" and "not rendered" in i.message for i in issues)
    assert "a.png" not in {p.name for p in tgc}
    assert not (tiny_game / "build" / "export" / "tgc" / "card" / "a.png").exists()  # no stale copy


def test_removed_back_is_not_exported(tiny_game):
    game = load_game(str(tiny_game))
    render(game)  # leaves build/png/card/_back.png behind
    gy = tiny_game / "game.yaml"
    gy.write_text(gy.read_text().replace("    back: back\n", ""))
    _reflow(tiny_game)
    _fix_overflow(tiny_game)
    game = load_game(str(tiny_game))
    render(game)
    tgc, issues = export_tgc(game)
    _, pdf_issues = export_pdf(game)
    assert not any(i.level == "error" for i in issues + pdf_issues), issues + pdf_issues
    assert "_back.png" not in {p.name for p in tgc}


def test_tts_reports_reflow_issues(tiny_game):
    _reflow(tiny_game, tts=True)
    _, issues = export_tts(load_game(str(tiny_game)))
    assert any(i.message.startswith("tts:") and i.card == "b" for i in issues)


def test_bleed_needs_matching_shape(tiny_game):
    gy = tiny_game / "game.yaml"
    gy.write_text(gy.read_text().replace("tgc:   {product: mini, fit: frame,", "tgc:   {product: mini, fit: bleed,"))
    game = load_game(str(tiny_game))
    with pytest.raises(GameError, match="face shape to match the trim"):
        target(game, game.components["card"], "tgc")


def test_printenbind_pdfs(tiny_game):
    import pikepdf

    from cardkit.pdfx import BLACK

    gy = tiny_game / "game.yaml"
    assert export_printer(load_game(str(tiny_game)), "printenbind") == ([], [])  # no target declared
    line = "              print: {width_mm: 44.45, fit: bleed, bleed_mm: 3}\n"
    text = gy.read_text()
    indent = next(x for x in text.splitlines() if x.strip().startswith("print:")).split("print:")[0]
    conf = "printenbind: {width_mm: 62, height_mm: 88, bleed_mm: 3, fit: frame, margin_mm: 6, reflow: true, dpi: 600}"
    old = f"{indent}{line.strip()}\n"
    assert old in text
    gy.write_text(text.replace(old, f"{old}{indent}{conf}\n"))
    game = load_game(str(tiny_game))
    comp = game.rendered_components()[0]
    paths, _ = export_printer(game, "printenbind")
    assert paths[0].name == "card_62x88mm_fronts.pdf"
    # The card fills its frame: no strip of the white page at the right or bottom edge.
    face = Image.open(game.build_dir / "export/_fitted/printenbind/_reflow/card/a.png").convert("RGB")
    assert face.size == (1322, 1936)  # 68x94 mm minus 6 mm per side, at 600 DPI
    w, h = face.size
    assert face.getpixel((w - 1, 1)) == face.getpixel((1, h - 1)) == face.getpixel((1, 1)) != (255, 255, 255)
    mm = 72 / 25.4
    with pikepdf.open(paths[0]) as pdf:
        assert len(pdf.pages) == sum(comp.copies(r) for r in comp.rows)
        # PDF/X-1a:2001: version, conformance, printing condition, CMYK only.
        assert pdf.pdf_version == "1.3"
        assert str(pdf.docinfo["/GTS_PDFXConformance"]) == "PDF/X-1a:2001"
        intent = pdf.Root.OutputIntents[0]
        assert str(intent.OutputConditionIdentifier) == "FOGRA39" and intent.DestOutputProfile.N == 4
        assert all(p.Resources.XObject.Card.ColorSpace == "/DeviceCMYK" for p in pdf.pages)
        # The black border is the printer's rich black, not the profile's 317% ink.
        assert tuple(pdf.pages[0].Resources.XObject.Card.read_bytes()[:4]) == BLACK
        page = pdf.pages[0]
        assert [float(x) for x in page.mediabox] == pytest.approx([0, 0, 68 * mm, 94 * mm], abs=0.01)
        assert [float(x) for x in page.trimbox] == pytest.approx([3 * mm, 3 * mm, 65 * mm, 91 * mm], abs=0.01)


def _add_target(tiny_game, conf: str) -> None:
    gy = tiny_game / "game.yaml"
    text = gy.read_text()
    old = next(x for x in text.splitlines() if x.strip().startswith("print:")) + "\n"
    indent = old.split("print:")[0]
    gy.write_text(text.replace(old, f"{old}{indent}{conf}\n"))


def test_mbprint_pdf_interleaves_backs(tiny_game):
    import pikepdf

    from cardkit.pdfx import ink

    _add_target(tiny_game, "mbprint: {width_mm: 44.45, height_mm: 63.5, bleed_mm: 3, fit: frame, margin_mm: 4.5, reflow: true}")
    game = load_game(str(tiny_game))
    comp = game.rendered_components()[0]
    paths, _ = export_printer(game, "mbprint")
    assert [p.name for p in paths] == ["card_44.45x63.5mm.pdf"]
    with pikepdf.open(paths[0]) as pdf:
        cards = [p.Resources.XObject.Card.objgen for p in pdf.pages]
        assert len(cards) == 2 * sum(comp.copies(r) for r in comp.rows)
        assert len(set(cards[1::2])) == 1 and cards[1] not in cards[0::2]  # front, back, front, back
        assert tuple(pdf.pages[0].Resources.XObject.Card.read_bytes()[:4]) == ink((30, 30, 0, 100))


def test_mbprint_needs_backs(tiny_game):
    _add_target(tiny_game, "mbprint: {width_mm: 44.45, height_mm: 63.5, bleed_mm: 3, fit: frame, margin_mm: 4.5, reflow: true}")
    gy = tiny_game / "game.yaml"
    gy.write_text("\n".join(x for x in gy.read_text().splitlines() if x.strip() != "back: back") + "\n")
    game = load_game(str(tiny_game))
    with pytest.raises(GameError, match="needs a back"):
        export_printer(game, "mbprint")


def test_near_black_ink_is_continuous():
    from cardkit.pdfx import ink, to_cmyk

    black = ink((30, 30, 0, 100))
    total = [sum(to_cmyk(Image.new("RGB", (1, 1), (v, v, v)), black).getpixel((0, 0))) / 2.55 for v in range(256)]
    assert round(total[0]) == 160  # pure black is the printer's rich black
    assert max(total) < 250  # edge greys never jump to the profile's 317%
    assert max(abs(a - b) for a, b in zip(total, total[1:])) < 5


def test_mpc_pngs(tiny_game):
    _add_target(tiny_game, "mpc: {width_mm: 44.45, height_mm: 63.5, bleed_mm: 3.175, fit: frame, margin_mm: 4.66, reflow: true}")
    game = load_game(str(tiny_game))
    comp = game.rendered_components()[0]
    paths, _ = export_printer(game, "mpc")
    copies = sum(comp.copies(r) for r in comp.rows)
    assert [p.name for p in paths] == [f"front_{n:03d}.png" for n in range(1, copies + 1)] + ["back.png"]
    assert {p.parent.name for p in paths} == {"card_44.45x63.5mm"}
    assert Image.open(paths[0]).size == (600, 825)  # MPC's mini card: 1.75x2.5 in plus 1/8 in bleed, 300 DPI


def test_tts_grid():
    assert tts_grid(22, 900, 900) == (5, 5)
    cols, rows = tts_grid(70, 600, 825)
    assert cols * rows >= 70 and cols <= 10 and rows <= 7


def test_cli_rulebook(tiny_game):
    assert main(["export", "rulebook", str(tiny_game)]) == 0
    assert (tiny_game / "build" / "export" / "rulebook.pdf").exists()


def test_safe_zone_checks_text_inside_spans(tiny_game):
    """Words of a rich-text row (inside <span class="rich">) are checked, not only its icons."""
    tpl = tiny_game / "components" / "card" / "template.html"
    tpl.write_text(tpl.read_text().replace(
        '<div class="layer body text">{{ rich(card.text) }}</div>',
        '<div class="layer row at-left">{{ rich("near the edge") }}</div>'))
    style = tiny_game / "components" / "card" / "style.css"
    style.write_text(style.read_text() + ".row { left: 0.5%; top: 50%; font-size: 9pt; }\n")
    game = load_game(str(tiny_game))
    render(game)
    _, issues = export_pdf(game)
    assert any("outside the safe zone: div.row" in i.message for i in issues)


def test_qr_helper_and_product_alias(tiny_game):
    from cardkit.html import _PageContext

    svg = str(_PageContext.qr("https://example.com/rules"))
    assert svg.startswith("<svg") and 'class="qr-code"' in svg and "width=" not in svg.split(">")[0]

    gy = tiny_game / "game.yaml"
    gy.write_text(gy.read_text().replace("tgc:   {product: mini,", "tgc:   {product: large_square,"))
    game = load_game(str(tiny_game))
    t = target(game, game.components["card"], "tgc")
    assert t.conf["product"] == "euro_square" and t.image_px == (900, 900)


def test_tgc_only_some_components(tiny_game, monkeypatch):
    calls = []
    monkeypatch.setattr("cardkit.tgc.upload", lambda plan, secrets, **kw: calls.append([u.component for u in plan]))
    csv = tiny_game / "data" / "cards.csv"
    csv.write_text("id,name,kind,power,text,count\na,Alpha,red,3,Gain {coin}.,2\nb,Beta,blue,4,Short.,1\n")
    game = load_game(str(tiny_game))
    render(game)
    with pytest.raises(GameError, match="unknown component"):
        export_tgc(game, only=["nothing"], upload=True)
    export_tgc(game, only=["card"], upload=True)
    assert calls[-1] == ["card"]


def test_export_flags_need_upload(tiny_game):
    assert main(["export", "tgc", str(tiny_game), "--replace"]) == 2
    assert main(["export", "all", str(tiny_game), "-c", "card"]) == 2


def test_tgc_shared_deck_seen_through_component_filter(tiny_game, monkeypatch):
    """-c card must still see that another component uses the same deck."""
    calls = []
    monkeypatch.setattr("cardkit.tgc.upload", lambda plan, secrets, **kw: calls.append(plan))
    gy = tiny_game / "game.yaml"
    text = gy.read_text()
    block = text[text.index("  card:\n"):text.index("  cube:\n")]
    gy.write_text(text.replace("  cube:\n", block.replace("  card:\n", "  card2:\n") + "  cube:\n"))
    (tiny_game / "components" / "card2").symlink_to(tiny_game / "components" / "card")
    (tiny_game / "data" / "cards.csv").write_text("id,name,kind,power,text,count\na,Alpha,red,3,Gain {coin}.,2\n")
    game = load_game(str(tiny_game))
    render(game)
    _, issues = export_tgc(game, upload=True, replace=True, only=["card"])
    assert any("card, card2 all have deck_id DECK1" in i.message for i in issues)
    assert calls == []  # the error gate stopped the upload
