"""Draws Nowcast's icon, a smooth blue water drop, at every size the apps need.

Every size is drawn from the curve itself (8x bigger, then shrunk), so none is a blown-up copy of
a small one. Run from the repo root: uv run --with pillow python tools/make_icons.py
"""

import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

TOP_LIGHT, BOTTOM_DEEP = (120, 196, 255), (22, 98, 214)  # lit from the top left
SUPER = 8


def outline(size: float, share: float) -> list[tuple[float, float]]:
    """The classic drop curve: a point at the top swelling into a round bottom."""
    tall = size * share
    wide = tall * 0.56
    top = (size - tall) / 2
    points = []
    for i in range(721):
        t = 2 * math.pi * i / 720
        x = math.sin(t) * math.sin(t / 2) ** 1.6
        y = -math.cos(t)
        points.append((size / 2 + x * wide, top + (y + 1) / 2 * tall))
    return points


def draw(size: int, share: float, background=(0, 0, 0, 255), white: bool = False) -> Image.Image:
    big = size * SUPER
    shape = Image.new("L", (big, big), 0)
    ImageDraw.Draw(shape).polygon(outline(big, share), fill=255)
    if white:
        fill = Image.new("RGBA", (big, big), (255, 255, 255, 255))
    else:
        # a diagonal fade from light to deep blue, then a soft glint on the lit side
        down = Image.linear_gradient("L").resize((big, big))
        ramp = ImageChops.add(
            down.point(lambda v: v // 2),
            down.transpose(Image.Transpose.ROTATE_90).point(lambda v: (255 - v) // 2),
        )
        fill = Image.composite(
            Image.new("RGB", (big, big), BOTTOM_DEEP), Image.new("RGB", (big, big), TOP_LIGHT), ramp
        ).convert("RGBA")
        glint = Image.new("L", (big, big), 0)
        tall, top = big * share, (big - big * share) / 2
        cx, cy, r = big * 0.5 - tall * 0.13, top + tall * 0.62, tall * 0.075
        ImageDraw.Draw(glint).ellipse(
            (cx - r * 0.75, cy - r * 1.3, cx + r * 0.75, cy + r * 1.3), fill=200
        )
        glint = glint.filter(ImageFilter.GaussianBlur(big * 0.004))
        fill = Image.composite(Image.new("RGBA", (big, big), (255, 255, 255, 255)), fill, glint)
    image = Image.new("RGBA", (big, big), background or (0, 0, 0, 0))
    image.paste(fill, (0, 0), shape)
    return image.resize((size, size), Image.LANCZOS)


def svg() -> str:
    d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in outline(512, 0.8)[::6]) + " Z"
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
        '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#78c4ff"/><stop offset="1" stop-color="#1662d6"/></linearGradient></defs>'
        f'<rect width="512" height="512" fill="#000"/><path d="{d}" fill="url(#g)"/>'
        '<ellipse cx="202" cy="315" rx="19" ry="32" fill="#fff" opacity=".8"/></svg>\n'
    )


def main():
    web, desk, res = Path("frontend/icons"), Path("app/icons"), Path("android/app/src/main/res")
    (web / "icon.svg").write_text(svg())
    draw(192, 0.8).save(web / "icon-192.png")
    draw(512, 0.8).save(web / "icon-512.png")
    draw(512, 0.62).save(web / "maskable-512.png")  # Android crops the edges
    draw(180, 0.78).save(web / "apple-touch-icon.png")
    for name, size in (("32x32", 32), ("128x128", 128), ("128x128@2x", 256), ("icon", 512)):
        draw(size, 0.86).save(desk / f"{name}.png")
    draw(256, 0.86).save(
        desk / "icon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    )
    for dpi, scale in (("mdpi", 1), ("hdpi", 1.5), ("xhdpi", 2), ("xxhdpi", 3), ("xxxhdpi", 4)):
        draw(round(48 * scale), 0.8).save(res / f"mipmap-{dpi}/ic_launcher.png")
        # adaptive icon: 108dp, of which only the middle 66dp is sure to show
        draw(round(108 * scale), 0.5, background=None).save(
            res / f"mipmap-{dpi}/ic_launcher_foreground.png"
        )
        draw(round(24 * scale), 0.9, background=None, white=True).save(
            res / f"drawable-{dpi}/ic_notification.png"
        )
    # the opening logo, 160dp: drawn for the sharpest screens so phones only ever shrink it
    draw(640, 0.9, background=None).save(res / "drawable-xxxhdpi/splash.png")


if __name__ == "__main__":
    main()
