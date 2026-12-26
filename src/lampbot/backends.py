"""Lamps behind the bot: one that lives in the browser, the REST interface of the first version, and WLED."""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request
from typing import Protocol
from urllib.parse import quote, urlsplit

from .lamp import Lamp


class LampError(RuntimeError):
    """The lamp did not take the order."""


class Backend(Protocol):
    def apply(self, name: str, lamp: Lamp, now: float) -> None:
        """Bring the real lamp into this state. Raises LampError."""


class Virtual:
    """Nothing to switch, the page of the bot shows the lamp."""

    def apply(self, name: str, lamp: Lamp, now: float) -> None:
        return None


def send(url: str, payload: dict, headers: dict[str, str] | None = None, timeout: float = 4.0) -> dict:
    """POST of a JSON object. A failure becomes a LampError without the address and the body."""
    try:
        request = urllib.request.Request(
            url, json.dumps(payload).encode(), {"Content-Type": "application/json", **(headers or {})}, method="POST"
        )
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            body = answer.read(65536)
        return json.loads(body) if body.strip() else {}
    except urllib.error.HTTPError as error:
        raise LampError(f"HTTP {error.code}") from None
    except (OSError, http.client.HTTPException, ValueError, RecursionError) as error:  # also half of an answer
        raise LampError(type(error).__name__) from None


def address(url: str) -> str:
    """The address of a lamp without the slash at the end. ValueError when it cannot be one."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or not url.isprintable() or " " in url:
        raise ValueError("the address of a lamp looks like http://192.168.0.20")
    _ = parts.port  # raises ValueError when it is not a number
    return url.rstrip("/")


class Rest:
    """The interface of the first version: /devices/{name}/power, brightness, color, effect with a key in the header."""

    def __init__(self, url: str, key: str = "") -> None:
        self.url, self.headers = address(url), {"Authorization": f"Bearer {key}"} if key else {}

    def apply(self, name: str, lamp: Lamp, now: float) -> None:
        base = f"{self.url}/devices/{quote(name, safe='')}/"
        if not lamp.on:
            send(base + "power", {"on": False}, self.headers)
            return
        send(base + "color", {"rgb": list(lamp.rgb)}, self.headers)
        send(base + "effect", {"effect": lamp.mode or "none"}, self.headers)
        send(base + "brightness", {"percent": round(lamp.fade.end if lamp.fade else lamp.brightness)}, self.headers)


class Wled:
    """WLED, the firmware for LED strips on an ESP32. One order is one POST to /json/state."""

    EFFECTS = {
        "": 0,
        "breathe": 2,
        "party": 5,
        "rainbow": 9,
        "fire": 45,
        "sunrise": 104,
        "sunset": 104,
    }  # numbers from FX.h

    def __init__(self, urls: dict[str, str]) -> None:
        self.urls = {n: address(u) for n, u in urls.items()}

    @classmethod
    def state(cls, lamp: Lamp, now: float) -> dict:
        """JSON for the strip. Brightness goes from 1 to 255, transitions are in tenths of a second."""
        if lamp.fade:
            seconds = max(lamp.fade.since + lamp.fade.seconds - now, 0)
            target = round(lamp.fade.end * 2.55)
            return (
                {"on": True, "transition": min(round(seconds * 10), 65535), "bri": target}
                if target
                else {"on": False, "transition": min(round(seconds * 10), 65535)}
            )
        if not lamp.on:
            return {"on": False}
        segment: dict = {"fx": cls.EFFECTS[lamp.mode], "col": [list(lamp.rgb)]}
        if lamp.mode in ("sunrise", "sunset"):  # speed 1 to 60 is a sunrise of that many minutes, 61 to 120 a sunset
            minutes = min(max(round(((lamp.until or now + 1800) - now) / 60), 1), 60)
            segment["sx"] = minutes + (60 if lamp.mode == "sunset" else 0)
        return {"on": True, "bri": max(round(lamp.brightness * 2.55), 1), "seg": [segment]}

    def apply(self, name: str, lamp: Lamp, now: float) -> None:
        send(self.urls[name] + "/json/state", self.state(lamp, now))
