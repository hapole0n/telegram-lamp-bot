"""Pictures of the readme. The answers in the chats and every colour of the rooms come from the programs themselves.

python tools/room.py && python tools/record.py && python tools/make_assets.py [banner demo stranger effects charts]
Needs ffmpeg with libwebp. With FILMS=folder the films are written there too, as mp4."""

from __future__ import annotations

import bisect
import json
import os
import subprocess
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools"), str(ROOT / "tools" / "style"), str(ROOT / "tests")]
import ostre  # noqa: E402
from measure import both_versions  # noqa: E402
from okna import BLACK, NAVY, SCOPE, WHITE, Box  # noqa: E402
from room import H, W, lit  # noqa: E402

from lampbot.lamp import MODES, Lamp, kelvin  # noqa: E402

OUT = ROOT / "docs" / "assets"
MINE, YOURS = (214, 240, 200), WHITE
FPS = 10
CHANNELS = ((255, 90, 90), (90, 240, 120), (110, 160, 255))


def film(name: str, frames: Iterable[np.ndarray]) -> None:
    """Animated WebP without loss: pixel art gets small this way, and slow fades leave no old blocks behind.

    The frames go to ffmpeg one by one, so a long film does not fill the memory."""
    frames = iter(frames)
    first = next(frames)
    size = f"{first.shape[1]}x{first.shape[0]}"
    command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", size, "-r", str(FPS)]
    command += ["-i", "-", "-c:v", "libwebp_anim", "-lossless", "1", "-pix_fmt", "bgra", "-loop", "0"]
    command += [str(OUT / f"{name}.webp")]
    if folder := os.environ.get("FILMS"):
        colours = "scale=in_range=pc:out_range=tv:out_color_matrix=bt709,format=yuv420p"
        command += ["-vf", colours, "-c:v", "libx264", "-crf", "16", "-colorspace", "bt709", "-movflags", "+faststart"]
        command += ["-map_metadata", "-1", str(Path(folder) / f"lampbot_{name}.mp4")]
    encoder = subprocess.Popen(command, stdin=subprocess.PIPE)
    encoder.stdin.write(first.tobytes())
    for frame in frames:
        encoder.stdin.write(frame.tobytes())
    encoder.stdin.close()
    if encoder.wait():
        raise SystemExit("ffmpeg failed")
    print(name, (OUT / f"{name}.webp").stat().st_size, flush=True)


