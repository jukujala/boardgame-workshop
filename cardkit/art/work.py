"""Candidates, pick and provenance.

    work/art/<game>/<asset_id>/<n>.png    a candidate (any image file works: the
    work/art/<game>/<asset_id>/<n>.json   manual route drops files here) and its sidecar
    work/art/<game>/<asset_id>/_post/     candidates after the post-steps, for the sheet
    assets/provenance.yaml                prompt hash, model and date of each picked file
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from cardkit.art import post
from cardkit.art.models import Model, Plan, generate
from cardkit.art.prompt import Prompt, assemble
from cardkit.art.slot import Slot
from cardkit.art.style import StyleGuide, load_style
from cardkit.project import REPO_ROOT, Game, GameError

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
KIND_DIRS = {"art": "art", "icon": "icons", "back": "backs"}
PROVENANCE = "provenance.yaml"


def work_root() -> Path:
    return Path(os.environ.get("CARDKIT_WORK_DIR") or REPO_ROOT / "work")


def candidates_dir(game: Game, asset_id: str) -> Path:
    return work_root() / "art" / game.id / asset_id


@dataclass
class Candidate:
    name: str  # the file stem: "3" for a generated one, anything for a dropped-in file
    path: Path

    @property
    def sidecar(self) -> dict:
        p = self.path.with_suffix(".json")
        return json.loads(p.read_text()) if p.exists() else {}


def _order(name: str):
    return (0, int(name), "") if name.isdigit() else (1, 0, name)


def list_candidates(game: Game, asset_id: str) -> list[Candidate]:
    d = candidates_dir(game, asset_id)
    if not d.is_dir():
        return []
    found = [Candidate(p.stem, p) for p in d.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES]
    return sorted(found, key=lambda c: _order(c.name))


def find_candidate(game: Game, asset_id: str, name: str) -> Candidate:
    cands = list_candidates(game, asset_id)
    for c in cands:
        if c.name == str(name):
            return c
    known = ", ".join(c.name for c in cands) or "none"
    raise GameError(f"no candidate {name!r} for {asset_id} in {candidates_dir(game, asset_id)}; candidates: {known}")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def generate_candidates(game: Game, prompt: Prompt, slot: Slot, model: Model, plan: Plan, n: int,
                        quality: str | None = None, note: str | None = None) -> list[Path]:
    background = prompt.style.background if prompt.style else None
    images, errors = generate(model, prompt.text, prompt.references, plan, n, background, quality)
    out_dir = candidates_dir(game, prompt.asset_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    numbers = [int(c.name) for c in list_candidates(game, prompt.asset_id) if c.name.isdigit()]
    start = max(numbers, default=0) + 1
    paths = []
    for i, img in enumerate(images):
        path = out_dir / f"{start + i}.{img.ext}"
        path.write_bytes(img.data)
        sidecar = {
            "asset": prompt.asset_id,
            "kind": prompt.kind,
            "prompt": prompt.text,
            "prompt_hash": prompt.hash,
            "note": note,
            "model": model.name,
            "model_id": model.id,
            "backend": model.backend,
            "request": plan.to_dict(),
            "background": background,
            "quality": quality or model.quality,
            "slot": slot.to_dict(),
            "references": [{"path": _display(p), "sha256": _sha(p)} for p in prompt.references],
            "cost_usd": None if img.cost is None else round(img.cost, 5),
            "provider": img.info,
            "date": _now(),
        }
        path.with_suffix(".json").write_text(json.dumps(sidecar, indent=2, ensure_ascii=False) + "\n")
        paths.append(path)
    if errors:  # the images that did arrive are saved, so a retry pays only for the rest
        raise GameError(f"{len(errors)} request(s) failed, {len(paths)} of {n} candidates saved in "
                        f"{out_dir}: {errors[0]}")
    return paths


def spent(game: Game) -> tuple[float, int, int]:
    """USD spent on the game's candidates in work/art (deleted ones not counted):
    total, number of candidates, and how many of those have no known cost."""
    total, count, unknown = 0.0, 0, 0
    root = work_root() / "art" / game.id
    for p in [*root.glob("*/*.json"), *root.glob("*/_round*/*.json")]:  # archived rounds too
        cost = json.loads(p.read_text()).get("cost_usd")
        count += 1
        if cost is None:
            unknown += 1
        else:
            total += cost
    return total, count, unknown


def _display(p: Path) -> str:
    try:
        return p.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return str(p)


def post_spec(game: Game, asset_id: str, guide: StyleGuide) -> list | None:
    kind = game.assets.assets[asset_id].get("kind", "icon")
    return guide.kinds[kind].post if kind in guide.kinds else None


def postprocess(game: Game, asset_id: str, cand: Candidate, slot: Slot, guide: StyleGuide,
                out: Path) -> Path:
    """Run the kind's post-steps on a candidate and save it as out (suffix from convert)."""
    ctx = post.Context(slot, game)
    img = post.run(cand.path, post_spec(game, asset_id, guide), ctx)
    return post.save(img, ctx, out)


