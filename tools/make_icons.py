"""Draws Nowcast's icon, a blue water drop made of soft dots, at every size the apps need.

Every size is drawn from the same dots at many times its size and then shrunk, so none is a
blown-up copy of a small one. Run from the repo root:
uv run --with pillow --with numpy python tools/make_icons.py
"""

import math
from pathlib import Path

import numpy as np
from PIL import Image

TOP_LIGHT, BOTTOM_DEEP = (150, 214, 255), (26, 104, 228)  # lit from the top left
ROWS = 32  # dots from tip to bottom: 0.1.2 had 23 chunky squares, 0.1.3 had none at all
CORE = 0.25  # how much of a dot is solid; the rest fades out, so no dot has a hard edge
REACH = 0.68  # a dot's radius where it has faded to nothing, in dot spacings: neighbours touch
FAINT = 0.3  # dots on the rim shrink with how much of them is inside; below this they're left out
GLINT = (-0.13, 0.12, 0.085, 0.13)  # the shine: centre from the middle, then its radii, in drops
BIG = 2048  # every picture is drawn at least this large before shrinking


def half_width(v):
    """The classic drop curve, a point at the top swelling into a round bottom: half its width at
    height v (0 the tip, 1 the bottom), both as a share of the drop's height."""
    t = np.arccos(np.clip(1 - 2 * np.asarray(v, float), -1, 1))
    return 0.56 * np.sin(t) * np.sin(t / 2) ** 1.6


def dots() -> list[tuple[float, float, float]]:
    """(x, y, radius) of every dot: x from the drop's middle, y from its tip, in drop heights."""
    step, out = 1 / ROWS, []
    sub = (np.arange(16) + 0.5) / 16 - 0.5
    for row in range(ROWS):
        y = (row + 0.5) * step
        for col in range(-ROWS, ROWS + 1):
            x = col * step
            inside = np.abs(x + sub * step)[None, :] <= half_width(y + sub * step)[:, None]
            if inside.mean() >= FAINT:
                out.append((x, y, REACH * step * math.sqrt(inside.mean())))
    return out


def fade(d):
    """How solid a dot is at d of its radius: 1 in the core, easing down to 0 at the rim."""
    t = np.clip((1 - d) / (1 - CORE), 0, 1)
    return t * t * (3 - 2 * t)


def draw(size: int, share: float, background=True, white: bool = False) -> Image.Image:
    """The drop filling `share` of a size x size square. White is the plain shape, for the status
    bar: Android shows it so small that dots would only blur it."""
    big = size * math.ceil(BIG / size)
    tall = big * share
    at = np.arange(big) + 0.5
    x, y = (at - big / 2) / tall, (at - big / 2) / tall + 0.5  # in drop heights
    if white:
        mask = (np.abs(x)[None, :] <= half_width(y)[:, None]) * ((y >= 0) & (y <= 1))[:, None]
    else:
        mask = np.zeros((big, big))
        for cx, cy, r in dots():
            col = slice(*np.searchsorted(x, (cx - r, cx + r)))
            row = slice(*np.searchsorted(y, (cy - r, cy + r)))
            one = fade(np.hypot(x[col][None, :] - cx, y[row][:, None] - cy) / r)
            mask[row, col] = np.maximum(mask[row, col], one)
    alpha = Image.fromarray(np.uint8(mask * 255 + 0.5)).resize((size, size), Image.LANCZOS)
    if white:
        colour = Image.new("RGB", (size, size), (255, 255, 255))
    else:
        at = (np.arange(size) + 0.5 - size / 2) / (size * share)
        x, y = at[None, :], at[:, None]
        deep = np.clip((x + y) / 1.4 + 0.5, 0, 1)[..., None]
        rgb = np.array(TOP_LIGHT) * (1 - deep) + np.array(BOTTOM_DEEP) * deep
        gx, gy, rx, ry = GLINT
        shine = 0.9 * fade(np.hypot((x - gx) / rx, (y - gy) / ry))[..., None]
        colour = Image.fromarray(np.uint8(rgb * (1 - shine) + 255 * shine + 0.5))
    if background:
        return Image.composite(colour, Image.new("RGB", (size, size)), alpha)
    colour.putalpha(alpha)
    return colour