def pixels(rgb, k: int, rows: slice = slice(None), step: int = 1) -> Image.Image:
    """The room in this light, every pixel of it k pixels wide. Colours rounded down to a step make smaller files."""
    return Image.fromarray((lit(rgb)[rows] // step * step).repeat(k, 0).repeat(k, 1))


def wrap(s: ostre.Ostry, text: str, width: int) -> list[str]:
    rows = []
    for line in text.split("\n"):
        row = ""
        for word in line.split(" "):
            if row and s.width(f"{row} {word}") > width:
                rows.append(row)
                row = word
            else:
                row = f"{row} {word}".strip()
        rows.append(row)
    return rows


def chat(s: ostre.Ostry, x: int, y: int, w: int, h: int, title: str, said, typing: str, caret: bool, status: str):
    """A window with the conversation. said: pairs of who and text, the newest one at the bottom."""
    c = s.window(x, y, w, h, title, "mail", status=[status])
    entry = Box(c.x + 2, c.b - 22, c.w - 4, 20)
    s.sunken(entry)
    s.text(entry.x + 5, entry.y + 3, typing + ("|" if caret else ""))
    b = Box(c.x + 2, c.y + 2, c.w - 4, entry.y - c.y - 6)
    s.sunken(b, (178, 200, 212))
    low = b.b - 6
    for who, text in reversed(said):
        rows = wrap(s, text, b.w - 50)
        width, height = max(s.width(r) for r in rows) + 14, 14 * len(rows) + 4
        if low - height < b.y + 3:
            break
        left = b.r - width - 6 if who == "person" else b.x + 6
        s.rect(Box(left, low - height, width, height), BLACK)
        s.rect(Box(left + 1, low - height + 1, width - 2, height - 2), MINE if who == "person" else YOURS)
        for i, row in enumerate(rows):
            s.text(left + 7, low - height + 2 + 14 * i, row)
        low -= height + (4 if who == "bot" else 8)


class Session:
    """docs/session.json: what the running program said and which light it sent to the page."""

    def __init__(self) -> None:
        data = json.loads((ROOT / "docs" / "session.json").read_text(encoding="utf-8"))
        self.seconds, self.chat, self.light = data["seconds"], data["chat"], data["light"]
        self.times = [x[0] for x in self.light]

    def said(self, t: float) -> list[tuple[str, str]]:
        return [(who, text) for at, who, text in self.chat if at <= t]

    def typing(self, t: float) -> str:
        for at, who, text in self.chat:
            if who == "person" and 0 < at - t < 0.9:
                return text[: int(len(text) * (1 - (at - t) / 0.9)) + 1]
        return ""

    def at(self, t: float) -> tuple[list[int], str]:
        _, rgb, text = self.light[max(bisect.bisect_right(self.times, t) - 1, 0)]
        return rgb, text


def banner() -> Iterator[np.ndarray]:
    session = Session()
    base = ostre.Ostry(840, 280)
    status = ["lampbot 1.0.0", "Python, no libraries"]
    c = base.window(10, 10, 292, 236, "telegram-lamp-bot", "lamp", menu=["File", "View", "Help"], status=status)
    base.text(c.x + 10, c.y + 4, "Lamp Bot", "h1", NAVY)
    base.lines(c.x + 11, c.y + 50, ["Write to a lamp in Telegram,", "in English or in Polish."], "lead", step=19)
    for i, (icon, text) in enumerate(
        [
            ("mail", "party for 10 minutes, off at 23:15"),
            ("lock", "a stranger gets one answer, no light"),
            ("lamp", "WLED, REST or a lamp in the browser"),
        ]
    ):
        y = c.b - 62 + i * 20
        base.icon(icon, c.x + 11, y, 16)
        base.text(c.x + 34, y + 2, text)
    for k in range(round(0.6 * FPS), round(21.2 * FPS)):
        t = k / FPS
        rgb, state = session.at(t)
        s = base.copy()
        chat(s, 310, 20, 246, 220, "lamp bot", session.said(t), session.typing(t), k // 5 % 2 == 0, "private chat")
        c = s.window(562, 34, W + 12, H + 48, "room.exe", "lamp", status=[state])
        s.foto(Box(c.x + 2, c.y + 1, W, H), pixels(rgb, 2))
        s.taskbar([("lamp", "telegram-lamp-bot"), ("mail", "lamp bot"), ("lamp", "room.exe")], "23:14", active=2)
        yield s.gotowa()


def demo() -> Iterator[np.ndarray]:
    """The whole recorded session: chat, room, and the light as the page received it."""
    session = Session()
    past = [session.at(k / FPS)[0] for k in range(round(session.seconds * FPS))]
    for k in range(len(past)):
        t = k / FPS
        rgb, state = session.at(t)
        s = ostre.Ostry(840, 500)
        note = f"second {t:4.1f} of {session.seconds}"
        chat(s, 8, 8, 280, 456, "lamp bot", session.said(t), session.typing(t), k // 5 % 2 == 0, note)
        c = s.window(294, 8, 2 * W + 12, 2 * H + 48, "room.exe", "lamp", status=[state])
        s.foto(Box(c.x + 2, c.y + 1, 2 * W, 2 * H), pixels(rgb, 4))
        c = s.window(294, 380, 2 * W + 12, 84, "light: red, green, blue", "scope", active=False)
        b = Box(c.x + 2, c.y + 1, c.w - 4, c.h - 3)
        s.rect(b, SCOPE)
        for i, colour in enumerate(CHANNELS):
            line = [
                (b.x + 2 + round(j * (b.w - 5) / len(past)), b.b - 4 - round(x[i] / 255 * (b.h - 8)))
                for j, x in enumerate(past[: k + 1])
            ]
            if len(line) > 1:
                s.d.line(line, fill=colour)
        s.taskbar([("mail", "lamp bot"), ("lamp", "room.exe"), ("scope", "light")], "23:14", active=1)
        yield s.gotowa()


def stranger() -> Iterator[np.ndarray]:
    """The same orders of a stranger, sent to the bot of June and to this one. Both programs run."""
    script = [(1.0, "/on"), (3.2, "/color #ff0000"), (5.6, "/api"), (8.4, "/off")]
    rows = both_versions([text for _, text in script])
    seconds = 11.0
    for k in range(round(seconds * FPS)):
        t = k / FPS
        done = sum(at <= t for at, _ in script)
        typing = next((x[: int(len(x) * (1 - (at - t) / 0.9)) + 1] for at, x in script if 0 < at - t < 0.9), "")
        s = ostre.Ostry(840, 452)
        titles = ("June 2026, after installation", "lampbot 1.0.0, after installation")
        for i, title in enumerate(titles):
            x = 8 + i * 415
            said = []
            for (_, text), row in zip(script[:done], rows, strict=False):
                said.append(("person", text))
                if row[i][0]:
                    said.append(("bot", row[i][0]))
            light = rows[done - 1][i][1] if done else (0, 0, 0)
            c = s.window(x, 8, 2 * 199 + 12, 180 + 44, title, "lamp", status=["on" if any(light) else "off"])
            b = Box(c.x + 2, c.y + 1, c.w - 4, c.h - 3)
            s.foto(b, ostre.kadr(pixels(light, 4), b.w, b.h, 0.6, 0.42))
            note = "a chat that nobody allowed"
            chat(s, x, 236, 2 * 199 + 12, 208, "stranger", said, typing, k // 5 % 2 == 0, note)
        yield s.gotowa()


def effects() -> Iterator[np.ndarray]:
    """All effects at once. Sunset and sunrise take eight seconds here instead of half an hour."""
    n, h = 80, 128
    lamps = {}
    for m in MODES:
        until = 8.0 if m.startswith("sun") else None
        lamps[m] = Lamp(on=True, brightness=100, rgb=kelvin(2700), mode=m, since=0.0, until=until)
    for k in range(n):
        s = ostre.Ostry(3 * (W + 18) + 6, 2 * (h + 38) + 8)
        for i, (name, lamp) in enumerate(lamps.items()):
            c = s.window(6 + i % 3 * (W + 18), 6 + i // 3 * (h + 38), W + 12, h + 30, name, "lamp")
            s.foto(Box(c.x + 2, c.y + 1, W, h), pixels(lamp.light(k / FPS), 2, slice(6, 6 + h), 6))
        yield s.gotowa()


def charts() -> None:
    import wykres
    from wykres import plt

    # light of every effect over time
    fig, rows = plt.subplots(7, 1, figsize=(8.2, 3.9), height_ratios=[1, 1, 1, 1, 0.9, 1, 1], layout="none")
    fig.subplots_adjust(left=0.1, right=0.97, top=0.98, bottom=0.12, hspace=0.18)
    rows[4].axis("off")  # room for the scale in seconds
    axes = [*rows[:4], *rows[5:]]
    for ax, mode in zip(axes, MODES, strict=True):
        long = 1800 if mode.startswith("sun") else 20
        lamp = Lamp(on=True, brightness=100, rgb=kelvin(2700), mode=mode, until=long if long > 60 else None)
        strip = np.array([[lamp.light(t) for t in np.linspace(0, long * 0.9999, 800)]], np.uint8)
        minutes = long > 60
        ax.imshow(strip, aspect="auto", extent=(0, 30 if minutes else long, 0, 1), interpolation="nearest")
        ax.set_yticks([])
        ax.grid(False)
        ax.set_ylabel(mode, rotation=0, ha="right", va="center")
        if mode not in ("breathe", "sunrise"):
            ax.set_xticks([])
        else:
            ax.set_xlabel("minutes" if minutes else "seconds", labelpad=1)
    note = ["computed by lampbot/lamp.py", "brightness 100%, colour of 2700 K"]
    print("effects", wykres.okno(fig, OUT / "light.png", "the light of every effect", "glow", note))
    # delays
    result = json.loads((ROOT / "results.json").read_text(encoding="utf-8"))["delay"]
    times = np.sort(result["all_light_ms"])
    fig, ax = plt.subplots(figsize=(8.2, 3.0), layout="tight")
    ax.step(times, 100 * np.arange(1, len(times) + 1) / len(times), where="post", color="#000080", lw=1.8)
    ax.axvline(np.median(times), color="#d02020", lw=1.2)
    ax.text(np.median(times) * 1.08, 6, f"half of them within {result['light_median_ms']} ms", color="#d02020")
    ax.set_xscale("log")
    ax.set_xticks([0.3, 1, 3, 10, 30, 100], ["0.3", "1", "3", "10", "30", "100"])
    ax.set_xlim(0.2, 1.3 * times[-1])
    ax.minorticks_off()
    ax.set_ylim(0, 102)
    ax.set_xlabel("milliseconds from the message on the server to the changed lamp")
    ax.set_ylabel("orders, %")
    note = [f"{result['orders']} orders", "stand-in for Telegram on the same computer"]
    print("delay", wykres.okno(fig, OUT / "delay.png", "from the message to the light", "chart", note))


FILMS = {"banner": banner, "demo": demo, "stranger": stranger, "effects": effects}

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name in sys.argv[1:] or (*FILMS, "charts"):
        if name in FILMS:
            film(name, FILMS[name]())
        else:
            charts()
