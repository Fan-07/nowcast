"""Draws Nowcast's icon, a blue pixel water droplet, at every size the apps need.

Run from the repo root: uv run --with pillow python tools/make_icons.py
"""

import math
from pathlib import Path

from PIL import Image, ImageDraw

BLUE, LIGHT, DEEP, SHINE = "#4aa8ff", "#a8d6ff", "#1f6fd1", "#ffffff"
GRID = 26  # pixels from the tip of the drop to its bottom: fine enough to look smooth
GAP = 0.12  # space between pixels, as a share of one; small, so the pixels sit close
TOP, BOTTOM, WIDE = 0.03, 0.97, 0.56
SUPER = 4  # drawn this much bigger, then shrunk, so edges stay sharp but not jagged


def inside(u: float, v: float) -> bool:
    """The classic drop curve: a point at the top swelling into a round bottom."""
    y = (v - TOP) / (BOTTOM - TOP) * 2 - 1
    if not -1 <= y <= 1:
        return False
    t = math.acos(-y)
    return abs(u - 0.5) <= WIDE * math.sin(t) * math.sin(t / 2) ** 1.6


def colour(u: float, v: float, step: float) -> str:
    if (u - 0.37) ** 2 / 0.8 + (v - 0.6) ** 2 <= 0.035**2:
        return SHINE
    if (u - 0.38) ** 2 / 0.7 + (v - 0.63) ** 2 <= 0.085**2:
        return LIGHT
    if not inside(u + 2 * step, v + 2 * step):  # the lower right rim, turned from the light
        return DEEP
    return BLUE


def cells(fill: str | None = None):
    """(column, row, colour) of every pixel of the drop, on a GRID x GRID board."""
    for row in range(GRID):
        for col in range(GRID):
            u, v = (col + 0.5) / GRID, (row + 0.5) / GRID
            if inside(u, v):
                yield col, row, fill or colour(u, v, 1 / GRID)


def draw(size: int, share: float, background: str | None = "#000000", fill: str | None = None):
    """The drop filling `share` of a size x size square."""
    if size * share < 100:  # too small to see the pixels: shrink a big one so the shape stays clean
        return draw(512, share, background, fill).resize((size, size), Image.LANCZOS)
    big = size * SUPER
    image = Image.new("RGBA", (big, big), background or (0, 0, 0, 0))
    pen = ImageDraw.Draw(image)
    board = big * share
    pitch = board / GRID
    left, top = (big - board) / 2, (big - board) / 2
    gap = pitch * GAP / 2
    for col, row, c in cells(fill):
        x, y = left + col * pitch, top + row * pitch
        pen.rounded_rectangle(
            (x + gap, y + gap, x + pitch - gap, y + pitch - gap), radius=pitch * 0.18, fill=c
        )
    return image.resize((size, size), Image.LANCZOS)


def svg() -> str:
    cell, gap = 512 * 0.8 / GRID, 512 * 0.8 / GRID * GAP / 2
    left = 512 * 0.1
    rects = "".join(
        f'<rect x="{left + col * cell + gap:.1f}" y="{left + row * cell + gap:.1f}" '
        f'width="{cell - 2 * gap:.1f}" height="{cell - 2 * gap:.1f}" rx="{cell * 0.18:.1f}" fill="{c}"/>'
        for col, row, c in cells()
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
        f'<rect width="512" height="512" fill="#000"/>{rects}</svg>\n'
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
        draw(round(24 * scale), 0.9, background=None, fill="#ffffff").save(
            res / f"drawable-{dpi}/ic_notification.png"
        )
    draw(288, 0.8, background=None).save(res / "drawable/splash.png")


if __name__ == "__main__":
    main()
