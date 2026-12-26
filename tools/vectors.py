"""Writes docs/vectors.json: texts with their meaning, and the light of every effect, for programs in other languages.

python tools/vectors.py"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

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
    lights += [{"mode": "fade", "seconds": t, "light": fade.light(t)} for t in (0.0, 15.0, 59.0, 61.0)]
    return {
        "about": "Lamps: lamp, kitchen, desk. Light: brightness 90, colour #ffb347, sunset and sunrise last 60 s, "
        "fade goes from 90 to 10 in 60 s.",
        "orders": [{"text": t, "means": meaning(t)} for t in texts],
        "kelvin": [{"kelvin": k, "rgb": kelvin(k)} for k in (1000, 2700, 4000, 6600, 12000)],
        "light": lights,
    }


def main() -> None:
    lists = {
        k: ",\n  ".join(json.dumps(x, ensure_ascii=False) for x in v) for k, v in vectors().items() if k != "about"
    }
    body = ",\n".join(f' "{k}": [\n  {v}\n ]' for k, v in lists.items())
    about = json.dumps(vectors()["about"])
    FILE.write_text(f'{{\n "about": {about},\n{body}\n}}\n', encoding="utf-8", newline="\n")
    print({k: len(v) for k, v in vectors().items() if k != "about"})


if __name__ == "__main__":
    main()
