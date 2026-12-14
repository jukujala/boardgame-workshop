from cardkit.markup import asset_refs, render_block, render_inline


def icon(asset_id):
    return f'<img alt="{asset_id}">'


def test_asset_refs():
    assert asset_refs("{farmer}{arrow} 2x {influence}") == ["farmer", "arrow", "influence"]
    assert asset_refs(None) == []


def test_inline_icons_and_emphasis():
    out = render_inline("Gain **2** {army}.", icon)
    assert "<strong>2</strong>" in out
    # The icon and the full stop stay on one line.
    assert '<span class="nobr"><img alt="army">.</span>' in out


def test_icon_chain_is_one_unbreakable_word():
    out = render_inline("{soldier}({farmer}){arrow}{influence}", icon)
    assert out.count('class="nobr"') == 1


def test_block_lists():
    out = render_block("- one {coin}\n- two", icon)
    assert out.count("<li>") == 2


def test_newline_is_line_break():
    assert "<br" in render_inline("line one\nline two", icon)