def svg(share: float = 0.8) -> str:
    """The same drop as a vector, sharp at any size: soft dots cut out of one blue fill."""
    tall = 512 * share
    circles = "".join(
        f'<circle cx="{256 + x * tall:.1f}" cy="{256 + (y - 0.5) * tall:.1f}" r="{r * tall:.2f}"/>'
        for x, y, r in dots()
    )
    stops = "".join(
        f'<stop offset="{d:.3f}" stop-color="#fff" stop-opacity="{fade(d):.2f}"/>'
        for d in np.linspace(CORE, 1, 7)
    )
    shine = "".join(
        f'<stop offset="{d:.3f}" stop-color="#fff" stop-opacity="{0.9 * fade(d):.2f}"/>'
        for d in np.linspace(CORE, 1, 7)
    )
    light, deep = ("#%02x%02x%02x" % c for c in (TOP_LIGHT, BOTTOM_DEEP))
    gx, gy, rx, ry = (g * tall for g in GLINT)
    ends = [256 + side * 0.35 * tall for side in (-1, 1)]
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><defs>'
        f'<linearGradient id="b" gradientUnits="userSpaceOnUse" x1="{ends[0]:.1f}" y1="{ends[0]:.1f}" '
        f'x2="{ends[1]:.1f}" y2="{ends[1]:.1f}"><stop stop-color="{light}"/>'
        f'<stop offset="1" stop-color="{deep}"/></linearGradient>'
        f'<radialGradient id="d">{stops}</radialGradient><radialGradient id="s">{shine}</radialGradient>'
        f'<mask id="m" maskUnits="userSpaceOnUse" x="0" y="0" width="512" height="512">'
        f'<g fill="url(#d)">{circles}</g></mask></defs>'
        '<path d="M0 0h512v512H0z"/><g mask="url(#m)"><path d="M0 0h512v512H0z" fill="url(#b)"/>'
        f'<ellipse cx="{256 + gx:.1f}" cy="{256 + gy:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" fill="url(#s)"/>'
        "</g></svg>\n"
    )


def save(image: Image.Image, path: Path, **options):
    image.save(path, optimize=True, **options)


def main():
    web, desk, res = Path("frontend/icons"), Path("app/icons"), Path("android/app/src/main/res")
    (web / "icon.svg").write_text(svg())
    save(draw(192, 0.8), web / "icon-192.png")
    save(draw(512, 0.8), web / "icon-512.png")
    save(draw(512, 0.62), web / "maskable-512.png")  # Android crops the edges
    save(draw(180, 0.78), web / "apple-touch-icon.png")
    save(draw(32, 0.9), web / "icon-32.png")  # the browser tab: too small for the vector's dots
    for name, size in (("32x32", 32), ("128x128", 128), ("128x128@2x", 256), ("icon", 512)):
        save(draw(size, 0.86).convert("RGBA"), desk / f"{name}.png")
    sizes = (256, 128, 64, 48, 32, 16)
    first, *rest = (draw(size, 0.86).convert("RGBA") for size in sizes)
    first.save(desk / "icon.ico", sizes=[(s, s) for s in sizes], append_images=rest)
    for dpi, scale in (("mdpi", 1), ("hdpi", 1.5), ("xhdpi", 2), ("xxhdpi", 3), ("xxxhdpi", 4)):
        save(draw(round(48 * scale), 0.8), res / f"mipmap-{dpi}/ic_launcher.png")
        # adaptive icon: 108dp, of which only the middle 66dp is sure to show
        save(
            draw(round(108 * scale), 0.5, background=False),
            res / f"mipmap-{dpi}/ic_launcher_foreground.png",
        )
        save(
            draw(round(24 * scale), 0.9, background=False, white=True),
            res / f"drawable-{dpi}/ic_notification.png",
        )
    # The opening logo: 288dp, the size Android 12 and newer show it at (keeping the middle
    # circle), drawn for the sharpest screens so phones only ever shrink it.
    splash = draw(1152, 0.55, background=False)
    splash.save(res / "drawable-xxxhdpi/splash.webp", lossless=True, quality=100, method=6)


if __name__ == "__main__":
    main()
