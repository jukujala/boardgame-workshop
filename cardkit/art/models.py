"""Image model backends: prompt, reference images, slot and count in; images out.

The models are listed in models.yaml. API keys come from the environment, or
from a git-ignored .env at the repo root; they are never written anywhere.
The manual route needs no backend: drop image files into the candidates folder.
"""

from __future__ import annotations

import base64
import io
import math
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import requests
import yaml
from PIL import Image

from cardkit.art.slot import Slot
from cardkit.project import REPO_ROOT, GameError

MODELS_FILE = Path(__file__).with_name("models.yaml")
KEYS = {"openai": "OPENAI_API_KEY", "openrouter": "OPENROUTER_API_KEY"}
URLS = {
    "openai": "https://api.openai.com/v1/images/generations",
    "openai_edit": "https://api.openai.com/v1/images/edits",
    "openrouter": "https://openrouter.ai/api/v1/images",
}
TIMEOUT = 300
REF_MAX_EDGE = 2048  # reference images are downscaled to this before sending


@dataclass
class Model:
    name: str
    backend: str
    id: str
    sizing: str
    tiers: list[str]
    max_refs: int = 0
    n_max: int = 1
    transparent: bool = False
    aspects: list[str] = field(default_factory=list)
    max_ratio: float = 3.0
    min_pixels: int = 0
    max_pixels: int = 0
    max_edge: int = 0
    price: dict = field(default_factory=dict)  # USD per million tokens
    quality: str | None = None  # default when --quality is not given

    def plan(self, slot: Slot, final: bool = False) -> Plan:
        """The request size: the smallest tier whose image, cropped to the slot, covers it.

        final asks for one tier more, as headroom for the rulebook or a box cover.
        """
        plans = [self._plan(t, slot) for t in self.tiers]
        i = next((i for i, p in enumerate(plans) if p.covers), len(plans) - 1)
        if final:
            i = min(i + 1, len(plans) - 1)
        return plans[i]

    def _plan(self, tier: str, slot: Slot) -> Plan:
        area = tier_px(tier) ** 2
        if self.sizing == "custom":
            a = min(max(slot.aspect, 1 / self.max_ratio), self.max_ratio)
            w, h = math.sqrt(area * a), math.sqrt(area / a)
            if self.max_pixels and w * h > self.max_pixels:
                k = math.sqrt(self.max_pixels / (w * h))
                w, h = w * k, h * k
            if self.max_edge and max(w, h) > self.max_edge:
                k = self.max_edge / max(w, h)
                w, h = w * k, h * k
            if self.min_pixels and w * h < self.min_pixels:
                k = math.sqrt(self.min_pixels / (w * h))
                w, h = w * k, h * k
            # Edges in multiples of 16: round down to stay within the limits,
            # up if that would fall under the minimum.
            w16, h16 = _down16(w), _down16(h)
            if self.min_pixels and w16 * h16 < self.min_pixels:
                w16, h16 = _down16(w + 15.999), _down16(h + 15.999)
            while w16 / h16 > self.max_ratio:
                h16 += 16
            while h16 / w16 > self.max_ratio:
                w16 += 16
            return Plan(tier, f"{w16}x{h16}", None, (w16, h16), slot)
        # aspects: the supported ratio nearest the slot's
        ratio = min(self.aspects, key=lambda r: abs(math.log(_ratio(r) / slot.aspect)))
        a = _ratio(ratio)
        w, h = round(math.sqrt(area * a)), round(math.sqrt(area / a))
        return Plan(tier, None, ratio, (w, h), slot)


@dataclass
class Plan:
    tier: str
    size: str | None  # "WxH" for custom sizing
    aspect_ratio: str | None  # "21:9" for aspect sizing
    approx: tuple[int, int]  # expected pixels
    slot: Slot

    @property
    def cropped(self) -> tuple[int, int]:
        w, h = self.approx
        a = self.slot.aspect
        return (round(h * a), h) if w / h > a else (w, round(w / a))

    @property
    def covers(self) -> bool:
        cw, ch = self.cropped
        return cw >= self.slot.width and ch >= self.slot.height

    def describe(self) -> str:
        shape = self.size or f"{self.aspect_ratio} (~{self.approx[0]}x{self.approx[1]})"
        cw, ch = self.cropped
        note = "" if self.covers else f"; smaller than the slot {self.slot.width}x{self.slot.height}"
        return f"{self.tier} {shape}, {cw}x{ch} after crop to the slot{note}"

    def to_dict(self) -> dict:
        return {"tier": self.tier, "size": self.size, "aspect_ratio": self.aspect_ratio,
                "approx": list(self.approx), "cropped": list(self.cropped)}


def _ratio(r: str) -> float:
    a, b = r.split(":")
    return float(a) / float(b)


