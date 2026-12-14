"""Sizes: card faces, and the print products a face is exported to.

A **face** is the card image edge to edge, nothing else. Its layout is in % of
the face. A component declares its face in game.yaml:

    face: {width: 600, height: 825}   # pixels at the game's render DPI (default 300)
    face: poker                       # or a preset: the trim size of a common card

A **product** is one physical use of the face (The Game Crafter mini card, a
print-and-play sheet). It owns trim size, bleed and safe zone, in mm. Exports
fit the face to the product; see cardkit/export.py.
"""

from __future__ import annotations

INCH = 25.4

# Common card trim sizes in mm, usable as face presets.
FACE_PRESETS = {
    "poker": (63.5, 88.9),  # 2.5" x 3.5"
    "bridge": (57.15, 88.9),  # 2.25" x 3.5"
    "mini": (44.45, 63.5),  # 1.75" x 2.5"
    "tarot": (69.85, 120.65),  # 2.75" x 4.75"
    "square": (63.5, 63.5),  # 2.5"
    "large_square": (69.85, 69.85),  # 2.75"
}

# The Game Crafter products: trim, bleed and safe zone in mm, and TGC's own name
# for the deck (`identity` in its API, /api/tgc/products/<identity>). The full
# image they want is trim + 2 * bleed at 300 DPI, e.g. 600x825 px for a mini
# card. TGC lists Euro cards in whole mm (63 x 88, 70 x 70) but wants the same
# pixel size as the inch cards, so the trims here are the inch sizes.
TGC_PRODUCTS = {
    "mini": {"trim": (44.45, 63.5), "bleed": INCH / 8, "safe": INCH / 8, "identity": "MiniDeck"},  # 600x825
    "poker": {"trim": (63.5, 88.9), "bleed": INCH / 8, "safe": INCH / 8, "identity": "PokerDeck"},  # 825x1125
    "euro_poker": {"trim": (63.5, 88.9), "bleed": INCH / 8, "safe": INCH / 8, "identity": "EuroPokerDeck"},  # 825x1125
    "euro_square": {"trim": (69.85, 69.85), "bleed": INCH / 8, "safe": INCH / 8, "identity": "EuroSquareDeck"},  # 900x900
}
# Old names, still accepted in game.yaml.
TGC_PRODUCT_ALIASES = {"large_square": "euro_square"}
TGC_DPI = 300


def resolve_face(conf: dict, dpi: int = 300) -> dict:
    """Face size of a component: width and height in mm, and px at the given DPI."""
    face = conf.get("face", "poker")
    if isinstance(face, str):
        if face not in FACE_PRESETS:
            raise ValueError(f"unknown face preset {face!r}; known: {sorted(FACE_PRESETS)}")
        w, h = FACE_PRESETS[face]
    elif isinstance(face, dict) and {"width", "height"} <= set(face):
        w, h = px_to_mm(float(face["width"]), dpi), px_to_mm(float(face["height"]), dpi)
    else:
        raise ValueError(f"face must be a preset name or {{width, height}} in px, got {face!r}")
    return {"width": w, "height": h, "px": (mm_to_px(w, dpi), mm_to_px(h, dpi))}


def mm_to_px(mm: float, dpi: float) -> int:
    return round(mm / INCH * dpi)


def px_to_mm(px: float, dpi: float) -> float:
    return px / dpi * INCH


def mm_to_css_px(mm: float) -> float:
    """CSS defines 96 px per inch."""
    return mm / INCH * 96
