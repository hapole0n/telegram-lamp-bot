"""The part of the Telegram Bot API that the bot needs: long polling and sending, with every known way to fail."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import random
import re
import urllib.error
import urllib.request
from collections.abc import Awaitable, Callable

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


def _call(url: str, payload: dict, timeout: float) -> object:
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
        hide(str(data.get("description", "")))[:120],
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
    ) -> None:
        self._url, self.poll, self.sleep = f"{base}/bot{token}/", poll, sleep
        self.offset: int | None = None
        self.seen: dict[int, None] = {}
        self.outbox: asyncio.Queue[Reply] = asyncio.Queue(200)

    async def call(self, method: str, payload: dict | None = None, timeout: float = 15) -> object:
        return await asyncio.to_thread(_call, self._url + method, payload or {}, timeout)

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
        fresh: dict[int, dict] = {}
        for update in found:
            number = update.get("update_id") if isinstance(update, dict) else None
            if type(number) is int and 0 <= number < 2**63 and number not in self.seen:
                fresh.setdefault(number, update)
        if fresh:
            self.offset = max(fresh) + 1
            self.seen = dict.fromkeys([*self.seen, *fresh][-REMEMBER:])
        elif found:
            raise TelegramError(0, "nothing new in the answer")  # a pause, otherwise this would go round at full speed
        return [fresh[number] for number in sorted(fresh)]

    async def receive(self, handle: Callable[[dict], None]) -> None:
        """Ask for messages for ever. After a failure the pause doubles up to one minute, with some chance in it."""
        pause = 1.0
        while True:
            try:
                for update in await self.updates():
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
