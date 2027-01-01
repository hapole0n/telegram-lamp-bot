"""Answers of the bot in English and Polish."""

from __future__ import annotations

from .grammar import NotUnderstood
from .lamp import nearest

TEXT = {
    "en": {
        "help": "Write what the lamp should do, for example:\n"
        "on, off, 40%, brighter, darker 20\nwarm, #ffb347, 2700K, blue\nfire for 1 hour, party, rainbow, breathe\n"
        "sunset in 30 minutes, 10% over 5 minutes\n"
        "on every day at 7:00, off at 23:15\nstatus, list, cancel 3\nLamps: {lamps}",
        "on": "{lamp}: on, {level}%",
        "off": "{lamp}: off",
        "brightness": "{lamp}: {level}%",
        "colour": "{lamp}: colour {hex}",
        "effect": "{lamp}: {effect}",
        "for": " for {time}",
        "over": " over {time}",
        "planned": "Number {id}: {what}, {when}",
        "daily": "every day at {clock}",
        "at": "at {clock}",
        "in": "in {time}",
        "empty_list": "Nothing is planned.",
        "cancelled": "Cancelled: {n}",
        "no_job": "There is no order number {id}.",
        "status": "{lamp}: {state}",
        "is_off": "off",
        "is_on": "on, {level}%, {hex}",
        "whoami": "This chat has the number {chat}.",
        "paired": "This chat may switch the lamp now.\n",
        "stranger": "This bot belongs to somebody else.",
        "too_fast": "Too many orders at once. Wait {n} s.",
        "broken": "{lamp} does not answer. I will not repeat this order.",
        "gone": "There is no lamp {lamp} any more, a planned order was left out.",
        "too_many": "The plan is full ({n} orders). Cancel something first.",
        "e_empty": "Write something, for example: on",
        "e_number": "I expected a number instead of: {word}",
        "e_range": "Out of range: {word}",
        "e_time": "I do not understand the time.",
        "e_clock": "There is no such hour: {word}",
        "e_hex": "A colour looks like this: #ffb347. This does not: {word}",
        "e_twice": "Two orders in one message, or one word twice: {word}",
        "e_word": "I do not know the word: {word}",
        "e_hint": ". Did you mean: {hint}?",
        "e_no action": "What should the lamp do? Write help to see examples.",
        "e_daily": "Every day at what time? For example: on every day at 7:00",
        "e_fade": "Only brightness can change slowly: 10% over 5 minutes",
        "e_clause": "Is this 'for {word}' or 'in {word}'?",
    },
    "pl": {
        "help": "Napisz, co ma zrobić lampa, na przykład:\n"
        "włącz, zgaś, 40%, jaśniej, ciemniej 20\nciepły, #ffb347, 2700K, niebieski\n"
        "ogień na 1 godzinę, impreza, tęcza, oddech\n"
        "zachód za 30 minut, 10% przez 5 minut\nwłącz codziennie o 7:00, zgaś o 23:15\n"
        "stan, lista, anuluj 3\nLampy: {lamps}",
        "on": "{lamp}: włączona, {level}%",
        "off": "{lamp}: wyłączona",
        "brightness": "{lamp}: {level}%",
        "colour": "{lamp}: kolor {hex}",
        "effect": "{lamp}: {effect}",
        "for": " przez {time}",
        "over": " w ciągu {time}",
        "planned": "Numer {id}: {what}, {when}",
        "daily": "codziennie o {clock}",
        "at": "o {clock}",
        "in": "za {time}",
        "empty_list": "Nic nie jest zaplanowane.",
        "cancelled": "Anulowane: {n}",
        "no_job": "Nie ma zlecenia numer {id}.",
        "status": "{lamp}: {state}",
        "is_off": "wyłączona",
        "is_on": "włączona, {level}%, {hex}",
        "whoami": "Ten czat ma numer {chat}.",
        "paired": "Ten czat może teraz sterować lampą.\n",
        "stranger": "Ten bot należy do kogoś innego.",
        "too_fast": "Za dużo poleceń naraz. Poczekaj {n} s.",
        "broken": "{lamp} nie odpowiada. Nie powtórzę tego polecenia.",
        "gone": "Nie ma już lampy {lamp}, zaplanowane polecenie pominięto.",
        "too_many": "Plan jest pełny (poleceń: {n}). Najpierw coś anuluj.",
        "e_empty": "Napisz coś, na przykład: włącz",
        "e_number": "Zamiast tego powinna być liczba: {word}",
        "e_range": "Poza zakresem: {word}",
        "e_time": "Nie rozumiem czasu.",
        "e_clock": "Nie ma takiej godziny: {word}",
        "e_hex": "Kolor wygląda tak: #ffb347. To nie jest kolor: {word}",
        "e_twice": "Dwa polecenia w jednej wiadomości albo dwa razy to samo: {word}",
        "e_word": "Nie znam słowa: {word}",
        "e_hint": ". Może chodziło o: {hint}?",
        "e_no action": "Co ma zrobić lampa? Napisz pomoc, a pokażę przykłady.",
        "e_daily": "Codziennie o której? Na przykład: włącz codziennie o 7:00",
        "e_fade": "Powoli zmienia się tylko jasność: 10% przez 5 minut",
        "e_clause": "Czy to znaczy 'na {word}', czy 'za {word}'?",
    },
}
EFFECT = {
    "en": {x: x for x in ("party", "fire", "rainbow", "breathe", "sunset", "sunrise")},
    "pl": {
        "party": "impreza",
        "fire": "ogień",
        "rainbow": "tęcza",
        "breathe": "oddech",
        "sunset": "zachód słońca",
        "sunrise": "wschód słońca",
    },
}
KEYBOARD = {
    "en": [
        ["on", "off", "status"],
        ["darker", "brighter", "fire"],
        ["warm", "white", "blue"],
        ["party", "sunset", "help"],
    ],
    "pl": [
        ["włącz", "zgaś", "stan"],
        ["ciemniej", "jaśniej", "ogień"],
        ["ciepły", "biały", "niebieski"],
        ["impreza", "zachód", "pomoc"],
    ],
}


def say(language: str, key: str, **values: object) -> str:
    return TEXT[language][key].format(**values)


def explain(error: NotUnderstood, language: str) -> str:
    """Error of the grammar in words. Of an unknown word only 24 letters are repeated."""
    text = say(language, "e_" + error.reason, word=error.word[:24])
    return text + (say(language, "e_hint", hint=error.hint) if error.hint else "")


def span(seconds: float, language: str) -> str:
    """7200 to '2 h', 90 to '1 min 30 s'. The same letters work in both languages."""
    rest, out = nearest(seconds), []
    for size, unit in ((3600, "h"), (60, "min"), (1, "s")):
        if rest >= size:
            out.append(f"{rest // size} {unit}")
            rest %= size
    return " ".join(out) or "0 s"
