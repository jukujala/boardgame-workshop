import textwrap
from pathlib import Path

import pytest
from PIL import Image


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip())


@pytest.fixture
def tiny_game(tmp_path: Path) -> Path:
    """A two-card game with one real icon, one placeholder asset and one overflowing card."""
    root = tmp_path / "tiny"
    write(root / "game.yaml", """
        title: Tiny
        components:
          card:
            data: data/cards.csv
            face: {width: 600, height: 825}
            back: back
            columns:
              name:  {type: text, required: true}
              kind:  {type: enum, values: [red, blue]}
              power: {type: int}
              text:  {type: text}
            exports:
              tgc:   {product: mini, fit: frame, frame_color: black, deck_id: DECK1}
              print: {width_mm: 44.45, fit: bleed, bleed_mm: 3}
          cube:
            kind: token
            quantity: 10
    """)
    write(root / "data" / "cards.csv", """
        id,name,kind,power,text,count
        a,Alpha,red,3,Gain {coin}.,2
        b,Beta,blue,4,"{too_long}",1
    """.replace("{too_long}", "word " * 400))
    write(root / "assets" / "assets.yaml", """
        assets:
          coin: {kind: icon, file: icons/coin.png, description: A gold coin.}
          star: {kind: icon, file: icons/star.webp, description: A star.}
          back: {kind: back, description: Plain back. No file yet.}
    """)
    (root / "assets" / "icons").mkdir(parents=True)
    Image.new("RGBA", (64, 64), (230, 180, 20, 255)).save(root / "assets" / "icons" / "coin.png")
    Image.new("RGB", (64, 64), (20, 20, 200)).save(root / "assets" / "icons" / "star.webp")
    write(root / "components" / "card" / "template.html", """
        {% extends "card.html" %}
        {% block face %}
        <div class="layer bg full-bleed"></div>
        <div class="layer title center text">{{ card.name }}</div>
        <div class="layer body text">{{ rich(card.text) }}</div>
        {% endblock %}
    """)
    write(root / "components" / "card" / "style.css", """
.bg { background: rgb(200, 0, 0); }
        .title { left: 10%; width: 80%; top: 10%; height: 10%; font-size: 10pt; }
        .body { left: 10%; width: 80%; top: 30%; height: 30%; font-size: 9pt; }
    """)
    write(root / "rules.md", """
        # Tiny

        Collect {coin} and {star}.

        > [!design]
        > Secret note.

        ```rule-card
        id: I
        title: Turn
        ---
        Take one {coin}.
        ```
    """)
    return root