def _down16(x: float) -> int:
    return max(16, int(x // 16) * 16)


def tier_px(tier: str) -> int:
    t = tier.strip().upper()
    if not t.endswith("K"):
        raise GameError(f"resolution tier {tier!r} must look like 1K, 2K, 4K")
    return int(float(t[:-1]) * 1024)


def load_models() -> tuple[str, dict[str, Model]]:
    data = yaml.safe_load(MODELS_FILE.read_text())
    models = {name: Model(name=name, **conf) for name, conf in data["models"].items()}
    return data["default"], models


def get_model(name: str | None) -> Model:
    default, models = load_models()
    name = name or default
    if name not in models:
        raise GameError(f"unknown model {name!r}; known: {', '.join(models)} (cardkit/art/models.yaml)")
    return models[name]


# ------------------------------------------------------------------ API keys


def read_dotenv(path: Path) -> dict[str, str]:
    out = {}
    if not path.exists():
        return out
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.removeprefix("export ").split("=", 1)
        out[k.strip()] = v.strip().strip("'\"")
    return out


def api_key(backend: str) -> str:
    name = KEYS[backend]
    key = os.environ.get(name) or read_dotenv(REPO_ROOT / ".env").get(name)
    if not key:
        raise GameError(f"no {name}: set it in the environment, or in .env at the repo root (git-ignored)")
    return key


# ------------------------------------------------------------------ requests


@dataclass
class Generated:
    data: bytes
    ext: str
    info: dict = field(default_factory=dict)  # provider details
    cost: float | None = None  # USD for this image, None if the provider gave no way to tell


def data_url(path: Path) -> str:
    """A reference image as a PNG data URL, downscaled so requests stay small."""
    img = Image.open(path)
    img.load()
    if max(img.size) > REF_MAX_EDGE:
        img.thumbnail((REF_MAX_EDGE, REF_MAX_EDGE), Image.LANCZOS)
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _post(url: str, key: str, body: dict) -> dict:
    r = requests.post(url, json=body, headers={"Authorization": f"Bearer {key}"}, timeout=TIMEOUT)
    if r.status_code >= 400:
        try:
            msg = r.json().get("error", {}).get("message") or r.text
        except ValueError:
            msg = r.text
        raise GameError(f"{url}: HTTP {r.status_code}: {str(msg)[:500]}")
    return r.json()


def _image_bytes(item: dict) -> tuple[bytes, str]:
    if item.get("b64_json"):
        data = base64.b64decode(item["b64_json"])
    elif item.get("url"):
        r = requests.get(item["url"], timeout=TIMEOUT)
        r.raise_for_status()
        data = r.content
    else:
        raise GameError(f"response has no image: {sorted(item)}")
    fmt = (Image.open(io.BytesIO(data)).format or "PNG").lower()
    return data, {"jpeg": "jpg"}.get(fmt, fmt)


def generate(model: Model, prompt: str, refs: list[Path], plan: Plan, n: int,
             background: str | None = None, quality: str | None = None) -> tuple[list[Generated], list[str]]:
    """The images of the requests that succeeded, and the errors of those that failed."""
    if len(refs) > model.max_refs:
        raise GameError(f"{model.name} takes at most {model.max_refs} reference images, got {len(refs)}")
    if background == "transparent" and not model.transparent:
        raise GameError(f"{model.name} has no transparent background; pick another model")
    key = api_key(model.backend)
    images = [data_url(p) for p in refs]
    batches = []
    left = n
    while left > 0:
        batches.append(min(left, model.n_max))
        left -= batches[-1]
    call = _openai if model.backend == "openai" else _openrouter
    quality = quality or model.quality

    def one(count):
        try:
            return call(model, key, prompt, images, plan, count, background, quality), None
        except (GameError, requests.RequestException) as e:
            return [], str(e)

    with ThreadPoolExecutor(max_workers=min(4, len(batches))) as pool:
        results = list(pool.map(one, batches))
    return [g for batch, _ in results for g in batch], [e for _, e in results if e]


def _openai(model, key, prompt, images, plan, n, background, quality) -> list[Generated]:
    body = {"model": model.id, "prompt": prompt, "n": n, "size": plan.size, "output_format": "png"}
    if background:
        body["background"] = background
    if quality:
        body["quality"] = quality
    if images:
        body["images"] = [{"image_url": u} for u in images]
    resp = _post(URLS["openai_edit" if images else "openai"], key, body)
    info = {k: resp[k] for k in ("usage", "quality", "size") if k in resp}
    data = resp.get("data", [])
    cost = _token_cost(model, resp.get("usage"))
    each = cost / len(data) if cost is not None and data else None
    return [Generated(*_image_bytes(item), info=info, cost=each) for item in data]


def _token_cost(model: Model, usage: dict | None) -> float | None:
    """USD for one request from its token counts and the model's price."""
    if not usage or not model.price:
        return None
    inp = usage.get("input_tokens_details") or {}
    out = usage.get("output_tokens_details") or {}
    text_in = inp.get("text_tokens", usage.get("input_tokens", 0) - inp.get("image_tokens", 0))
    image_out = out.get("image_tokens", usage.get("output_tokens", 0))
    p = model.price
    return (text_in * p.get("text_in", 0) + inp.get("image_tokens", 0) * p.get("image_in", 0)
            + image_out * p.get("image_out", 0)) / 1e6


def _openrouter(model, key, prompt, images, plan, n, background, quality) -> list[Generated]:
    body = {"model": model.id, "prompt": prompt, "n": n, "resolution": plan.tier,
            "aspect_ratio": plan.aspect_ratio, "response_format": "b64_json"}
    if background:
        body["background"] = background
    if images:
        body["input_references"] = [{"type": "image_url", "image_url": {"url": u}} for u in images]
    resp = _post(URLS["openrouter"], key, body)
    info = {"usage": resp["usage"]} if "usage" in resp else {}
    data = resp.get("data", [])
    cost = (resp.get("usage") or {}).get("cost")
    each = cost / len(data) if cost is not None and data else None
    return [Generated(*_image_bytes(item), info=info, cost=each) for item in data]
