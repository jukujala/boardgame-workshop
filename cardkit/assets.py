"""Asset registry: every image and font a game uses, by id.

assets/assets.yaml looks like:

    fonts:
      - {family: Tinos, file: fonts/Tinos-Regular.ttf}
      - {family: Tinos, file: fonts/Tinos-Italic.ttf, style: italic}
    assets:
      farmer:
        kind: icon            # icon | art | back | other
        file: icons/farmer.png
        description: White wheat ear on a black rounded square.
        aspect: 0.72          # optional: force width/height when used inline
        scale: 0.7            # optional: size relative to the default icon size

An asset with no file, or whose file does not exist yet, gets a generated
placeholder: a labelled coloured box. A game is playable before any art exists.
"""

from __future__ import annotations

import hashlib
import html
from dataclasses import dataclass, field
from pathlib import Path

import yaml

@dataclass
class AssetRegistry:
    game_root: Path
    assets_dir: Path
    assets: dict[str, dict] = field(default_factory=dict)
    fonts: list[dict] = field(default_factory=list)

    @classmethod
    def load(cls, game_root: Path, rel_path: str) -> "AssetRegistry":
        path = game_root / rel_path
        data = yaml.safe_load(path.read_text()) if path.exists() else {}
        data = data or {}
        assets = {k: dict(v or {}) for k, v in (data.get("assets") or {}).items()}
        return cls(
            game_root=game_root,
            assets_dir=path.parent,
            assets=assets,
            fonts=list(data.get("fonts") or []),
        )

    def __contains__(self, asset_id: str) -> bool:
        return asset_id in self.assets

    def ids(self) -> list[str]:
        return sorted(self.assets)

    def file(self, asset_id: str) -> Path | None:
        """The asset's real file, or None if it has none yet."""
        f = self.assets[asset_id].get("file")
        if f and (self.assets_dir / f).exists():
            return self.assets_dir / f
        return None

    def path(self, asset_id: str, build_dir: Path) -> Path:
        """Path to the file to use: the real file, or a placeholder written on demand."""
        if asset_id not in self.assets:
            raise UnknownAsset(asset_id, self.ids())
        real = self.file(asset_id)
        if real is not None:
            return real
        return write_placeholder(asset_id, self.assets[asset_id], build_dir / "placeholders")

    def is_placeholder(self, asset_id: str) -> bool:
        """True if the asset has no file yet and renders as a labelled box."""
        return self.file(asset_id) is None

    def css(self, rel) -> str:
        """@font-face rules and per-icon sizing. rel(path) gives the URL to use."""
        out = []
        for font in self.fonts:
            out.append(
                "@font-face { "
                f"font-family: {font['family']!r}; "
                f"src: url({rel(self.assets_dir / font['file'])!r}); "
                f"font-weight: {font.get('weight', 'normal')}; "
                f"font-style: {font.get('style', 'normal')}; }}"
            )
        for asset_id, a in sorted(self.assets.items()):
            rules = []
            if "scale" in a:
                rules.append(f"--s: {a['scale']}")
            if "aspect" in a:
                rules.append(f"aspect-ratio: {a['aspect']}; width: auto; object-fit: fill")
            if rules:
                out.append(f".icon-{asset_id} {{ {'; '.join(rules)}; }}")
        return "\n".join(out) + "\n"


class UnknownAsset(KeyError):
    def __init__(self, asset_id: str, known: list[str]):
        self.asset_id = asset_id
        self.known = known
        super().__init__(asset_id)

    def __str__(self) -> str:
        return f"unknown asset {{{self.asset_id}}}; known assets: {', '.join(self.known)}"


def _colour(asset_id: str) -> str:
    h = int(hashlib.sha1(asset_id.encode()).hexdigest()[:6], 16)
    return f"hsl({h % 360}, 45%, 70%)"


def write_placeholder(asset_id: str, meta: dict, out_dir: Path) -> Path:
    """A labelled box as SVG. Sized by kind; aspect from 'aspect' if given."""
    w, h = {"art": (800, 450), "back": (600, 840)}.get(meta.get("kind", "icon"), (200, 200))
    if "aspect" in meta:
        w = round(h * float(meta["aspect"]))
    label = html.escape(asset_id)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
        f'<rect x="2" y="2" width="{w - 4}" height="{h - 4}" rx="12" fill="{_colour(asset_id)}" '
        f'stroke="#333" stroke-width="4" stroke-dasharray="14 8"/>'
        f'<text x="50%" y="50%" text-anchor="middle" dominant-baseline="middle" '
        f'font-family="sans-serif" font-size="{max(18, min(w, h) // 6)}" fill="#222">{label}</text>'
        "</svg>"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{asset_id}.svg"
    if not path.exists() or path.read_text() != svg:
        path.write_text(svg)
    return path