def preview_path(cand: Candidate) -> Path:
    return cand.path.parent / "_post" / cand.name


# ------------------------------------------------------------------ pick


def pick(game: Game, asset_id: str, name: str, slot: Slot, guide: StyleGuide | None = None) -> Path:
    """Post-process a candidate into assets/, point assets.yaml at it, record provenance."""
    guide = guide or load_style(game)
    cand = find_candidate(game, asset_id, name)
    reg = game.assets
    meta = reg.assets[asset_id]
    old = meta.get("file")
    folder = Path(old).parent.as_posix() if old else KIND_DIRS.get(meta.get("kind", "icon"), meta.get("kind", "other"))
    target = reg.assets_dir / folder / asset_id
    written = postprocess(game, asset_id, cand, slot, guide, target)
    rel = written.relative_to(reg.assets_dir).as_posix()
    set_asset_file(game.assets_file, asset_id, rel)
    shared = any(m.get("file") == old for a, m in reg.assets.items() if a != asset_id)
    if old and old != rel and not shared and (reg.assets_dir / old).exists():
        (reg.assets_dir / old).unlink()  # the old file stays in git history

    side = cand.sidecar
    record = {
        "file": rel,
        "prompt_hash": side.get("prompt_hash") or assemble(game, asset_id, guide).hash,
        "model": side.get("model", "manual"),
        "generated": side.get("date"),
        "picked": _now(),
        "candidate": cand.name,
    }
    if side.get("note"):
        record["note"] = side["note"]
    write_provenance(game, asset_id, record)
    return written


def set_asset_file(path: Path, asset_id: str, rel: str) -> None:
    """Set `file:` of one asset in assets.yaml, keeping comments and layout."""
    lines = path.read_text().splitlines(keepends=True)
    head = re.compile(rf"^(\s+){re.escape(asset_id)}:(.*)$")
    for i, line in enumerate(lines):
        m = head.match(line.rstrip("\n"))
        if not m:
            continue
        indent, rest = m.group(1), m.group(2)
        nl = "\n" if line.endswith("\n") else ""
        if rest.strip().startswith("{"):  # flow style: id: {kind: art, file: x, ...}
            if re.search(r"\bfile:\s*[^,}]*", rest):
                rest = re.sub(r"(\bfile:\s*)[^,}]*?(\s*[,}])", lambda mm: f"{mm.group(1)}{rel}{mm.group(2)}", rest, count=1)
            else:
                rest = re.sub(r"\{\s*", lambda mm: "{" + f"file: {rel}, ", rest, count=1)
            lines[i] = f"{indent}{asset_id}:{rest}{nl}"
        else:  # block style: look in the more-indented lines below
            child, file_line = None, None
            for j in range(i + 1, len(lines)):
                stripped = lines[j].strip()
                if not stripped or stripped.startswith("#"):
                    continue
                cur = len(lines[j]) - len(lines[j].lstrip())
                if cur <= len(indent):
                    break
                child = child or lines[j][:cur]
                if stripped.startswith("file:") and cur == len(child):
                    file_line = j
                    break
            if file_line is not None:
                lines[file_line] = f"{child}file: {rel}\n"
            else:
                lines.insert(i + 1, f"{child or indent + '  '}file: {rel}\n")
        break
    else:
        raise GameError(f"asset {asset_id!r} not found in {path}")
    text = "".join(lines)
    data = yaml.safe_load(text)
    if (data.get("assets") or {}).get(asset_id, {}).get("file") != rel:
        raise GameError(f"could not set file of {asset_id!r} in {path}; set it to {rel} by hand")
    path.write_text(text)


def provenance_path(game: Game) -> Path:
    return game.assets.assets_dir / PROVENANCE


def read_provenance(game: Game) -> dict:
    p = provenance_path(game)
    return (yaml.safe_load(p.read_text()) or {}) if p.exists() else {}


def write_provenance(game: Game, asset_id: str, record: dict) -> None:
    data = read_provenance(game)
    data[asset_id] = record
    header = ("# Written by `cardkit art pick`: how each generated asset was made.\n"
              "# prompt_hash is of the assembled prompt without the note; `cardkit info` lists\n"
              "# assets whose prompt (style, description, card fields) changed. Assets not listed are hand-made.\n")
    provenance_path(game).write_text(header + yaml.safe_dump(data, sort_keys=True, allow_unicode=True))


def stale_assets(game: Game, guide: StyleGuide | None = None) -> list[tuple[str, str]]:
    """Generated assets whose prompt or file changed since they were picked."""
    guide = guide or load_style(game)
    out = []
    for asset_id, rec in sorted(read_provenance(game).items()):
        if asset_id not in game.assets:
            out.append((asset_id, "no longer in assets.yaml"))
            continue
        if game.assets.assets[asset_id].get("file") != rec.get("file"):
            out.append((asset_id, "file replaced by hand since it was picked"))
        elif assemble(game, asset_id, guide).hash != rec.get("prompt_hash"):
            out.append((asset_id, "prompt changed (style, description or card fields) since it was generated"))
    return out
