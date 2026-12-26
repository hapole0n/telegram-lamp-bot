"""Light of the lamp, the JSON for WLED and the page in the browser."""

import asyncio
import json
import time

import pytest
from conftest import Chat

from lampbot.backends import Wled
from lampbot.lamp import MODES, WARM, Fade, Lamp, kelvin
from lampbot.page import Page


@pytest.mark.parametrize(
    ("temperature", "rgb"), [(1000, (255, 68, 0)), (2700, (255, 167, 87)), (6600, (255, 256, 255))]
)
def test_colour_of_a_hot_body(temperature, rgb):
    assert kelvin(temperature) == pytest.approx(rgb, abs=6)


@pytest.mark.parametrize("mode", MODES)
def test_effects_stay_inside_the_range_and_move(mode):
    lamp = Lamp(on=True, brightness=80, mode=mode, since=0.0, until=1800.0 if mode.startswith("sun") else None)
    seen = [lamp.light(k * 7.3) for k in range(240)]
    assert all(0 <= c <= 205 for light in seen for c in light)
    assert len(set(seen)) > 10
    assert lamp.light(100.0) == lamp.light(100.0)


def test_wled_state():
    now = 1000.0
    assert Wled.state(Lamp(), now) == {"on": False}
    assert Wled.state(Lamp(on=True, brightness=100, rgb=WARM), now) == {
        "on": True,
        "bri": 255,
        "seg": [{"fx": 0, "col": [[255, 179, 71]]}],
    }
    assert Wled.state(Lamp(on=True, brightness=10, fade=Fade(60, 10, now, 300)), now) == {
        "on": True,
        "transition": 3000,
        "bri": 26,
    }
    assert Wled.state(Lamp(on=True, fade=Fade(60, 0, now, 2)), now) == {"on": False, "transition": 20}
    sunset = Wled.state(Lamp(on=True, mode="sunset", since=now, until=now + 1800), now)
    assert sunset["seg"][0]["sx"] == 90, "WLED: 61 to 120 is a sunset of 1 to 60 minutes"


def test_page_shows_and_cannot_switch():
    chat = Chat()
    chat.now = time.time()

    async def ask(port, text):
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(text.encode())
        return reader, writer

    async def main():
        page = Page(chat.bot)
        server = await page.start(port=0)
        port = server.sockets[0].getsockname()[1]
        reader, _ = await ask(port, "GET / HTTP/1.1\r\n\r\n")
        html = (await reader.read()).decode()
        assert "200 OK" in html and "<button" not in html
        reader, _ = await ask(port, "POST /devices/lamp/power HTTP/1.1\r\n\r\n")
        assert b"405" in await reader.readline()
        reader, _ = await ask(port, "GET /../../etc/passwd HTTP/1.1\r\n\r\n")
        assert b"404" in await reader.readline()
        reader, writer = await ask(port, "GET /events HTTP/1.1\r\n\r\n")
        await reader.readuntil(b"\r\n\r\n")
        first = json.loads((await reader.readline())[6:])
        assert first["desk"]["light"] == [0, 0, 0]
        chat.say("blue 100%")
        await reader.readline()
        second = json.loads((await asyncio.wait_for(reader.readline(), 2))[6:])
        assert second["desk"]["light"] == [0, 110, 255]
        writer.close()
        server.close()

    asyncio.run(main())
