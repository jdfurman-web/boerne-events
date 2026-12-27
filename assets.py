"""Generate favicon, apple touch icon, and the default Open Graph image."""
from __future__ import annotations

import pathlib

from PIL import Image, ImageDraw, ImageFont

STATIC = pathlib.Path(__file__).parent / "static"

LIMESTONE = (244, 239, 230)
CREAM = (255, 250, 243)
INK = (42, 33, 24)
TERRACOTTA = (184, 84, 42)
CEDAR = (122, 78, 42)
SAGE = (92, 112, 78)


def _font(size, bold=False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        if pathlib.Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _mark(draw, cx, cy, scale=1.0):
    r = int(28 * scale)
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=TERRACOTTA)
    inner = int(18 * scale)
    draw.ellipse((cx - inner, cy - inner, cx + inner, cy + inner), fill=CREAM)
    draw.polygon(
        [
            (cx, cy - int(14 * scale)),
            (cx + int(12 * scale), cy + int(10 * scale)),
            (cx - int(12 * scale), cy + int(10 * scale)),
        ],
        fill=CEDAR,
    )


def make_icon(size: int) -> Image.Image:
    img = Image.new("RGB", (size, size), LIMESTONE)
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((4, 4, size - 5, size - 5), radius=size // 8, outline=CEDAR, width=max(2, size // 32))
    _mark(draw, size // 2, size // 2 + size // 18, scale=size / 72)
    return img


def make_og() -> Image.Image:
    img = Image.new("RGB", (1200, 630), LIMESTONE)
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, 0, 18, 630), fill=TERRACOTTA)
    draw.rectangle((0, 612, 1200, 630), fill=SAGE)
    _mark(draw, 110, 120, scale=1.6)
    draw.text((170, 78), "HILL COUNTRY BEAT", font=_font(28, bold=True), fill=CEDAR)
    draw.text((80, 220), "Hill Country Beat", font=_font(78, bold=True), fill=INK)
    draw.text((80, 330), "Live music, markets, and weekends", font=_font(36), fill=CEDAR)
    draw.text((80, 382), "across Boerne, Comfort, Gruene,", font=_font(36), fill=CEDAR)
    draw.text((80, 434), "Helotes, and North San Antonio.", font=_font(36), fill=CEDAR)
    draw.text((80, 530), "hillcountrybeat.com", font=_font(28, bold=True), fill=TERRACOTTA)
    return img


def ensure_assets():
    STATIC.mkdir(parents=True, exist_ok=True)
    og = STATIC / "og.png"
    fav = STATIC / "favicon.ico"
    apple = STATIC / "apple-touch-icon.png"
    if not og.exists():
        make_og().save(og, "PNG", optimize=True)
    if not apple.exists():
        make_icon(180).save(apple, "PNG", optimize=True)
    if not fav.exists():
        icon = make_icon(64)
        icon.save(fav, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
    return og, fav, apple


if __name__ == "__main__":
    ensure_assets()
    print("wrote", STATIC)
