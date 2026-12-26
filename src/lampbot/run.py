"""Clock, network and bot put together."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable

from .bot import Bot, Reply
from .telegram import Telegram

log = logging.getLogger("lampbot")
OLD = 60.0  # messages that waited longer while the bot was off are not carried out


def handler(bot: Bot, telegram: Telegram, clock: Callable[[], float] = time.time) -> Callable[[dict], None]:
    """Function that turns one update into an answer in the queue."""

    def handle(update: dict) -> None:
        try:  # one message must not stop the bot, and Telegram would send it again after a restart
            reply = answer(update)
            if reply:
                telegram.put(reply)
        except Exception as error:
            log.error("an update failed: %s", type(error).__name__)

    def answer(update: dict) -> Reply | None:
        message = update.get("message") or {}
        chat, text = message.get("chat") or {}, message.get("text")
        if chat.get("type") != "private" or type(chat.get("id")) is not int or not isinstance(text, str):
            return None
        now = clock()
        if not now - message.get("date", now) <= OLD:
            log.info("an old message from chat %d was left out", chat["id"])
            return None
        return bot.message(chat["id"], text, now)

    return handle


async def clockwork(
    bot: Bot, telegram: Telegram | None, clock: Callable[[], float] = time.time, step: float = 0.5
) -> None:
    """Looks twice a second whether a planned order is due."""
    while True:
        try:
            for reply in bot.tick(clock()):
                if telegram:
                    telegram.put(reply)
        except Exception as error:  # the clock goes on
            log.error("the clock failed: %s", type(error).__name__)
        await asyncio.sleep(step)


async def serve(bot: Bot, telegram: Telegram, *more) -> None:
    """Runs until one part fails for good or the program is stopped."""
    async with asyncio.TaskGroup() as group:
        group.create_task(telegram.receive(handler(bot, telegram)))
        group.create_task(telegram.deliver())
        group.create_task(clockwork(bot, telegram))
        for coroutine in more:
            group.create_task(coroutine)
