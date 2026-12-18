"""Draw the PNG app icons (same design as static/icon.svg). Run: python tools/make_icons.py"""
from pathlib import Path
from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "counterpoint" / "static" / "icons"
PAPER, BLUE, OCHRE = "#f6f1e7", "#2f4b7c", "#b5651d"


def draw(size, corner=True, inset=1.0, opaque=False):
    s = 4  # supersampling
    W = 512 * s
    img = Image.new("RGBA", (W, W), PAPER if opaque or not corner else (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if corner:
        d.rounded_rectangle([0, 0, W - 1, W - 1], radius=96 * s, fill=PAPER)
    off = (1 - inset) * 256

    def R(x, y, w, h, r, fill):
        k = s * inset
        x0, y0 = (off + x * inset) * s, (off + y * inset) * s
        d.rounded_rectangle([x0, y0, x0 + w * k, y0 + h * k], radius=r * k, fill=fill)

    R(96, 120, 140, 272, 10, BLUE)
    R(276, 120, 140, 272, 10, OCHRE)
    for x in (118, 298):
        R(x, 150, 96, 14, 7, PAPER); R(x, 182, 72, 10, 5, PAPER)
        R(x, 206, 96, 10, 5, PAPER); R(x, 230, 84, 10, 5, PAPER)
    return img.resize((size, size), Image.LANCZOS)


OUT.mkdir(exist_ok=True)
draw(192).save(OUT / "icon-192.png")
draw(512).save(OUT / "icon-512.png")
draw(512, corner=False, inset=0.8, opaque=True).save(OUT / "maskable-512.png")
draw(180, corner=False, opaque=True).convert("RGB").save(OUT / "apple-touch-180.png")
print("ok")
