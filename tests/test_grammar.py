"""Texts and what they have to mean."""

import random

import pytest

from lampbot.grammar import COLOURS, EFFECTS, FILLER, SIMPLE, NotUnderstood, Request, parse
from lampbot.lamp import WARM, kelvin

LAMPS = ["kitchen", "desk", "kuchni"]
GOOD = {
    "on": Request("on"),
    "/wlacz": Request("on"),
    "Włącz": Request("on"),
    "Turn on the lamp, please": None,
    "turn on the lamp please": Request("on"),
    "włącz lampę w kuchni": Request("on", lamp="kuchni"),
    "kitchen 40%": Request("brightness", 40, "kitchen"),
    "set the brightness to 40": Request("brightness", 40),
    "ustaw jasność na 40": Request("brightness", 40),
    "warm 40%": Request("colour", WARM, level=40),
    "40% warm": Request("colour", WARM, level=40),
    "#ffb347": Request("colour", (255, 179, 71)),
    "#fa0": Request("colour", (255, 170, 0)),
    "kolor 255 136 0": Request("colour", (255, 136, 0)),
    "2700K": Request("colour", kelvin(2700)),
    "party for 10 minutes": Request("effect", "party", duration=600),
    "impreza na 10 minut": Request("effect", "party", duration=600),
    "on for 20 min": Request("on", duration=1200),
    "ogień na godzinę": Request("effect", "fire", duration=3600),
    "off in an hour": Request("off", delay=3600),
    "zgaś za minutę": Request("off", delay=60),
    "sunset in 30 minutes": Request("effect", "sunset", delay=1800),
    "zachód słońca za pół godziny": Request("effect", "sunset", delay=1800),
    "off at 23:15": Request("off", clock=(23, 15)),
    "zgaś o 23:15 codziennie": Request("off", clock=(23, 15), daily=True),
    "10% over 5 minutes": Request("brightness", 10, fade=300),
    "10% przez 5 minut": Request("brightness", 10, fade=300),
    "świeca przez 2 godziny": Request("effect", "fire", duration=7200),
    "off over 1 h 30 min": Request("off", fade=5400),
    "darker 25": Request("step", -25),
    "jaśniej": Request("step", 10),
    "cancel 3": Request("cancel", 3),
    "anuluj wszystko": Request("cancel", "all"),
    "/status@my_lamp_bot": Request("status"),
}
BAD = {
    "": "empty",
    "300": "range",
    "party 10 minutes": "clause",
    "on off": "twice",
    "#12": "hex",
    "at 25:10 on": "clock",
    "every day on": "daily",
    "party over 5 minutes": "fade",
    "off in 5 minutes at 7:00": "twice",
    "the lamp": "no action",
    "rm -rf /": "word",
    'party","on":false,"x":"': "word",
    "on in 90 days": "word",
    "on in 9999 hours": "time",
}


@pytest.mark.parametrize("text", [t for t, r in GOOD.items() if r])
def test_understood(text):
    assert parse(text, LAMPS) == GOOD[text]


@pytest.mark.parametrize("text", BAD)
def test_refused(text):
    with pytest.raises(NotUnderstood) as error:
        parse(text, LAMPS)
    assert error.value.reason == BAD[text]


def test_suggestion():
    with pytest.raises(NotUnderstood) as error:
        parse("brightnes 40", LAMPS)
    assert (error.value.word, error.value.hint) == ("brightnes", "brightness")


def test_language_of_the_answer():
    assert parse("włącz").language == "pl"
    assert parse("switch it on").language == "en"


def test_no_word_has_two_meanings():
    tables = [set(SIMPLE), set(COLOURS), set(EFFECTS), FILLER]
    for i, a in enumerate(tables):
        for b in tables[i + 1 :]:
            assert not a & b


def test_random_texts_never_break_the_parser():
    rng = random.Random(7)
    words = [
        *SIMPLE,
        *COLOURS,
        *EFFECTS,
        "in",
        "for",
        "at",
        "za",
        "na",
        "7:00",
        "99:99",
        "12",
        "%",
        "#",
        "#abc",
        "min",
        "h",
        "żółć",
        "'",
        '"',
        "\\",
        "{",
        "0",
        "-5",
        "\u202e",
    ]
    for _ in range(20_000):
        text = " ".join(rng.choices(words, k=rng.randint(0, 9)))
        try:
            r = parse(text, LAMPS)
        except NotUnderstood:
            continue
        if r.action == "brightness":
            assert 0 <= r.value <= 100
        if r.action == "colour":
            assert all(0 <= c <= 255 for c in r.value)
