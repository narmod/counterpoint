"""App icons and favicon from the mascot (tools/mascot-source.png). Run: python tools/make_icons.py"""
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "tools" / "mascot-source.png"
STATIC = ROOT / "counterpoint" / "static"
OUT = STATIC / "icons"
PAPER = (246, 241, 231, 255)


def trimmed() -> Image.Image:
    im = Image.open(SRC).convert("RGBA")
    return im.crop(im.getbbox())


def on_paper(im: Image.Image, size: int, scale: float, rounded: bool = False) -> Image.Image:
    """The mascot centred on a paper square (opaque: iOS and Android masks)."""
    bg = Image.new("RGBA", (size, size), PAPER)
    m = im.resize((int(size * scale), int(size * scale)), Image.LANCZOS)
    bg.alpha_composite(m, ((size - m.width) // 2, (size - m.height) // 2))
    return bg


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    im = trimmed()
    im.resize((512, 512), Image.LANCZOS).save(STATIC / "mascot.png", optimize=True)
    im.resize((160, 160), Image.LANCZOS).save(STATIC / "mascot-160.png", optimize=True)
    for size in (192, 512):
        im.resize((size, size), Image.LANCZOS).save(OUT / f"icon-{size}.png", optimize=True)
    on_paper(im, 512, 0.78).save(OUT / "maskable-512.png", optimize=True)      # safe zone: 80 % circle
    on_paper(im, 180, 0.92).convert("RGB").save(OUT / "apple-touch-180.png", optimize=True)
    im.resize((32, 32), Image.LANCZOS).save(OUT / "favicon-32.png", optimize=True)
    im.save(STATIC / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
    print("icons written")


if __name__ == "__main__":
    main()
