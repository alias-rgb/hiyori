"""Draw the app/tray icon (a glossy pastel heart with a sparkle) at several sizes."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "app" / "assets"
OUT.mkdir(parents=True, exist_ok=True)

S = 1024  # draw big, then downsample for smooth edges


def heart_mask(size: int) -> Image.Image:
    m = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(m)
    r = size * 0.24
    cx1, cx2, cy = size * 0.33, size * 0.67, size * 0.38
    d.ellipse([cx1 - r, cy - r, cx1 + r, cy + r], fill=255)
    d.ellipse([cx2 - r, cy - r, cx2 + r, cy + r], fill=255)
    d.polygon([(size * 0.105, size * 0.45), (size * 0.895, size * 0.45), (size * 0.5, size * 0.9)], fill=255)
    return m.filter(ImageFilter.GaussianBlur(size * 0.004))


def gradient(size: int, c1, c2) -> Image.Image:
    g = Image.new("RGBA", (size, size))
    px = g.load()
    for y in range(size):
        for x in range(size):
            t = (x + y) / (2 * size)
            px[x, y] = tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3)) + (255,)
    return g


def make() -> Image.Image:
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    # soft shadow
    shadow = heart_mask(S).filter(ImageFilter.GaussianBlur(S * 0.03))
    sh = Image.new("RGBA", (S, S), (180, 60, 130, 0))
    sh.putalpha(shadow.point(lambda v: int(v * 0.45)))
    img.alpha_composite(sh, (0, int(S * 0.02)))
    # heart body with gradient
    mask = heart_mask(S)
    body = gradient(S, (255, 150, 200), (185, 140, 255))
    img.paste(body, (0, 0), mask)
    # white rim
    rim = mask.filter(ImageFilter.MaxFilter(9))
    edge = Image.eval(rim, lambda v: v) .point(lambda v: v)
    d = ImageDraw.Draw(img)
    # glossy highlight
    hl = Image.new("L", (S, S), 0)
    ImageDraw.Draw(hl).ellipse([S * 0.2, S * 0.2, S * 0.42, S * 0.36], fill=200)
    hl = hl.filter(ImageFilter.GaussianBlur(S * 0.02))
    white = Image.new("RGBA", (S, S), (255, 255, 255, 255))
    white.putalpha(hl)
    img.alpha_composite(white)
    # sparkle
    cx, cy, R, r = S * 0.76, S * 0.2, S * 0.12, S * 0.03
    pts = [(cx, cy - R), (cx + r, cy - r), (cx + R, cy), (cx + r, cy + r), (cx, cy + R), (cx - r, cy + r), (cx - R, cy), (cx - r, cy - r)]
    d.polygon(pts, fill=(255, 236, 140, 255), outline=(255, 190, 40, 255))
    del edge
    return img


icon = make()
icon.resize((256, 256), Image.LANCZOS).save(OUT / "icon.png")
icon.resize((32, 32), Image.LANCZOS).save(OUT / "tray.png")
icon.resize((64, 64), Image.LANCZOS).save(OUT / "tray@2x.png")
icon.resize((256, 256), Image.LANCZOS).save(OUT / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("icons written to", OUT)
