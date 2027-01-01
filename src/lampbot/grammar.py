"""What a person writes, turned into a request. English and Polish, the slash and the Polish letters are optional.

    request  = { filler } [ lamp name ] action { clause }
    action   = "on" | "off" | percent | step | colour | temperature | effect
             | "status" | "list" | "cancel" number | "help" | "whoami"
    clause   = "in" time | "at" clock | "every day" | "for" time | "over" time
    time     = number unit { number unit } | "half an hour" | "an hour"

Words nobody defined are an error with a suggestion, they are never skipped in silence.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from .lamp import RGB, WARM, kelvin, nearest

UNITS = {
    **dict.fromkeys("s sec secs second seconds sek sekunda sekunde sekundy sekund".split(), 1),
    **dict.fromkeys("m min mins minute minutes minuta minuty minut".split(), 60),
    **dict.fromkeys("h hour hours godz godzina godzine godziny godzin".split(), 3600),
}
COLOURS: dict[str, RGB] = {
    **dict.fromkeys("white bialy biala bialo".split(), (255, 255, 255)),
    **dict.fromkeys("warm cieply ciepla cieplo".split(), WARM),
    **dict.fromkeys("cold cool zimny zimna zimno".split(), kelvin(7500)),
    **dict.fromkeys("red czerwony czerwona czerwono".split(), (255, 0, 0)),
    **dict.fromkeys("green zielony zielona zielono".split(), (0, 255, 0)),
    **dict.fromkeys("blue niebieski niebieska niebiesko".split(), (0, 110, 255)),
    **dict.fromkeys("yellow zolty zolta zolto".split(), (255, 210, 0)),
    **dict.fromkeys("orange pomaranczowy pomaranczowa".split(), (255, 120, 0)),
    **dict.fromkeys("purple violet fioletowy fioletowa".split(), (150, 40, 255)),
    **dict.fromkeys("pink rozowy rozowa".split(), (255, 80, 160)),
}
EFFECTS = {
    **dict.fromkeys("party impreza".split(), "party"),
    **dict.fromkeys("fire candle ogien swieca kominek".split(), "fire"),
    **dict.fromkeys("rainbow tecza".split(), "rainbow"),
    **dict.fromkeys("breathe oddech".split(), "breathe"),
    **dict.fromkeys("sunset zachod".split(), "sunset"),
    **dict.fromkeys("sunrise wschod".split(), "sunrise"),
}
SIMPLE = {
    **dict.fromkeys("on wlacz wlaczyc zapal swiec".split(), "on"),
    **dict.fromkeys("off out wylacz wylaczyc zgas".split(), "off"),
    **dict.fromkeys("brighter jasniej lighter".split(), "brighter"),
    **dict.fromkeys("darker ciemniej dimmer".split(), "darker"),
    **dict.fromkeys("status stan".split(), "status"),
    **dict.fromkeys("list plan jobs lista".split(), "list"),
    **dict.fromkeys("cancel anuluj".split(), "cancel"),
    **dict.fromkeys("help pomoc start menu".split(), "help"),
    **dict.fromkeys("whoami kimjestem".split(), "whoami"),
}
CLAUSES = {
    **dict.fromkeys("in za".split(), "in"),
    **dict.fromkeys("at o".split(), "at"),
    **dict.fromkeys("for na".split(), "for"),
    "przez": "through",  # with a brightness it is a slow change, with everything else a length
    **dict.fromkeys("over within w przeciagu".split(), "over"),
    **dict.fromkeys("daily codziennie".split(), "daily"),
}
ALL = set("all everything wszystko wszystkie".split())
FILLER = set(
    "turn switch set make the lamp light lights please to it a an of brightness colour color effect mode by and "
    "lampa lampe lampy swiatlo swiatla ustaw zrob prosze do jasnosc kolor efekt tryb sie slonca i".split()
)
ENGLISH = set("white warm cold cool red green blue yellow orange purple violet pink".split())
POLISH = {w for w in COLOURS if w not in ENGLISH} | set(
    "wlacz wlaczyc zapal swiec wylacz wylaczyc zgas jasniej ciemniej stan lista anuluj pomoc kimjestem za o na przez w "
    "przeciagu codziennie wszystko wszystkie lampa lampe lampy swiatlo swiatla ustaw zrob prosze jasnosc kolor efekt "
    "impreza ogien swieca kominek tecza oddech zachod wschod slonca minut minuty godzin godziny godzine sekund".split()
)
LETTERS = str.maketrans("ąćęłńóśźż", "acelnoszz")
TOKEN = re.compile(r"#[0-9a-f]+|\d+:\d\d|\d+(?:[.,]\d+)?|[%+\-]|[a-z_]+|\S")
DAY = 86400
LONGEST = 30 * DAY


class NotUnderstood(ValueError):
    """The text does not fit the grammar. word is the place where it stopped, hint is the nearest known word."""

    def __init__(self, reason: str, word: str = "", hint: str = "") -> None:
        super().__init__(reason)
        self.reason, self.word, self.hint = reason, word, hint


@dataclass(frozen=True)
class Request:
    """One order for the lamp. Times are in seconds."""

    action: str
    value: int | str | RGB | None = None
    lamp: str | None = None
    delay: float | None = None
    clock: tuple[int, int] | None = None
    daily: bool = False
    duration: float | None = None
    fade: float | None = None
    level: int | None = None
    language: str = field(default="en", compare=False)


def reserved(name: str) -> bool:
    """A lamp with the name of an order or of a unit could never be reached. Fillers such as lamp are fine."""
    return any(plain(name) in table for table in (SIMPLE, COLOURS, EFFECTS, CLAUSES, UNITS, ALL))


def plain(text: str) -> str:
    """Lower case without Polish letters."""
    return text.lower().translate(LETTERS)


class _Reader:
    def __init__(self, text: str, lamps: Iterable[str]) -> None:
        text = plain(text).strip()
        if text.startswith("/"):
            text = re.sub(r"^/(\w+)@\w+", r"/\1", text)[1:]
        text = text.replace("half an hour", "30 min").replace("pol godziny", "30 min").replace("every day", "daily")
        text = re.sub(r"\b(in|for|over|within|za|na|przez) (?:an? )?(hour|minute|godzine)\b", r"\1 1 \2", text)
        self.words: list[str] = TOKEN.findall(text)
        self.lamps = {plain(x): x for x in lamps}
        self.at = 0

    def peek(self, ahead: int = 0) -> str:
        return self.words[self.at + ahead] if self.at + ahead < len(self.words) else ""

    def take(self) -> str:
        self.at += 1
        return self.words[self.at - 1]

    def number(self, what: str, low: float, high: float) -> float:
        word = self.peek()
        if not re.fullmatch(r"\d+(?:[.,]\d+)?", word):
            raise NotUnderstood("number", word or what)
        value = float(self.take().replace(",", "."))
        if not low <= value <= high:
            raise NotUnderstood("range", f"{what} {low:g}-{high:g}")
        return value

    def time_follows(self) -> bool:
        return bool(re.fullmatch(r"\d+(?:[.,]\d+)?", self.peek())) and self.peek(1) in UNITS

    def time(self) -> float:
        total = 0.0
        while self.time_follows():
            total += float(self.take().replace(",", ".")) * UNITS[self.take()]
        if not 0 < total <= LONGEST:
            raise NotUnderstood("time", self.peek())
        return total


def parse(text: str, lamps: Iterable[str] = ()) -> Request:
    """Read one order. Raises NotUnderstood."""
    r = _Reader(text[:200], lamps)
    if not r.words:
        raise NotUnderstood("empty")
    found: dict[str, object] = {}
    action: tuple[str, object] | None = None
    if any(w in POLISH for w in r.words):
        found["language"] = "pl"

    def act(name: str, value: object = None) -> None:
        nonlocal action
        if action and action[0] in ("colour", "effect") and name == "brightness" and "level" not in found:
            found["level"] = value
        elif action and action[0] == "brightness" and name in ("colour", "effect"):
            found["level"], action = action[1], (name, value)
        elif action and not (action == ("on", None) and name in ("brightness", "colour", "effect")):
            raise NotUnderstood("twice", r.words[r.at - 1])
        else:
            action = (name, value)

    while r.at < len(r.words):
        word = r.peek()
        kind = CLAUSES.get(word)
        if kind == "daily":
            r.take()
            found["daily"] = True
        elif kind == "at" and re.fullmatch(r"\d+:\d\d", r.peek(1)):
            r.take()
            hour, minute = map(int, r.take().split(":"))
            if hour > 23 or minute > 59:
                raise NotUnderstood("clock", f"{hour}:{minute:02d}")
            found["clock"] = (hour, minute)
        elif kind in ("in", "for", "over", "through") and (r.at + 1 < len(r.words)) and r.peek(2) in UNITS:
            r.take()
            name = {"in": "delay", "for": "duration", "over": "fade", "through": "through"}[kind]
            if name in found:
                raise NotUnderstood("twice", word)
            found[name] = r.time()
        elif word in r.lamps:
            r.take()
            found["lamp"] = r.lamps[word]
        elif word in SIMPLE:
            r.take()
            name = SIMPLE[word]
            if name in ("brighter", "darker"):
                step = int(r.number("step", 1, 100)) if re.fullmatch(r"\d+", r.peek()) else 10
                act("step", step if name == "brighter" else -step)
            elif name == "cancel":
                act("cancel", "all" if r.peek() in ALL and r.take() else int(r.number("number", 1, 10**6)))
            else:
                act(name)
        elif word in COLOURS:
            r.take()
            act("colour", COLOURS[word])
        elif word in EFFECTS:
            r.take()
            act("effect", EFFECTS[word])
        elif word.startswith("#"):
            r.take()
            if not re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", word):
                raise NotUnderstood("hex", word)
            code = word[1:] if len(word) == 7 else "".join(2 * c for c in word[1:])
            act("colour", tuple(bytes.fromhex(code)))
        elif re.fullmatch(r"\d+(?:[.,]\d+)?", word):
            _number(r, act)
        elif (
            word in FILLER
            or word == "%"
            or (kind and (r.peek(1) in r.lamps or r.peek(1) in FILLER or r.peek(1).isdigit()))
        ):
            r.take()
        else:
            known = [w for w in (*SIMPLE, *COLOURS, *EFFECTS, *FILLER, *r.lamps) if len(w) > 2]
            near = difflib.get_close_matches(word, known, 1, 0.7)
            raise NotUnderstood("word", word, near[0] if near else "")
    if action is None:
        raise NotUnderstood("no action", r.words[0])
    if "through" in found:
        name = "fade" if action[0] in ("brightness", "off") else "duration"
        if name in found:
            raise NotUnderstood("twice", "przez")
        found[name] = found.pop("through")
    if found.get("daily") and "clock" not in found:
        raise NotUnderstood("daily")
    if "delay" in found and "clock" in found:
        raise NotUnderstood("twice", "in, at")
    if "fade" in found and action[0] not in ("brightness", "on", "off"):
        raise NotUnderstood("fade")
    return Request(action[0], action[1], **found)  # type: ignore[arg-type]


def _number(r: _Reader, act) -> None:
    """A number without a word in front of it: three channels of a colour, a temperature or a percentage."""
    if all(re.fullmatch(r"\d+", r.peek(i)) for i in range(3)) and r.peek(3) not in UNITS:
        act("colour", tuple(int(r.number("channel", 0, 255)) for _ in range(3)))
    elif r.peek(1) in ("k", "kelvin"):
        value = r.number("kelvin", 1000, 12000)
        r.take()
        act("colour", kelvin(value))
    elif r.peek(1) in UNITS:
        raise NotUnderstood("clause", f"{r.peek()} {r.peek(1)}")
    else:
        act("brightness", nearest(r.number("percent", 0, 100)))
        if r.peek() == "%":
            r.take()
