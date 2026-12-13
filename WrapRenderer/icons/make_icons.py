"""Generate Wrap Renderer app icons (needs Pillow). Run: python make_icons.py"""
import math
from pathlib import Path
from PIL import Image, ImageDraw

OUT = Path(__file__).parent
SS = 8  # supersampling factor
CORAL, PEACH = (255, 106, 91), (255, 159, 107)
SIZES = [16, 20, 24, 32, 40, 48, 64, 256]


def glyph_strokes():
    """The three glyph paths in the 24x24 viewBox, as polylines."""
    arc = [(17 + 3 * math.sin(a), 10 - 3 * math.cos(a))
           for a in (math.pi * i / 24 for i in range(25))]  # (17,7) -> (20,10) -> (17,13)
    return [[(4, 7), (17, 7)] + arc[1:] + [(9, 13)],
            [(12, 10), (9, 13), (12, 16)],
            [(4, 17), (7, 17)]]


def draw_glyph(img, cx, cy, scale, width, color):
    """Stroke the glyph centred on (cx, cy); round caps/joins via circles."""
    d, r = ImageDraw.Draw(img), width * scale / 2
    for line in glyph_strokes():
        pts = [(cx + (x - 12) * scale, cy + (y - 12) * scale) for x, y in line]
        d.line(pts, fill=color, width=round(r * 2))
        for x, y in pts:
            d.ellipse([x - r, y - r, x + r, y + r], fill=color)


def tile(size, glyph_frac, stroke):
    """Rounded gradient tile with the white glyph; glyph_frac = glyph width / tile."""
    n = size * SS
    v = Image.linear_gradient("L").resize((n, n), Image.BILINEAR)
    t = Image.blend(v, v.transpose(Image.ROTATE_90), 0.5)  # 135deg gradient
    img = Image.composite(Image.new("RGB", (n, n), PEACH), Image.new("RGB", (n, n), CORAL), t).convert("RGBA")
    mask = Image.new("L", (n, n), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, n - 1, n - 1], radius=n * 8 / 26, fill=255)
    img.putalpha(mask)
    layer = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    draw_glyph(layer, n / 2, n / 2, glyph_frac * n / 24, stroke, (255, 255, 255, 255))
    return Image.alpha_composite(img, layer).resize((size, size), Image.LANCZOS)


def mark(size):
    # Large tray sizes keep the 15/26 proportions; small ones get a bigger, bolder glyph.
    return tile(size, 15 / 26, 2.1) if size >= 32 else tile(size, 0.70, 2.6)


def menubar(size):
    """Glyph only, black with alpha. It is wider than tall, so width sets the fit."""
    n, stroke = size * SS, 2.8
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    draw_glyph(img, n / 2, n / 2, 0.90 * n / (16 + stroke), stroke, (0, 0, 0, 255))
    return img.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    frames = {s: mark(s) for s in SIZES}
    frames[256].save(OUT / "wrap_renderer.ico", sizes=[(s, s) for s in SIZES],
                     append_images=[frames[s] for s in SIZES if s != 256])
    tile(64, 15 / 26, 2.1).save(OUT / "favicon-64.png")
    menubar(18).save(OUT / "menubar-template.png")
    menubar(36).save(OUT / "menubar-template@2x.png")
