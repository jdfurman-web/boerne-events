"""Ensure favicon, apple touch icon, and Open Graph image files exist."""
from __future__ import annotations

import pathlib

from PIL import Image

STATIC = pathlib.Path(__file__).parent / "static"

BRAND_ICON = STATIC / "icon-512.png"
OG_IMAGE = STATIC / "og-image.jpg"
APPLE_GREEN = (34, 68, 51)


def _save_png(image: Image.Image, path: pathlib.Path) -> None:
    image.save(path, "PNG", optimize=True)


def _icon_source() -> Image.Image | None:
    if BRAND_ICON.exists():
        return Image.open(BRAND_ICON).convert("RGBA")
    apple = STATIC / "apple-touch-icon.png"
    if apple.exists():
        return Image.open(apple).convert("RGBA")
    fav32 = STATIC / "favicon-32x32.png"
    if fav32.exists():
        return Image.open(fav32).convert("RGBA")
    return None


def _flatten_apple(image: Image.Image) -> Image.Image:
    rgba = image.convert("RGBA").resize((180, 180), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (180, 180), APPLE_GREEN)
    canvas.paste(rgba, mask=rgba.split()[-1])
    return canvas


def ensure_assets():
    STATIC.mkdir(parents=True, exist_ok=True)
    source = _icon_source()
    fav = STATIC / "favicon.ico"
    fav32 = STATIC / "favicon-32x32.png"
    apple = STATIC / "apple-touch-icon.png"
    icon96 = STATIC / "icon-96.png"
    og = OG_IMAGE if OG_IMAGE.exists() else STATIC / "og.jpg"

    if source is not None:
        if not apple.exists():
            _save_png(_flatten_apple(source), apple)
        if not fav32.exists():
            _save_png(source.resize((32, 32), Image.Resampling.LANCZOS), fav32)
        if not icon96.exists():
            _save_png(source.resize((96, 96), Image.Resampling.LANCZOS), icon96)
        if not BRAND_ICON.exists():
            _save_png(source.resize((512, 512), Image.Resampling.LANCZOS), BRAND_ICON)
        if not fav.exists():
            source.resize((48, 48), Image.Resampling.LANCZOS).save(
                fav, format="ICO", sizes=[(16, 16), (32, 32), (48, 48)]
            )
    return og, fav, apple


if __name__ == "__main__":
    ensure_assets()
    print("wrote", STATIC)
