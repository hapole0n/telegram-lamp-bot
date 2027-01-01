"""docs/vectors.json is a promise to other programs, so the package has to keep it."""

import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from lampbot.access import Access
from lampbot.backends import Virtual
from lampbot.bot import Bot
from lampbot.grammar import NotUnderstood, parse
from lampbot.lamp import WARM, Fade, Lamp, kelvin, nearest

FILE = Path(__file__).parents[1] / "docs" / "vectors.json"
VECTORS = json.loads(FILE.read_text(encoding="utf-8"))
LAMPS = ["lamp", "kitchen", "desk"]


@pytest.mark.parametrize("row", VECTORS["orders"], ids=lambda row: row["text"] or "empty")
def test_orders(row):
    want = dict(row["means"])
    if "error" in want:
        with pytest.raises(NotUnderstood) as error:
            parse(row["text"], LAMPS)
        assert (error.value.reason, error.value.word, error.value.hint) == (want["error"], want["word"], want["hint"])
        return
    got = parse(row["text"], LAMPS)
    for name, value in want.items():
        have = getattr(got, name)
        assert (list(have) if isinstance(have, tuple) else have) == value, name


def test_light():
    for row in VECTORS["light"]:
        if row["mode"] == "fade":
            lamp = Lamp(on=True, brightness=10, rgb=WARM, fade=Fade(90, 10, 0.0, 60.0))
        else:
            until = 60.0 if row["mode"].startswith("sun") else None
            lamp = Lamp(on=True, brightness=90, rgb=WARM, mode=row["mode"], until=until)
        assert list(lamp.light(row["seconds"])) == row["light"], row
    assert all(list(kelvin(row["kelvin"])) == row["rgb"] for row in VECTORS["kelvin"])
    for row in VECTORS["white"]:
        assert list(Lamp(on=True, brightness=row["brightness"]).light(0.0)) == row["light"], row


def test_halves_go_up_as_in_javascript():
    assert [nearest(x) for x in (0.5, 1.5, 2.5, 178.5, 2.4999)] == [1, 2, 3, 179, 2]
    assert Lamp(on=True, brightness=70).light(0.0) == (179, 179, 179), "178.5 is 178 with round() of Python"


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_javascript_gets_the_same_light():
    script = Path(__file__).parent / "light.mjs"
    result = subprocess.run([shutil.which("node"), script, FILE], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("talk", VECTORS["talks"], ids=lambda talk: talk["name"])
def test_talks(talk):
    """The bot says exactly what is in the file, silence included."""
    start = datetime.fromisoformat("2027-01-15T09:00:00+01:00").timestamp()
    bot = Bot(LAMPS, Virtual(), Access(show=lambda s: None))
    bot.access.chats.add(5)
    for row in talk["rows"]:
        now = start + row["at"]
        if "tick" in row:
            assert [r.text for r in bot.tick(now)] == row["tick"], row
        else:
            reply = bot.message(row["chat"], row["text"], now)
            assert (reply.text if reply else None) == row["answer"], row
