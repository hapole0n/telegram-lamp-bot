"""docs/vectors.json is a promise to other programs, so the package has to keep it."""

import json
from pathlib import Path

import pytest

from lampbot.grammar import NotUnderstood, parse
from lampbot.lamp import WARM, Fade, Lamp, kelvin

VECTORS = json.loads((Path(__file__).parents[1] / "docs" / "vectors.json").read_text(encoding="utf-8"))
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
