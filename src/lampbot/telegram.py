"""The part of the Telegram Bot API that the bot needs: long polling and sending, with every known way to fail."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import random
import re
import threading
import urllib.error
import urllib.request
from collections.abc import Awaitable, Callable
from pathlib import Path

from .bot import Reply

log = logging.getLogger("lampbot.telegram")
LONGEST = 3600  # seconds, a longer pause is not believed
REMEMBER = 1000  # numbers of updates


class TelegramError(Exception):
    """An answer that is not a result. The text never holds the address, because the token is a part of it."""

    def __init__(self, code: int, reason: str, wait: float = 0.0) -> None:
        super().__init__(f"{code} {reason}" if code else reason)
        self.code, self.wait = code, wait

    @property
    def fatal(self) -> bool:
        """401 and 404 mean a wrong token, waiting does not help."""
        return self.code in (401, 404)


TOKEN = re.compile(r"\d+(?::|%3[Aa])[A-Za-z0-9_-]+")


def hide(text: str) -> str:
    """The text on one line, without anything that looks like a token."""
    return TOKEN.sub("(token)", " ".join("".join(c if c.isprintable() else " " for c in text).split()))


def _post(url: str, payload: dict, timeout: float) -> tuple[int, object]:
    """Status and JSON of the answer. The body of a refusal is read too, None when it is no JSON."""
    request = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            return answer.status, json.load(answer)
    except urllib.error.HTTPError as error:
        with contextlib.suppress(Exception), error:
            return error.code, json.load(error)
        return error.code, None


def _call(url: str, payload: dict, timeout: float, clean: Callable[[str], str]) -> object:
    status, data, broken = 0, None, ""
    try:
        status, data = _post(url, payload, timeout)
    except Exception as error:  # no network, half of an answer, no HTTP at all: the text may hold the address
        broken = type(error).__name__
    if broken:  # raised out here, so that the first error with the address does not hang on this one
        raise TelegramError(0, broken)
    if not isinstance(data, dict):
        raise TelegramError(0, f"strange answer, HTTP {status}")
    if data.get("ok") is True and "result" in data:
        return data["result"]
    code = data.get("error_code")
    if data.get("ok") is not False or type(code) is not int:  # not from Telegram, so a 404 says nothing on the token
        raise TelegramError(0, f"strange answer, HTTP {status}")
    parameters = data.get("parameters")
    wait = parameters.get("retry_after") if isinstance(parameters, dict) else 0
    raise TelegramError(
        code,
        clean(str(data.get("description", "")))[:120],
        float(min(max(wait, 0), LONGEST)) if type(wait) in (int, float) and wait == wait else 0.0,
    )


class Telegram:
    """Client for one bot."""

    def __init__(
        self,
        token: str,
        base: str = "https://api.telegram.org",
        poll: int = 30,
        sleep: Callable[[float], Awaitable] = asyncio.sleep,
        path: Path | None = None,
    ) -> None:
        self._url, self.poll, self.sleep = f"{base}/bot{token}/", poll, sleep
        self._secret = token.partition(":")[2]
        self.offset: int | None = None
        self.path = path
        self.seen: dict[int, None] = dict.fromkeys(self._read())
        self.outbox: asyncio.Queue[Reply] = asyncio.Queue(200)

    async def call(self, method: str, payload: dict | None = None, timeout: float = 15) -> object:
        """One request in a thread of its own. The end of the program does not wait for it, as it would with a pool."""
        loop = asyncio.get_running_loop()
        done: asyncio.Future = loop.create_future()

        def finish(result: object, error: Exception | None) -> None:
            if done.done():  # cancelled in the meantime
                return
            if error:
                done.set_exception(error)
            else:
                done.set_result(result)

        def work() -> None:
            result, failed = None, None
            try:
                result = _call(self._url + method, payload or {}, timeout, self.clean)
            except Exception as error:
                failed = error
            with contextlib.suppress(RuntimeError):  # the loop is closed, the program ends
                loop.call_soon_threadsafe(finish, result, failed)

        threading.Thread(target=work, daemon=True).start()
        return await done

    def clean(self, text: str) -> str:
        """One line without the token, also when only the part after the colon is there."""
        text = hide(text)
        return text.replace(self._secret, "(token)") if self._secret else text

    def _read(self) -> list[int]:
        """The numbers of the last run. A file that is damaged counts as empty."""
        try:
            found = json.loads(self.path.read_text(encoding="utf-8")) if self.path else []
            if not isinstance(found, list) or any(type(x) is not int for x in found):
                raise ValueError("not a list of numbers")
        except FileNotFoundError:
            return []
        except (OSError, ValueError, RecursionError):
            log.warning("%s is damaged or cannot be read, the numbers of the last updates start again", self.path)
            return []
        return found[-REMEMBER:]

    def remember(self, number: int) -> None:
        """Note an update before it is carried out, so that a restart does not carry it out again."""
        self.seen[number] = None
        self.seen = dict.fromkeys([*self.seen][-REMEMBER:])
        if not self.path:
            return
        part = self.path.with_suffix(".part")
        try:
            part.write_text(json.dumps([*self.seen]), encoding="utf-8")
            part.chmod(0o600)
            os.replace(part, self.path)
        except OSError as error:  # a full disk must not stop the orders
            log.error("the number of an update was not saved: %s", type(error).__name__)

    async def updates(self) -> list[dict]:
        """New messages. The offset confirms the previous ones, and what comes a second time all the same is left out.

        A number is compared with the last ones and not with the offset, because after a quiet week Telegram may go on
        with smaller numbers."""
        payload: dict = {"timeout": self.poll, "allowed_updates": ["message"]}
        if self.offset is not None:
            payload["offset"] = self.offset
        found = await self.call("getUpdates", payload, self.poll + 10)
        if not isinstance(found, list):
            raise TelegramError(0, "strange answer, no list of updates")
        numbers: list[int] = []
        fresh: dict[int, dict] = {}
        for update in found:
            number = update.get("update_id") if isinstance(update, dict) else None
            if type(number) is int and 0 <= number < 2**63:
                numbers.append(number)
                if number not in self.seen:
                    fresh.setdefault(number, update)
        if numbers:  # after a restart the known ones are confirmed too, otherwise they would come for ever
            self.offset = max(fresh or numbers) + 1
        if found and not fresh:
            raise TelegramError(0, "nothing new in the answer")  # a pause, otherwise this would go round at full speed
        return [fresh[number] for number in sorted(fresh)]

    async def receive(self, handle: Callable[[dict], None]) -> None:
        """Ask for messages for ever. After a failure the pause doubles up to one minute, with some chance in it."""
        pause = 1.0
        while True:
            try:
                for update in await self.updates():
                    self.remember(update["update_id"])
                    handle(update)
                pause = 1.0
            except TelegramError as error:
                if error.fatal:
                    raise
                wait = error.wait or pause * random.uniform(0.7, 1.3)
                log.warning("getUpdates: %s, next try in %.0f s", error, wait)
                await self.sleep(wait)
                pause = min(pause * 2, 60)

    def put(self, reply: Reply) -> None:
        """Queue an answer. The queue has 200 places, more than that is dropped."""
        try:
            self.outbox.put_nowait(reply)
        except asyncio.QueueFull:
            log.error("the queue of answers is full")

    async def deliver(self) -> None:
        """Send the queue one after another, without holding up the reading of messages."""
        while True:
            reply = await self.outbox.get()
            for attempt in range(6):
                try:
                    await self.send(reply)
                    break
                except TelegramError as error:
                    if error.code in (400, 403):  # the person blocked the bot, or the text is refused
                        log.warning("sendMessage: %s", error)
                        break
                    await self.sleep(error.wait or min(2**attempt, 30))
            self.outbox.task_done()

    async def send(self, reply: Reply) -> None:
        payload: dict = {"chat_id": reply.chat, "text": reply.text, "link_preview_options": {"is_disabled": True}}
        if reply.keyboard:
            payload["reply_markup"] = {
                "keyboard": [[{"text": t} for t in row] for row in reply.keyboard],
                "resize_keyboard": True,
            }
        await self.call("sendMessage", payload)
