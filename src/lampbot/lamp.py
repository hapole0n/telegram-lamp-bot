"""The lamp itself: state, fades and effects as functions of time. No clock inside, the time is always a parameter."""

from __future__ import annotations

import colorsys
import math
from dataclasses import dataclass, field, replace

RGB = tuple[int, int, int]
WARM: RGB = (255, 179, 71)
MODES = ("party", "fire", "rainbow", "breathe", "sunset", "sunrise")


def nearest(x: float) -> int:
    """Whole number, halves go up as in Math.round of JavaScript. round() of Python takes the even neighbour."""
    return math.floor(x + 0.5)


def kelvin(temperature: float) -> RGB:
    """Colour of a hot body, approximation of T. Helland, good between 1000 and 12000 K."""
    t = min(max(temperature, 1000), 12000) / 100
    red = 255 if t <= 66 else 329.7 * (t - 60) ** -0.1332
    green = 99.47 * math.log(t) - 161.1 if t <= 66 else 288.1 * (t - 60) ** -0.0755
    blue = 255 if t >= 66 else 0 if t <= 19 else 138.5 * math.log(t - 10) - 305.0
    return tuple(nearest(min(max(c, 0), 255)) for c in (red, green, blue))


def _noise(t: float, seed: int = 0) -> float:
    """Smooth value between 0 and 1 that wanders with time, always the same for the same t."""

    def corner(i: int) -> float:
        x = math.sin((i + seed * 57) * 127.1) * 43758.5453
        return x - math.floor(x)

    i, f = math.floor(t), t - math.floor(t)
    f = f * f * (3 - 2 * f)
    return corner(i) * (1 - f) + corner(i + 1) * f


@dataclass(frozen=True)
class Fade:
    """Brightness on the way from one value to another."""

    start: float
    end: float
    since: float
    seconds: float

    def at(self, now: float) -> float:
        x = min(max((now - self.since) / self.seconds, 0), 1) if self.seconds > 0 else 1
        return self.start + (self.end - self.start) * x


@dataclass(frozen=True)
class Lamp:
    """State of one lamp. Every change gives a new object."""

    on: bool = False
    brightness: int = 60
    rgb: RGB = (255, 255, 255)
    mode: str = ""
    since: float = 0.0
    until: float | None = None
    fade: Fade | None = None
    back: Lamp | None = field(default=None, repr=False)

    def settle(self, now: float) -> Lamp:
        """End what is over: a temporary state goes back, a sunset ends in the dark, a fade arrives."""
        lamp = self
        if lamp.until is not None and now >= lamp.until:
            if lamp.back:
                return lamp.back.settle(now)
            lamp = replace(lamp, mode="", until=None, on=lamp.on and lamp.mode != "sunset")
        if lamp.fade and now >= lamp.fade.since + lamp.fade.seconds:
            lamp = replace(lamp, fade=None, on=lamp.on and lamp.fade.end > 0)
        return lamp

    def level(self, now: float) -> float:
        """Brightness between 0 and 1."""
        lamp = self.settle(now)
        return (lamp.fade.at(now) if lamp.fade else lamp.brightness) / 100 if lamp.on else 0.0

    def light(self, now: float) -> RGB:
        """Colour that leaves the bulb at this moment."""
        lamp = self.settle(now)
        if not lamp.on:
            return (0, 0, 0)
        level, t = lamp.level(now), now - lamp.since
        r, g, b = (c / 255 for c in lamp.rgb)
        if lamp.mode == "party":
            r, g, b = colorsys.hsv_to_rgb(_noise(math.floor(t * 2) * 1.0, 3), 1, 1)
        elif lamp.mode == "rainbow":
            r, g, b = colorsys.hsv_to_rgb(t / 12 % 1, 1, 1)
        elif lamp.mode == "breathe":
            level *= 0.15 + 0.85 * (0.5 - 0.5 * math.cos(2 * math.pi * t / 5))
        elif lamp.mode == "fire":
            flame = 0.55 + 0.45 * (0.6 * _noise(t * 5) + 0.4 * _noise(t * 13, 1))
            r, g, b, level = 1.0, 0.32 + 0.25 * flame, 0.06, level * flame
        elif lamp.mode in ("sunset", "sunrise"):
            length = (lamp.until or lamp.since + 1800) - lamp.since
            x = min(max(t / length, 0), 1)
            x = 1 - x if lamp.mode == "sunset" else x
            r, g, b = (c / 255 for c in kelvin(1000 + 4000 * x))
            level *= x**1.5
        return tuple(nearest(255 * c * level) for c in (r, g, b))
