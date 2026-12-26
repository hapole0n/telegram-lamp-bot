"""The part of the Telegram Bot API that the bot needs: long polling and sending, with every known way to fail."""

from __future__ import annotations

import asyncio
import json
import logging
import random
import urllib.error
import urllib.request
from collections.abc import Awaitable, Callable

from .bot import Reply

log = logging.getLogger("lampbot.telegram")


class TelegramError(Exception):
    """An answer that is not a result. The text never holds the address, because the token is a part of it."""

    def __init__(self, code: int, reason: str, wait: float = 0.0) -> None:
        super().__init__(f"{code} {reason}" if code else reason)
        self.code, self.wait = code, wait

    @property
    def fatal(self) -> bool:
        """401 and 404 mean a wrong token, waiting does not help."""
        return self.code in (401, 404)


def _call(url: str, payload: dict, timeout: float) -> object:
    request = urllib.request.Request(url, json.dumps(payload).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            data = json.load(answer)
    except urllib.error.HTTPError as error:
        try:
            data = json.load(error)
        except ValueError:
            data = {}
        wait = float((data.get("parameters") or {}).get("retry_after", 0))
        raise TelegramError(error.code, str(data.get("description", ""))[:120], wait) from None
    except (OSError, ValueError) as error:  # no network, a reset connection, half of an answer
        raise TelegramError(0, type(error).__name__) from None
    return data["result"]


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
        self.outbox: asyncio.Queue[Reply] = asyncio.Queue(200)

    async def call(self, method: str, payload: dict | None = None, timeout: float = 15) -> object:
        return await asyncio.to_thread(_call, self._url + method, payload or {}, timeout)

    async def updates(self) -> list[dict]:
        """New messages. The offset confirms the previous ones, so none is lost or repeated."""
        payload: dict = {"timeout": self.poll, "allowed_updates": ["message"]}
        if self.offset is not None:
            payload["offset"] = self.offset
        found: list[dict] = await self.call("getUpdates", payload, self.poll + 10)
        if found:
            self.offset = found[-1]["update_id"] + 1
        return found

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
        """Queue an answer. When Telegram is away for long, the newest answers are dropped, not the memory of the computer."""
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
