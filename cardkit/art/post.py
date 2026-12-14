"""Post-steps run on a candidate at pick time (and for the contact sheet).

Declared per kind in style.md as `post:`, each a name or {name: {options}}:

    crop       {position: 0.5, x: 0.5}  cut to the slot's aspect; position is the
                                         vertical place of the cut (0 top, 1 bottom)
    resize     {limit: 2}               shrink to at most `limit` times the slot's
                                         pixels (headroom for a rulebook or box); never enlarges
    convert    {format: webp, quality: 90}   webp | png | jpg; default png
    trim       {fuzz: 12}               remove empty margins (transparent, or the corner colour)
    pad        {margin: 0.06}           pad with transparency to the slot's aspect
    recolour   {colour: "--ink", background: null}
                                         a one-colour dark glyph becomes `colour`; light
                                         pixels become transparent (or `background`).
                                         Colours: #hex, a theme.css variable (--ink), or
                                         "<selector> --var" when the variable has several values
    upscale    {scale: 4, model: realesrgan-x4plus}
                                         Real-ESRGAN, if realesrgan-ncnn-vulkan is on PATH

With no `post:` the steps are crop and resize. Each step is small and
deterministic: the same candidate always gives the same file.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageColor

from cardkit.art.slot import Slot
from cardkit.project import Game, GameError

DEFAULT_POST = ["crop", "resize"]
FORMATS = {"webp": "WEBP", "png": "PNG", "jpg": "JPEG"}


@dataclass
class Context:
    slot: Slot
    game: Game
    format: str = "png"
    quality: int = 90


def parse_steps(spec: list | None) -> list[tuple[str, dict]]:
    steps = []
    for item in spec or DEFAULT_POST:
        if isinstance(item, str):
            name, opts = item, {}
        elif isinstance(item, dict) and len(item) == 1:
            name, opts = next(iter(item.items()))
            opts = opts if isinstance(opts, dict) else {"value": opts}
        else:
            raise GameError(f"post-step must be a name or {{name: {{options}}}}, got {item!r}")
        if name not in STEPS:
            raise GameError(f"unknown post-step {name!r}; known: {', '.join(STEPS)}")
        allowed = OPTIONS[name]
        bad = set(opts) - allowed - {"value"}
        if bad:
            raise GameError(f"post-step {name}: unknown option(s) {sorted(bad)}; known: {sorted(allowed)}")
        if "value" in opts:  # {convert: webp} is short for {convert: {format: webp}}
            opts = {SHORT[name]: opts.pop("value"), **opts}
        steps.append((name, opts))
    return steps


def run(path: Path, spec: list | None, ctx: Context) -> Image.Image:
    img = Image.open(path)
    img.load()
    img = img.convert("RGBA") if img.mode in ("P", "LA", "RGBA", "PA") else img.convert("RGB")
    for name, opts in parse_steps(spec):
        img = STEPS[name](img, ctx, **opts)
    return img


def save(img: Image.Image, ctx: Context, path: Path) -> Path:
    path = path.with_suffix("." + ctx.format)
    path.parent.mkdir(parents=True, exist_ok=True)
    fmt = FORMATS[ctx.format]
    if fmt == "JPEG" and img.mode == "RGBA":
        img = img.convert("RGB")
    kwargs = {"quality": ctx.quality} if fmt in ("WEBP", "JPEG") else {"optimize": True}
    img.save(path, fmt, **kwargs)
    return path


# ------------------------------------------------------------------ steps


def crop(img, ctx, position=0.5, x=0.5):
    w, h = img.size
    a = ctx.slot.aspect
    if abs(w / h / a - 1) < 0.002:
        return img
    if w / h > a:  # too wide: cut the sides
        nw = round(h * a)
        left = round((w - nw) * float(x))
        return img.crop((left, 0, left + nw, h))
    nh = round(w / a)
    top = round((h - nh) * float(position))
    return img.crop((0, top, w, top + nh))


def resize(img, ctx, limit=2):
    w, h = img.size
    max_w, max_h = ctx.slot.width * float(limit), ctx.slot.height * float(limit)
    k = min(max_w / w, max_h / h)
    if k >= 1:
        return img
    if abs(w / h / ctx.slot.aspect - 1) < 0.01:  # already cropped: hit the slot's pixels exactly
        return img.resize((round(max_w), round(max_h)), Image.LANCZOS)
    return img.resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)


def convert(img, ctx, format="png", quality=90):
    if format not in FORMATS:
        raise GameError(f"convert: format must be one of {sorted(FORMATS)}, got {format!r}")
    ctx.format, ctx.quality = format, int(quality)
    return img


def _content_box(img, fuzz):
    if img.mode == "RGBA" and img.getchannel("A").getextrema()[0] < 255:
        return img.getchannel("A").point(lambda v: 255 if v > fuzz else 0).getbbox()
    rgb = img.convert("RGB")
    bg = Image.new("RGB", rgb.size, rgb.getpixel((0, 0)))
    diff = ImageChops.difference(rgb, bg).convert("L")
    return diff.point(lambda v: 255 if v > fuzz else 0).getbbox()


def trim(img, ctx, fuzz=12):
    box = _content_box(img, int(fuzz))
    return img.crop(box) if box else img


def pad(img, ctx, margin=0.0):
    img = img.convert("RGBA")
    w, h = img.size
    m = round(max(w, h) * float(margin))
    w2, h2 = w + 2 * m, h + 2 * m
    a = ctx.slot.aspect
    if w2 / h2 > a:
        h2 = round(w2 / a)
    else:
        w2 = round(h2 * a)
    out = Image.new("RGBA", (w2, h2), (0, 0, 0, 0))
    out.paste(img, ((w2 - w) // 2, (h2 - h) // 2))
    return out


def recolour(img, ctx, colour="#000000", background=None):
    rgba = img.convert("RGBA")
    ink = theme_colour(ctx.game, colour)
    # Darkness times opacity is the glyph's coverage.
    lum = rgba.convert("L")
    coverage = ImageChops.multiply(ImageChops.invert(lum), rgba.getchannel("A"))
    lo, hi = coverage.getextrema()
    if hi > lo:  # stretch so the darkest ink is fully opaque
        coverage = coverage.point(lambda v: round(max(0, v - lo) * 255 / (hi - lo)))
    out = Image.new("RGBA", rgba.size, ink + (255,))
    out.putalpha(coverage)
    if background:
        bg = Image.new("RGBA", rgba.size, theme_colour(ctx.game, background) + (255,))
        bg.alpha_composite(out)
        return bg
    return out


def upscale(img, ctx, scale=4, model="realesrgan-x4plus"):
    exe = shutil.which("realesrgan-ncnn-vulkan")
    if not exe:
        raise GameError("upscale needs realesrgan-ncnn-vulkan on PATH "
                        "(https://github.com/xinntao/Real-ESRGAN-ncnn-vulkan/releases)")
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "in.png", Path(tmp) / "out.png"
        img.save(src)
        subprocess.run([exe, "-i", str(src), "-o", str(dst), "-s", str(int(scale)), "-n", str(model)],
                       check=True, capture_output=True)
        out = Image.open(dst)
        out.load()
    return out


STEPS = {"crop": crop, "resize": resize, "convert": convert, "trim": trim, "pad": pad,
         "recolour": recolour, "upscale": upscale}
OPTIONS = {"crop": {"position", "x"}, "resize": {"limit"}, "convert": {"format", "quality"},
           "trim": {"fuzz"}, "pad": {"margin"}, "recolour": {"colour", "background"},
           "upscale": {"scale", "model"}}
SHORT = {"crop": "position", "resize": "limit", "convert": "format", "trim": "fuzz", "pad": "margin",
         "recolour": "colour", "upscale": "scale"}


# ------------------------------------------------------------------ theme colours

_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_VAR = re.compile(r"(--[\w-]+)\s*:\s*([^;]+)")


def theme_variables(game: Game) -> dict[str, dict[str, str]]:
    """--name -> {selector: value} from the game's theme.css."""
    path = game.root / game.config.get("theme", "theme.css")
    out: dict[str, dict[str, str]] = {}
    if not path.exists():
        return out
    css = re.sub(r"/\*.*?\*/", "", path.read_text(), flags=re.DOTALL)
    for selector, body in _RULE.findall(css):
        for name, value in _VAR.findall(body):
            out.setdefault(name, {})[" ".join(selector.split())] = value.strip()
    return out


def theme_colour(game: Game, spec: str) -> tuple[int, int, int]:
    spec = str(spec).strip()
    m = re.fullmatch(r"(?:(.+?)\s+)?(?:var\()?(--[\w-]+)\)?", spec)
    if m:
        selector, name = m.group(1), m.group(2)
        values = theme_variables(game).get(name)
        if not values:
            raise GameError(f"colour {spec!r}: theme.css has no {name}")
        if selector:
            if selector not in values:
                raise GameError(f"colour {spec!r}: {name} is set in {sorted(values)}, not in {selector!r}")
            value = values[selector]
        elif len(set(values.values())) == 1:
            value = next(iter(values.values()))
        else:
            options = ", ".join(f'"{s} {name}"' for s in values)
            raise GameError(f"colour {spec!r}: {name} has several values; name one: {options}")
    else:
        value = spec
    try:
        return ImageColor.getrgb(value)[:3]
    except ValueError as e:
        raise GameError(f"colour {spec!r}: {value!r} is not a colour") from e
