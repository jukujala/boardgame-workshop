"""Print-ready PDFs: one image per page, as PDF/X-1a:2001 in Fogra39L CMYK.

PDF/X-1a is what European card printers ask for: PDF 1.3, CMYK only, no
transparency, the cut marked as TrimBox and the printing condition declared.
Text is part of the images, so there are no fonts to embed.

The profile in cardkit/icc/ is FOGRA39L_coated.icc from CTAN's colorprofiles
package; its copyright tag reads "free of known copyright restrictions".
"""

from __future__ import annotations

import zlib
from datetime import datetime, timezone
from pathlib import Path

import pikepdf
from PIL import Image, ImageChops, ImageCms
from pikepdf import Array, Dictionary, Name, String

PROFILE = Path(__file__).parent / "icc" / "FOGRA39L_coated.icc"
# The profile's own black is 317% ink, too much for large areas such as a card
# border, so pure black becomes the printer's rich black. C70 M50 Y30 K100 is
# printenbind.nl's advice; other printers pass their own (in %).
RICH_BLACK = (70, 50, 30, 100)
# Near-blacks (anti-aliased text edges) blend from the rich black at 0 to the
# profile's own colour at this brightest channel, so no edge pixel jumps to the
# profile's 317%.
NEAR_BLACK = 96


def ink(percent: tuple[float, float, float, float]) -> tuple[int, ...]:
    """CMYK in % as 8-bit values."""
    return tuple(round(v * 2.55) for v in percent)


BLACK = ink(RICH_BLACK)
PT_PER_MM = 72 / 25.4


def to_cmyk(img: Image.Image, black: tuple[int, ...] = BLACK) -> Image.Image:
    """sRGB to Fogra39L CMYK; pure black becomes `black` (8-bit CMYK), and
    near-blacks a blend of it and their own conversion (NEAR_BLACK)."""
    rgb = img.convert("RGB")
    cmyk = ImageCms.profileToProfile(
        rgb,
        ImageCms.createProfile("sRGB"),
        str(PROFILE),
        renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC,
        outputMode="CMYK",
        flags=ImageCms.Flags.BLACKPOINTCOMPENSATION,
    )
    r, g, b = rgb.split()
    brightest = ImageChops.lighter(ImageChops.lighter(r, g), b)
    weight = brightest.point(lambda v: round(255 * max(0.0, 1 - v / NEAR_BLACK)))
    return Image.composite(Image.new("CMYK", cmyk.size, black), cmyk, weight)


def _predict(img: Image.Image) -> Image.Image:
    """Each pixel minus its left neighbour (PDF's TIFF predictor): lossless, packs smaller."""
    left = Image.new(img.mode, img.size)
    left.paste(img, (1, 0))
    return ImageChops.subtract_modulo(img, left)


def write_pdfx(
    path: Path,
    images: list[Path],
    size_mm: tuple[float, float],
    bleed_mm: float,
    title: str,
    black: tuple[int, ...] = BLACK,
) -> None:
    """One page of size_mm (bleed included) per image, filled by the image."""
    w, h = (v * PT_PER_MM for v in size_mm)
    b = bleed_mm * PT_PER_MM
    pdf = pikepdf.new()
    xobjects: dict[Path, pikepdf.Object] = {}  # copies of a card share one image
    for src in images:
        if src not in xobjects:
            with Image.open(src) as img:
                cmyk = to_cmyk(img, black)
            xobjects[src] = pdf.make_indirect(
                pikepdf.Stream(
                    pdf,
                    zlib.compress(_predict(cmyk).tobytes(), 9),
                    Type=Name.XObject,
                    Subtype=Name.Image,
                    Width=cmyk.width,
                    Height=cmyk.height,
                    ColorSpace=Name.DeviceCMYK,
                    BitsPerComponent=8,
                    Filter=Name.FlateDecode,
                    DecodeParms=Dictionary(Predictor=2, Colors=4, BitsPerComponent=8, Columns=cmyk.width),
                )
            )
        page = pdf.add_blank_page(page_size=(w, h))
        page.obj.BleedBox = Array([0, 0, w, h])
        page.obj.TrimBox = Array([b, b, w - b, h - b])
        page.obj.Resources = Dictionary(XObject=Dictionary(Card=xobjects[src]))
        page.obj.Contents = pdf.make_stream(f"q {w:.4f} 0 0 {h:.4f} 0 0 cm /Card Do Q".encode())

    profile = pikepdf.Stream(pdf, PROFILE.read_bytes(), N=4, Alternate=Name.DeviceCMYK)
    pdf.Root.OutputIntents = Array([
        Dictionary(
            Type=Name.OutputIntent,
            S=Name.GTS_PDFX,
            OutputConditionIdentifier=String("FOGRA39"),
            OutputCondition=String("Offset printing, ISO 12647-2:2004, paper type 1 or 2 (coated), 115 g/m2"),
            RegistryName=String("http://www.color.org"),
            Info=String("FOGRA39L Coated"),
            DestOutputProfile=pdf.make_indirect(profile),
        )
    ])
    now = datetime.now(timezone.utc).strftime("D:%Y%m%d%H%M%SZ")
    for key, value in {
        "/Title": title,
        "/Creator": "cardkit",
        "/Producer": "cardkit (pikepdf)",
        "/CreationDate": now,
        "/ModDate": now,
        "/GTS_PDFXVersion": "PDF/X-1:2001",
        "/GTS_PDFXConformance": "PDF/X-1a:2001",
    }.items():
        pdf.docinfo[key] = value
    pdf.docinfo["/Trapped"] = Name("/False")
    pdf.save(path, force_version="1.3", object_stream_mode=pikepdf.ObjectStreamMode.disable)
