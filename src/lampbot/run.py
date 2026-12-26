"""Clock, network and bot put together."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable

from .bot import Bot
from .telegram import Telegram

log = logging.getLogger("lampbot")
OLD = 60.0  # messages that waited longer while the bot was off are not carried out


def handler(bot: Bot, telegram: Telegram, clock: Callable[[], float] = time.time) -> Callable[[dict], None]:
    """Function that turns one update into an answer in the queue."""

    def handle(update: dict) -> None:
        message = update.get("message") or {}
        chat, text = message.get("chat") or {}, message.get("text")
        if chat.get("type") != "private" or not isinstance(chat.get("id"), int) or not isinstance(text, str):
            return
        now = clock()
        if now - message.get("date", now) > OLD:
            log.info("an old message from chat %d was left out", chat["id"])
            return
        try:
            reply = bot.message(chat["id"], text, now)
        except (
            Exception
        ) as error:  # one message must not stop the bot, and Telegram would send it again after a restart
            log.error("a message from chat %d failed: %s", chat["id"], type(error).__name__)
            return
        if reply:
            telegram.put(reply)

    return handle


async def clockwork(
    bot: Bot, telegram: Telegram | None, clock: Callable[[], float] = time.time, step: float = 0.5
) -> None:
    """Looks twice a second whether a planned order is due."""
    while True:
        for reply in bot.tick(clock()):
            if telegram:
                telegram.put(reply)
        await asyncio.sleep(step)


async def serve(bot: Bot, telegram: Telegram, *more) -> None:
    """Runs until one part fails for good or the program is stopped."""
    async with asyncio.TaskGroup() as group:
        group.create_task(telegram.receive(handler(bot, telegram)))
        group.create_task(telegram.deliver())
        group.create_task(clockwork(bot, telegram))
        for coroutine in more:
            group.create_task(coroutine)
