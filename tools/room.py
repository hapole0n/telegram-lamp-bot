"""Draws the room of the virtual lamp: colours of the things by daylight, and how much light of the lamp reaches every pixel.

The page multiplies both pictures with the colour of the lamp. python tools/room.py"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "src" / "lampbot" / "web"
W, H = 260, 160
LAMP = (196, 58)


def room() -> tuple[Image.Image, np.ndarray]:
    im = Image.new("RGB", (W, H), (176, 158, 140))
    d = ImageDraw.Draw(im)
    r = lambda *b, c, o=None: d.rectangle(b, fill=c, outline=o)  # noqa: E731
    for x in range(0, W, 14):  # wallpaper
        d.line([(x, 0), (x, 112)], fill=(166, 148, 130))
    r(0, 112, W, 116, c=(110, 78, 52))
    r(0, 117, W, H, c=(150, 108, 72))
    for y in (124, 134, 146):
        d.line([(0, y), (W, y)], fill=(128, 90, 58))
    for x, y0, y1 in (
        (30, 117, 124),
        (96, 124, 134),
        (150, 117, 124),
        (210, 124, 134),
        (60, 134, 146),
        (176, 134, 146),
        (120, 146, 160),
    ):
        d.line([(x, y0), (x, y1)], fill=(128, 90, 58))
    # window with the town at night, it shines by itself
    glass = np.zeros((H, W), bool)
    r(22, 14, 92, 84, c=(232, 226, 214), o=(120, 100, 84))
    for x0, y0, x1, y1 in ((27, 19, 55, 47), (59, 19, 87, 47), (27, 51, 55, 79), (59, 51, 87, 79)):
        r(x0, y0, x1, y1, c=(16, 24, 60))
        glass[y0 : y1 + 1, x0 : x1 + 1] = True
    town = [
        (27, 68, 34),
        (35, 60, 44),
        (45, 70, 51),
        (52, 56, 55),
        (59, 56, 62),
        (63, 66, 72),
        (73, 58, 80),
        (81, 69, 87),
    ]
    for x0, y, x1 in town:
        r(x0, y, x1, 79, c=(10, 12, 30))
        for yy in range(y + 2, 78, 4):
            for xx in range(x0 + 1, x1, 3):
                if (xx * 7 + yy * 13) % 5 < 2:
                    d.point((xx, yy), fill=(250, 210, 110))
    d.ellipse([70, 24, 80, 34], fill=(236, 236, 214))
    d.ellipse([67, 23, 77, 33], fill=(16, 24, 60))
    for x, y in ((31, 23), (44, 29), (38, 40), (50, 22), (62, 40), (84, 42), (64, 22), (30, 54), (84, 53)):
        d.point((x, y), fill=(255, 255, 255))
    r(18, 85, 96, 88, c=(226, 218, 204), o=(120, 100, 84))
    window = np.asarray(im).copy()
    # plant on the sill
    r(26, 76, 36, 85, c=(196, 96, 58), o=(96, 44, 26))
    for x, y in ((31, 60), (26, 65), (36, 64), (23, 71), (39, 71)):
        d.line([(31, 76), (x, y)], fill=(40, 116, 60), width=2)
        d.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(58, 150, 78))
    # shelf with books
    r(108, 26, 168, 29, c=(110, 70, 42))
    r(108, 58, 168, 61, c=(110, 70, 42))
    books = [
        (200, 60, 50),
        (60, 90, 160),
        (230, 190, 80),
        (70, 140, 100),
        (150, 80, 150),
        (220, 220, 210),
        (40, 60, 90),
        (210, 120, 60),
    ]
    for y, start in ((26, 0), (58, 3)):
        x = 110
        for k in range(9):
            w, h = 4 + (k * 5 + start) % 3, 14 + (k * 7 + start * 3) % 9
            if x + w > 166:
                break
            r(x, y - h, x + w, y - 1, c=books[(k + start) % 8], o=(40, 30, 24))
            x += w + 1
    r(152, 47, 165, 57, c=(40, 44, 50), o=(16, 16, 20))  # a small radio
    d.ellipse([154, 49, 160, 55], fill=(90, 96, 104))
    # picture of a cebularz
    r(218, 20, 248, 46, c=(240, 236, 226), o=(70, 44, 24))
    d.ellipse([224, 24, 242, 42], fill=(222, 160, 70), outline=(150, 92, 34))
    for x, y in ((230, 30), (236, 31), (233, 36), (228, 34), (237, 37)):
        d.point((x, y), fill=(60, 40, 30))
    # carpet, armchair, cat
    d.ellipse([70, 132, 214, 156], fill=(150, 60, 66), outline=(108, 36, 44))
    d.ellipse([82, 135, 202, 153], outline=(224, 190, 140))
    r(104, 82, 164, 128, c=(58, 104, 118), o=(26, 52, 62))
    r(98, 98, 112, 134, c=(74, 126, 140), o=(26, 52, 62))
    r(156, 98, 170, 134, c=(74, 126, 140), o=(26, 52, 62))
    r(112, 110, 156, 130, c=(92, 148, 162), o=(26, 52, 62))
    r(102, 134, 107, 139, c=(60, 40, 26))
    r(161, 134, 166, 139, c=(60, 40, 26))
    d.ellipse([120, 98, 148, 112], fill=(230, 138, 60), outline=(120, 62, 20))  # the cat sleeps
    d.ellipse([140, 93, 153, 105], fill=(230, 138, 60), outline=(120, 62, 20))
    d.polygon([(142, 95), (144, 89), (147, 94)], fill=(230, 138, 60), outline=(120, 62, 20))
    d.polygon([(148, 94), (151, 89), (152, 96)], fill=(230, 138, 60), outline=(120, 62, 20))
    d.line([(144, 99), (146, 99)], fill=(60, 30, 10))
    d.line([(149, 99), (151, 99)], fill=(60, 30, 10))
    d.arc([112, 100, 130, 114], 90, 250, fill=(200, 110, 40), width=2)
    for x in (126, 131, 136):
        d.line([(x, 99), (x - 1, 104)], fill=(196, 104, 36))
    # floor lamp
    x, y = LAMP
    r(x - 1, y + 14, x + 1, 138, c=(60, 60, 66))
    d.ellipse([x - 13, 134, x + 13, 141], fill=(70, 70, 78), outline=(30, 30, 36))
    d.polygon(
        [(x - 10, y - 12), (x + 10, y - 12), (x + 19, y + 14), (x - 19, y + 14)],
        fill=(250, 244, 230),
        outline=(150, 140, 120),
    )
    d.line([(x + 7, y + 14), (x + 7, y + 24)], fill=(120, 110, 90))
    # table with a cup
    r(222, 100, 254, 103, c=(120, 76, 44), o=(60, 36, 20))
    r(226, 104, 228, 136, c=(96, 60, 34))
    r(248, 104, 250, 136, c=(96, 60, 34))
    r(232, 92, 240, 99, c=(236, 236, 240), o=(90, 90, 100))
    d.arc([239, 93, 244, 98], 270, 90, fill=(90, 90, 100))
    return im, glass & (np.asarray(im) == window).all(2)  # the plant in front of the glass does not shine


def light(glass: np.ndarray) -> np.ndarray:
    """Three maps from 0 to 255: light of the lamp, light that is always there, things that shine by themselves."""
    y, x = np.mgrid[0:H, 0:W].astype(float)
    lx, ly = LAMP
    dx, dy = x - lx, y - ly
    d = np.hypot(dx, dy * 1.05)
    glow = 1 / (1 + (d / 62) ** 2)
    edge = np.where(dy < 0, 10 + (-dy - 12) * 0.95, 19 + (dy - 14) * 1.05) - np.abs(dx)
    cone = np.clip(edge / 7 + 0.5, 0, 1) * ((dy < -12) | (dy > 14)) * 0.5 / (1 + (d / 88) ** 2)
    lamp = np.clip(0.62 * glow + cone, 0, 1)
    shade = (np.abs(dy - 1) <= 13) & (np.abs(dx) <= 10 + (dy + 12) * 9 / 26)
    lamp = np.where(shade, 1.0, lamp)
    lamp = np.where(glass, lamp * 0.10, lamp)
    always = np.where(glass, 1.0, 0.20 + 0.16 / (1 + (np.hypot(x - 57, y - 50) / 60) ** 2))
    return np.stack([lamp, always, shade * 1.0], 2)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    im, glass = room()
    im.save(OUT / "room.png", optimize=True)
    Image.fromarray(np.round(light(glass) * 255).astype(np.uint8)).save(OUT / "light.png", optimize=True)
    print("room.png", (OUT / "room.png").stat().st_size, "light.png", (OUT / "light.png").stat().st_size)


def lit(rgb, night=(70, 84, 130)) -> np.ndarray:
    """The room in the light of the lamp, the same sum as in the page. rgb from 0 to 255."""
    base = np.asarray(Image.open(OUT / "room.png").convert("RGB"), float) / 255
    maps = np.asarray(Image.open(OUT / "light.png").convert("RGB"), float) / 255
    glass = maps[..., 1:2] > 0.99
    ambient = np.where(glass, 1.0, maps[..., 1:2] * np.array(night) / 130)
    lamp = np.array(rgb, float) / 255
    out = base * (ambient + 1.25 * maps[..., :1] * lamp)
    out = np.where(maps[..., 2:3] > 0.5, np.maximum(out, base * (0.25 + 1.1 * lamp) + 0.10 * lamp), out)
    return (np.clip(out, 0, 1) * 255).round().astype(np.uint8)


if __name__ == "__main__":
    main()
