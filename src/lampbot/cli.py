"""Command line: lampbot demo, run, chats, check, say."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import errno
import logging
import os
import re
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import NoReturn, TypeVar
from zoneinfo import ZoneInfo

from .access import Access
from .backends import Backend, Rest, Virtual, Wled, address
from .bot import Bot
from .grammar import NotUnderstood, parse, plain, reserved
from .lamp import Lamp
from .page import Page
from .plan import Plan
from .run import clockwork, serve
from .telegram import Telegram, TelegramError, hide
from .words import explain

T = TypeVar("T")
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
        elif kind in ("wled", "rest") and url:
            try:
                key = os.environ.get("LAMPBOT_REST_KEY", "")
                table[name] = Wled({name: url}) if kind == "wled" else Rest(url, key)
            except ValueError as error:
                raise SystemExit(f"{spec}: {error}") from None
        else:
            raise SystemExit(f"{spec}: use NAME=virtual, NAME=wled:URL or NAME=rest:URL")
    return Mixed(table)


def token() -> str:
    """The token comes from the environment or from a file that nobody else can read, never from the command line."""
    value = os.environ.get("LAMPBOT_TOKEN", "").strip() or _token_file()
    if not re.fullmatch(r"\d+:[A-Za-z0-9_-]+", value, re.ASCII):  # the value itself stays out of the sentence
        raise SystemExit("this does not look like a token of BotFather, which is one line: a number, a colon, letters")
    return value


def _token_file() -> str:
    name = os.environ.get("LAMPBOT_TOKEN_FILE", "")
    if not name:
        raise SystemExit("set LAMPBOT_TOKEN or LAMPBOT_TOKEN_FILE")
    file = Path(name)
    try:
        if os.name == "posix" and file.stat().st_mode & 0o077:
            raise SystemExit(f"{file} can be read by other users, run: chmod 600 {file}")
        return file.read_text(encoding="utf-8").strip()
    except (OSError, ValueError):  # without the name, because somebody may have put the token itself there
        raise SystemExit("LAMPBOT_TOKEN_FILE has to be the name of a text file that you can read") from None


def client(path: Path | None = None) -> Telegram:
    """LAMPBOT_API is the address of another Bot API server: one of your own, or the stand-in of the tests.

    The numbers of the updates are kept in path."""
    try:
        base = address(os.environ.get("LAMPBOT_API") or "https://api.telegram.org")
    except ValueError:
        raise SystemExit("LAMPBOT_API has to be an address with http:// or https://") from None
    return Telegram(token(), base, path=path)


async def open_page(bot: Bot, host: str, port: int) -> asyncio.Server:
    """The page comes first, so a port that is taken is known before anything else happens."""
    try:
        return await Page(bot).start(host, port)
    except OSError as error:
        reason = "the port is in use" if error.errno == errno.EADDRINUSE else error.strerror or type(error).__name__
        raise SystemExit(f"the page cannot open on {host}:{port}, {reason}. Try another --port or --host") from None


async def real(bot: Bot, telegram: Telegram, host: str, port: int, pair: bool) -> None:
    """The bot with Telegram, port 0 leaves the page out."""
    more = [(await open_page(bot, host, port)).serve_forever()] if port else []
    if pair or not bot.access.chats:
        bot.access.new_code(time.time())
    await serve(bot, telegram, *more)


async def demo(bot: Bot, host: str, port: int) -> None:
    """Chat in the terminal until the input ends. A thread reads it, so Ctrl+C does not wait for the next line."""
    bot.access.chats.add(HERE)
    server = await open_page(bot, host, port)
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
    parts = [asyncio.create_task(x) for x in (chat(), server.serve_forever(), clockwork(bot, None))]
    done, rest = await asyncio.wait(parts, return_when=asyncio.FIRST_COMPLETED)
    for task in rest:
        task.cancel()
    for task in done:
        task.result()


def chats(state: Path, remove: int | None) -> int:
    """Show who is allowed, or take the access of one chat away."""
    access = damaged(state / "chats.json", Access)
    if remove is not None:
        if not access.remove(remove):
            print(f"Chat {remove} is not on the list.")
            return 1
        print(f"Chat {remove} may not switch the lamp any more. A running program knows it at once.")
        return 0
    print("\n".join(map(str, sorted(access.chats))) or "No chat is allowed.")
    return 0


def damaged(file: Path, load: Callable[..., T], *more: object) -> T:
    """Read a file of the program, or say in one sentence that it is damaged."""
    try:
        return load(file, *more)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise SystemExit(f"{file} is damaged or cannot be read. Move it away and start again.") from None


def build(a: argparse.Namespace) -> Bot:
    """The bot out of the options. The demo keeps everything in the memory, so it never meets the real plan."""
    specs = a.lamp or ["lamp=virtual"]
    backend = lamps(specs)
    try:
        ZoneInfo(a.zone)
    except (KeyError, ValueError, OSError):
        raise SystemExit(f"{a.zone}: there is no such time zone, write it like Europe/Warsaw") from None
    if a.command == "demo":
        access, plan = Access(), Plan(None, a.zone)
    else:
        try:
            a.state.mkdir(mode=0o700, parents=True, exist_ok=True)
        except OSError as error:
            raise SystemExit(f"the folder {a.state} cannot be made: {error.strerror}") from None
        access, plan = damaged(a.state / "chats.json", Access), damaged(a.state / "plan.json", Plan, a.zone)
    return Bot([x.partition("=")[0] for x in specs], backend, access, plan)


class Parser(argparse.ArgumentParser):
    """Somebody may paste the token behind the command, and the error repeats what was written."""

    def error(self, message: str) -> NoReturn:
        super().error(hide(message))


def options() -> Parser:
    p = Parser(prog="lampbot", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    state = {"type": Path, "default": Path.home() / ".lampbot", "help": "folder for the plan and the list of chats"}
    demo_, run_ = (
        sub.add_parser("demo", help="lamp in the browser, chat in the terminal, no Telegram, nothing is saved"),
        sub.add_parser("run", help="the real bot"),
    )
    for s in (demo_, run_):
        s.add_argument(
            "--lamp", action="append", metavar="NAME=KIND[:URL]", help="virtual, wled:URL or rest:URL, may be repeated"
        )
        off = "" if s is demo_ else ", 0 switches it off"
        s.add_argument("--port", type=int, default=8095, help="page with the lamp" + off)
        s.add_argument("--host", default="127.0.0.1", help="0.0.0.0 shows the page to the whole network")
        s.add_argument("--zone", default="Europe/Warsaw", help="time zone for orders like: off at 23:15")
    run_.add_argument("--state", **state)
    run_.add_argument("--pair", action="store_true", help="show a code for one more chat")
    s = sub.add_parser("chats", help="show the numbers of the allowed chats, or take one off the list")
    s.add_argument("--state", **state)
    s.add_argument("--remove", type=int, metavar="NUMBER", help="this chat may not switch the lamp any more")
    sub.add_parser("check", help="ask Telegram whether the token works")
    s = sub.add_parser("say", help="show how a text is understood")
    s.add_argument("text", nargs="+")
    return p


def check() -> int:
    telegram = client()
    try:
        me = asyncio.run(telegram.call("getMe"))
    except TelegramError as error:
        print(f"Telegram says: {error}")
        return 1
    if not isinstance(me, dict) or not isinstance(me.get("username"), str):
        print("Telegram says: strange answer, no name of a bot")
        return 1
    print(f"The token works: https://t.me/{telegram.clean(me['username'])}")
    return 0


def main(argv: list[str] | None = None) -> int:
    a = options().parse_args(argv)
    if a.command == "say":
        try:
            print(parse(" ".join(a.text)))
        except NotUnderstood as error:
            print(explain(error, "en"))
            return 1
        return 0
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    if a.command == "check":
        return check()
    if a.command == "chats":
        return chats(a.state, a.remove)
    if not (1 if a.command == "demo" else 0) <= a.port <= 65535:
        raise SystemExit(f"--port {a.port}: the page of the demo needs a port from 1 to 65535, with run also 0")
    bot = build(a)
    try:
        if a.command == "demo":
            asyncio.run(demo(bot, a.host, a.port))
        else:
            asyncio.run(real(bot, client(a.state / "updates.json"), a.host, a.port, a.pair))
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
