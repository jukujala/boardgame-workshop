"""Compare rendered cards against reference images.

    cardkit compare [game]        current build vs games/<game>/reference/<component>/<id>.png
    cardkit diff <git-ref> [game] current build vs the same game built at another commit

For every card with a counterpart, writes build/compare/<component>/<id>.png:
reference | current | 50% overlay, and prints a difference score (mean
absolute pixel difference, 0 = identical, 255 = inverse). The worst ten go
into build/compare/worst.png.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageStat

from cardkit.browser import png_path
from cardkit.project import Game


@dataclass
class Comparison:
    component: str
    card_id: str
    score: float
    sheet: Path


def score(a: Image.Image, b: Image.Image) -> float:
    diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
    return sum(ImageStat.Stat(diff).mean) / 3


def _panel(ref: Image.Image, cur: Image.Image, label: str) -> Image.Image:
    w, h = ref.size
    gap, head = 8, 22
    out = Image.new("RGB", (3 * w + 2 * gap, h + head), "white")
    for i, (img, title) in enumerate(
        [(ref, "reference"), (cur, "current"), (Image.blend(ref, cur, 0.5), "overlay " + label)]
    ):
        out.paste(img, (i * (w + gap), head))
        ImageDraw.Draw(out).text((i * (w + gap) + 4, 4), title, fill="black")
    return out


def compare_dirs(game: Game, pairs: list[tuple[str, str, Path, Path]], out_name: str = "compare") -> list[Comparison]:
    """pairs: (component, id, reference png, current png)."""
    out_root = game.build_dir / out_name
    if out_root.exists():
        shutil.rmtree(out_root)
    results = []
    for comp, card_id, ref_path, cur_path in pairs:
        ref = Image.open(ref_path).convert("RGB")
        cur = Image.open(cur_path).convert("RGB")
        if cur.size != ref.size:
            cur = cur.resize(ref.size, Image.LANCZOS)
        s = score(ref, cur)
        sheet = out_root / comp / f"{card_id}.png"
        sheet.parent.mkdir(parents=True, exist_ok=True)
        _panel(ref, cur, f"{s:.1f}").save(sheet)
        results.append(Comparison(comp, card_id, s, sheet))
    results.sort(key=lambda c: -c.score)
    worst = results[:10]
    if worst:
        imgs = [Image.open(c.sheet) for c in worst]
        scale = 300 / max(i.height for i in imgs)
        imgs = [i.resize((int(i.width * scale), int(i.height * scale))) for i in imgs]
        contact = Image.new("RGB", (max(i.width for i in imgs), sum(i.height + 6 for i in imgs)), "white")
        y = 0
        for img in imgs:
            contact.paste(img, (0, y))
            y += img.height + 6
        contact.save(out_root / "worst.png")
    return results


def reference_pairs(game: Game, only=None, ids=None) -> list[tuple[str, str, Path, Path]]:
    pairs = []
    for comp in game.rendered_components(only):
        ref_dir = game.root / "reference" / comp.name
        for row in comp.rows:
            if ids and row["id"] not in ids:
                continue
            ref = ref_dir / f"{row['id']}.png"
            cur = png_path(game, comp.name, row["id"])
            if ref.exists() and cur.exists():
                pairs.append((comp.name, row["id"], ref, cur))
    return pairs


def build_at_ref(game: Game, git_ref: str) -> Path:
    """Build the game as it was at git_ref, in a temporary worktree. Returns its png dir."""
    repo = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], cwd=game.root, text=True).strip())
    tmp = Path(tempfile.mkdtemp(prefix="cardkit-diff-"))
    worktree = tmp / "tree"
    subprocess.run(["git", "worktree", "add", "--detach", str(worktree), git_ref], cwd=repo, check=True,
                   capture_output=True)
    try:
        game_rel = game.root.resolve().relative_to(repo)
        env = dict(os.environ, PYTHONPATH=str(worktree))
        # Run the old cardkit code from the worktree with this environment's Python.
        subprocess.run(
            [sys.executable, "-m", "cardkit.cli", "build", str(worktree / game_rel)],
            cwd=worktree, env=env, check=False,
        )
        out = game.build_dir / "diff_base"
        if out.exists():
            shutil.rmtree(out)
        shutil.copytree(worktree / game_rel / "build" / "png", out)
        return out
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(worktree)], cwd=repo, capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)


def ref_pairs_from_dir(game: Game, base: Path, only=None, ids=None) -> list[tuple[str, str, Path, Path]]:
    pairs = []
    for comp in game.rendered_components(only):
        for row in comp.rows:
            if ids and row["id"] not in ids:
                continue
            ref = base / comp.name / f"{row['id']}.png"
            cur = png_path(game, comp.name, row["id"])
            if ref.exists() and cur.exists():
                pairs.append((comp.name, row["id"], ref, cur))
    return pairs
