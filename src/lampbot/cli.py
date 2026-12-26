"""Command line: lampbot demo, run, check, say."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os
import re
import sys
import threading
import time
from pathlib import Path

from .access import Access
from .backends import Backend, Rest, Virtual, Wled
from .bot import Bot
from .grammar import NotUnderstood, parse, plain, reserved
from .lamp import Lamp
from .page import Page
from .plan import Plan
from .run import clockwork, serve
from .telegram import Telegram, TelegramError
from .words import explain

HERE = 1  # number of the chat in the terminal


class Mixed:
    """Every lamp has its own kind of hardware."""

    def __init__(self, table: dict[str, Backend]) -> None:
        self.table = table

    def apply(self, name: str, lamp: Lamp, now: float) -> None:
        self.table[name].apply(name, lamp, now)


def lamps(specs: list[str]) -> Mixed:
    """desk=virtual, kitchen=wled:http://wled-kitchen.local, hall=rest:http://127.0.0.1:9000"""
    table: dict[str, Backend] = {}
    for spec in specs:
        name, _, kind = spec.partition("=")
        kind, _, url = (kind or "virtual").partition(":")
        if not re.fullmatch("[a-z_]+", plain(name)) or reserved(name):
            raise SystemExit(f"{name}: a lamp needs one word of letters that is not an order, for example desk")
        if name in table:
            raise SystemExit(f"{name}: two lamps with one name")
        if kind == "virtual":
            table[name] = Virtual()
        elif kind == "wled" and url:
            table[name] = Wled({name: url})
        elif kind == "rest" and url:
            table[name] = Rest(url, os.environ.get("LAMPBOT_REST_KEY", ""))
        else:
            raise SystemExit(f"{spec}: use NAME=virtual, NAME=wled:URL or NAME=rest:URL")
    return Mixed(table)


def token() -> str:
    """The token comes from the environment or from a file that nobody else can read, never from the command line."""
    if value := os.environ.get("LAMPBOT_TOKEN", "").strip():
        return value
    if path := os.environ.get("LAMPBOT_TOKEN_FILE", ""):
        file = Path(path)
        if not file.is_file():
            raise SystemExit(f"there is no file {file}")
        if os.name == "posix" and file.stat().st_mode & 0o077:
            raise SystemExit(f"{file} can be read by other users, run: chmod 600 {file}")
        return file.read_text(encoding="utf-8").strip()
    raise SystemExit("set LAMPBOT_TOKEN or LAMPBOT_TOKEN_FILE")


def client() -> Telegram:
    """LAMPBOT_API is the address of another Bot API server: one of your own, or the stand-in of the tests."""
    return Telegram(token(), os.environ.get("LAMPBOT_API", "https://api.telegram.org").rstrip("/"))


async def demo(bot: Bot, host: str, port: int) -> None:
    """Chat in the terminal until the input ends. A thread reads it, so Ctrl+C does not wait for the next line."""
    bot.access.chats.add(HERE)
    print(f"The lamp is on http://{host}:{port}. Write orders here, help shows examples, Ctrl+C ends.", flush=True)
    lines: asyncio.Queue[str] = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def read() -> None:
        with contextlib.suppress(RuntimeError):  # the loop is closed, the program ends
            for line in sys.stdin:
                loop.call_soon_threadsafe(lines.put_nowait, line)
            loop.call_soon_threadsafe(lines.put_nowait, "")

    async def chat() -> None:
        while text := await lines.get():
            reply = bot.message(HERE, text, time.time())
            if reply:
                print(reply.text, flush=True)

    threading.Thread(target=read, daemon=True).start()
    parts = [asyncio.create_task(x) for x in (chat(), Page(bot).serve(host, port), clockwork(bot, None))]
    done, rest = await asyncio.wait(parts, return_when=asyncio.FIRST_COMPLETED)
    for task in rest:
        task.cancel()
    for task in done:
        task.result()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="lampbot", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    for name, text in (("demo", "lamp in the browser, chat in the terminal, no Telegram"), ("run", "the real bot")):
        s = sub.add_parser(name, help=text)
        s.add_argument(
            "--lamp", action="append", metavar="NAME=KIND[:URL]", help="virtual, wled:URL or rest:URL, may be repeated"
        )
        s.add_argument(
            "--state", type=Path, default=Path.home() / ".lampbot", help="folder for the plan and the list of chats"
        )
        s.add_argument("--port", type=int, default=8095, help="page with the lamp, 0 switches it off")
        s.add_argument("--host", default="127.0.0.1", help="0.0.0.0 shows the page to the whole network")
        s.add_argument("--zone", default="Europe/Warsaw", help="time zone for orders like: off at 23:15")
    s.add_argument("--pair", action="store_true", help="show a code for one more chat")
    sub.add_parser("check", help="ask Telegram whether the token works")
    s = sub.add_parser("say", help="show how a text is understood")
    s.add_argument("text", nargs="+")
    a = p.parse_args(argv)
    if a.command == "say":
        try:
            print(parse(" ".join(a.text)))
        except NotUnderstood as error:
            print(explain(error, "en"))
            return 1
        return 0
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    if a.command == "check":
        try:
            me = asyncio.run(client().call("getMe"))
        except TelegramError as error:
            print(f"Telegram says: {error}")
            return 1
        print(f"The token works: https://t.me/{me['username']}")
        return 0
    a.state.mkdir(mode=0o700, parents=True, exist_ok=True)
    specs = a.lamp or ["lamp=virtual"]
    backend = lamps(specs)
    bot = Bot(
        [x.partition("=")[0] for x in specs],
        backend,
        Access(a.state / "chats.json"),
        Plan(a.state / "plan.json", a.zone),
    )
    try:
        if a.command == "demo":
            bot.access.path = None
            asyncio.run(demo(bot, a.host, a.port or 8095))
        else:
            telegram = client()
            if a.pair or not bot.access.chats:
                bot.access.new_code(time.time())
            asyncio.run(serve(bot, telegram, *([Page(bot).serve(a.host, a.port)] if a.port else [])))
    except KeyboardInterrupt:
        print()
    except BaseExceptionGroup as group:
        ours, other = group.split((TelegramError, KeyboardInterrupt))
        if other:
            raise
        failed = ours.subgroup(TelegramError)
        if failed:
            print(f"Stopped: {failed.exceptions[0]}")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
