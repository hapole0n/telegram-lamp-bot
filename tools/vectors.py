"""Writes docs/vectors.json: texts with their meaning, answers of the bot and the light, for programs in other languages.

python tools/vectors.py"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from lampbot.access import Access
from lampbot.backends import Virtual
from lampbot.bot import Bot
from lampbot.grammar import NotUnderstood, parse
from lampbot.lamp import MODES, WARM, Fade, Lamp, kelvin

FILE = Path(__file__).resolve().parents[1] / "docs" / "vectors.json"
LAMPS = ["lamp", "kitchen", "desk"]
TEXTS = """
on|/wlacz|Włącz|turn on the lamp please|off|zgaś|kitchen 40%|set the brightness to 40|ustaw jasność na 40|warm 40%
40% warm|#ffb347|#fa0|kolor 255 136 0|2700K|party for 10 minutes|impreza na 10 minut|on for 20 min
sunset in 30 minutes|zachód słońca za pół godziny|off at 23:15|zgaś o 23:15 codziennie|10% over 5 minutes
10% przez 5 minut|świeca przez 2 godziny|off over 1 h 30 min|darker 25|jaśniej|cancel 3|anuluj wszystko|status|lista
off in an hour|ogień na godzinę|desk blue at 7:00 every day|tęcza za 3 s|help|whoami
|300|party 10 minutes|on off|#12|at 25:10 on|every day on|party over 5 minutes|the lamp|rm -rf /|on in 9999 hours|partyy
"""
START = 1_800_000_000  # 15 January 2027, 9:00 in Warsaw
FRIEND, STRANGER = 5, 9
TALKS: dict[str, list[tuple[float, int, str | None]]] = {  # second, chat, text; no text: the clock looks at the plan
    "English": [
        *[(0, FRIEND, "on"), (3, FRIEND, "warm 90%"), (6, FRIEND, "status"), (9, FRIEND, "party for 10 minutes")],
        *[(12, FRIEND, "lamp"), (15, FRIEND, "status"), (610, FRIEND, "status"), (620, FRIEND, "kitchen 45%")],
        *[(630, FRIEND, "10% over 5 minutes"), (667.5, FRIEND, "status"), (700, FRIEND, "sunset in 30 minutes")],
        *[(710, FRIEND, "on every day at 7:00"), (720, FRIEND, "desk blue at 23:15"), (730, FRIEND, "list")],
        *[
            (740, FRIEND, "cancel 2"),
            (750, FRIEND, "cancel 9"),
            (2499, 0, None),
            (2500, 0, None),
            (2510, FRIEND, "list"),
        ],
        *[
            (2520, FRIEND, "partyy"),
            (2530, FRIEND, "party 10 minutes"),
            (2540, FRIEND, "300"),
            (2550, FRIEND, "on off"),
        ],
        *[(2560, FRIEND, "cancel all"), (2570, FRIEND, "list"), (2580, FRIEND, "whoami"), (2590, FRIEND, "help")],
        *[(2600, FRIEND, "brighter 7"), (2610, FRIEND, "off over 1 h 30 min")],
    ],
    "polski": [
        *[(0, FRIEND, "włącz"), (3, FRIEND, "ciepły 90%"), (6, FRIEND, "stan"), (9, FRIEND, "impreza na 10 minut")],
        *[(15, FRIEND, "stan"), (610, FRIEND, "stan"), (620, FRIEND, "10% przez 5 minut"), (657.5, FRIEND, "stan")],
        *[(700, FRIEND, "zachód słońca za pół godziny"), (710, FRIEND, "włącz codziennie o 7:00")],
        *[(720, FRIEND, "zgaś o 23:15"), (730, FRIEND, "lista"), (740, FRIEND, "anuluj 2"), (750, FRIEND, "anuluj 9")],
        *[(2500, 0, None), (2520, FRIEND, "jaśnej"), (2530, FRIEND, "ogień 10 minut"), (2540, FRIEND, "włącz o 25:10")],
        *[(2560, FRIEND, "anuluj wszystko"), (2570, FRIEND, "lista"), (2590, FRIEND, "pomoc"), (2600, FRIEND, "zgaś")],
    ],
    "a stranger, then a friend in a hurry": [
        *[(0, STRANGER, "on"), (1, STRANGER, "/start"), (2, STRANGER, "/pair AAAAAAAA"), (3601, STRANGER, "on")],
        *[(3700, FRIEND, "darker 1")] * 10,
        *[(3701, FRIEND, "darker 1"), (3702, FRIEND, "darker 1")],
    ],
}


def talk(rows: list[tuple[float, int, str | None]]) -> list[dict]:
    """Every row with the exact answer, None means silence."""
    bot = Bot(LAMPS, Virtual(), Access(show=lambda s: None))
    bot.access.chats.add(FRIEND)
    out = []
    for at, chat, text in rows:
        if text is None:
            out.append({"at": at, "tick": [r.text for r in bot.tick(START + at)]})
            continue
        reply = bot.message(chat, text, START + at)
        out.append({"at": at, "chat": chat, "text": text, "answer": reply.text if reply else None})
    return out


def meaning(text: str) -> dict:
    """The request without its empty fields, or the reason why the text was refused."""
    try:
        request = parse(text, LAMPS)
    except NotUnderstood as error:
        return {"error": error.reason, "word": error.word, "hint": error.hint}
    return {k: v for k, v in asdict(request).items() if v not in (None, False)}


def vectors() -> dict:
    texts = [t for line in TEXTS.strip().splitlines() for t in line.split("|")]
    lights = []
    for mode in ("", *MODES):
        until = 60.0 if mode.startswith("sun") else None
        lamp = Lamp(on=True, brightness=90, rgb=WARM, mode=mode, until=until)
        lights += [{"mode": mode, "seconds": t, "light": lamp.light(t)} for t in (0.0, 0.7, 3.3, 12.5, 41.0)]
    fade = Lamp(on=True, brightness=10, rgb=WARM, fade=Fade(90, 10, 0.0, 60.0))
    lights += [
        {"mode": "fade", "seconds": t, "light": fade.light(t)} for t in (0.0, 7.5, 15.0, 30.0, 45.0, 52.5, 59.0, 61.0)
    ]
    return {
        "about": "Lamps: lamp, kitchen, desk. Light: brightness 90, colour #ffb347, sunset and sunrise last 60 s, "
        "fade goes from 90 to 10 in 60 s, white is the colour #ffffff without an effect. Whole numbers: halves go up, "
        "floor(x + 0.5), which is Math.round of JavaScript. Talks: every one begins with a new bot, all lamps off, "
        f"chat {FRIEND} allowed, at {START} s of Unix time in the zone Europe/Warsaw, at is in seconds after that. "
        "answer null is silence, tick is one look at the plan with the answers to the orders that are due.",
        "orders": [{"text": t, "means": meaning(t)} for t in texts],
        "kelvin": [{"kelvin": k, "rgb": kelvin(k)} for k in (1000, 2700, 4000, 6600, 12000)],
        "light": lights,
        "white": [
            {"brightness": b, "light": Lamp(on=True, brightness=b).light(0.0)} for b in (1, 10, 30, 50, 70, 90, 100)
        ],
        "talks": [{"name": name, "rows": talk(rows)} for name, rows in TALKS.items()],
    }


def line(x: dict) -> str:
    """One line for a value, one line for every row of a talk."""
    if "rows" not in x:
        return json.dumps(x, ensure_ascii=False)
    rows = ",\n   ".join(line(row) for row in x["rows"])
    return f'{{"name": {json.dumps(x["name"])}, "rows": [\n   {rows}\n  ]}}'


def main() -> None:
    lists = {k: ",\n  ".join(map(line, v)) for k, v in vectors().items() if k != "about"}
    body = ",\n".join(f' "{k}": [\n  {v}\n ]' for k, v in lists.items())
    about = json.dumps(vectors()["about"])
    FILE.write_text(f'{{\n "about": {about},\n{body}\n}}\n', encoding="utf-8", newline="\n")
    print({k: len(v) for k, v in vectors().items() if k != "about"})


if __name__ == "__main__":
    main()
