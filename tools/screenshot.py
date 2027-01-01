"""Opens the page of the running program in Chromium, takes a picture and compares the room with the one that
tools/room.py draws. Needs playwright.

python tools/screenshot.py"""

from __future__ import annotations

import asyncio
import io
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]
from room import lit  # noqa: E402

from lampbot.access import Access  # noqa: E402
from lampbot.backends import Virtual  # noqa: E402
from lampbot.bot import Bot  # noqa: E402
from lampbot.page import Page  # noqa: E402

READ = "() => Array.from(document.querySelector('canvas').getContext('2d').getImageData(0, 0, 260, 160).data)"


async def main() -> None:
    clock = 1_800_000_000.0
    bot = Bot(["lamp", "kitchen", "desk"], Virtual(), Access(show=lambda s: None))
    bot.access.chats.add(1)
    for k, text in enumerate(("warm 90%", "kitchen blue 40%", "desk #ff5a00")):
        bot.message(1, text, clock + k)
    server = await Page(bot, clock=lambda: clock + 9).start(port=0)
    port = server.sockets[0].getsockname()[1]
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={"width": 1120, "height": 780})
        await page.goto(f"http://127.0.0.1:{port}/", wait_until="commit")
        await page.locator("li").nth(2).wait_for()
        seen = np.array(await page.evaluate(READ), int).reshape(160, 260, 4)[..., :3]
        Image.open(io.BytesIO(await page.screenshot())).convert("RGB").save(
            ROOT / "docs/assets/page.png", optimize=True
        )
        await page.set_viewport_size({"width": 390, "height": 700})
        wide = await page.evaluate("document.documentElement.scrollWidth")
        await browser.close()
    server.close()
    drawn = lit(bot.lamps["lamp"].light(clock + 9)).astype(int)
    print(f"largest difference of a channel: {np.abs(seen - drawn).max()} of 255, width on a phone of 390: {wide}")


if __name__ == "__main__":
    asyncio.run(main())
