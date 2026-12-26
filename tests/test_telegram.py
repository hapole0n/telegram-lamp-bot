"""The whole program against a Bot API on localhost, over real HTTP."""

import asyncio
import logging
import time

import pytest
from fake_telegram import TOKEN

from lampbot.access import Access
from lampbot.backends import Virtual
from lampbot.bot import Bot
from lampbot.run import serve
from lampbot.telegram import Telegram, TelegramError


def play(fake, script, until, timeout=8.0, token=TOKEN, chats=(5,)):
    """Run the bot while script writes messages, stop when until() is true."""
    naps = []

    async def nap(seconds):
        naps.append(seconds)
        await asyncio.sleep(0.01)

    async def main():
        bot = Bot(["desk"], Virtual(), Access(show=lambda s: None))
        bot.access.chats.update(chats)
        task = asyncio.create_task(serve(bot, Telegram(token, fake.url, poll=1, sleep=nap)))
        script()
        end = time.monotonic() + timeout
        while not until() and not task.done() and time.monotonic() < end:
            await asyncio.sleep(0.02)
        if task.done():
            task.result()
        task.cancel()
        return bot

    return asyncio.run(main()), naps


def test_message_to_light(telegram):
    bot, _ = play(
        telegram, lambda: (telegram.write(5, "on"), telegram.write(5, "warm")), lambda: len(telegram.sent) == 2
    )
    assert [m["text"] for m in telegram.sent] == ["desk: on, 60%", "desk: colour #ffb347"]
    assert bot.lamps["desk"].light(time.time()) == (153, 107, 43)
    assert max(x for x in telegram.offsets if x) == 1002, "handled messages are confirmed"


def test_only_private_and_fresh_messages(telegram):
    def script():
        telegram.write(5, "on", kind="group")
        telegram.write(5, "on", age=3600)
        telegram.write(5, "blue")

    play(telegram, script, lambda: telegram.sent)
    assert [m["text"] for m in telegram.sent] == ["desk: colour #006eff"]


def test_failures_of_the_network(telegram):
    telegram.errors["getUpdates"] = [(502, {}), (0, {}), (429, {"parameters": {"retry_after": 17}}), (409, {})]
    telegram.errors["sendMessage"] = [(500, {}), (429, {"parameters": {"retry_after": 3}})]
    _, naps = play(telegram, lambda: telegram.write(5, "on"), lambda: telegram.sent)
    assert len(telegram.sent) == 1, "the answer arrives once"
    assert 17 in naps and 3 in naps, "the pause that Telegram asks for is kept"


def test_person_who_blocked_the_bot_does_not_stop_it(telegram):
    telegram.errors["sendMessage"] = [(403, {})]
    play(telegram, lambda: (telegram.write(5, "on"), telegram.write(5, "off")), lambda: telegram.sent)
    assert [m["text"] for m in telegram.sent] == ["desk: off"]


def test_wrong_token_stops_the_program(telegram):
    with pytest.raises(ExceptionGroup) as error:
        play(telegram, lambda: None, lambda: False, token="1:wrong")
    assert isinstance(error.value.exceptions[0], TelegramError)


def test_token_is_never_written_to_the_log(telegram, caplog):
    caplog.set_level(logging.DEBUG)
    telegram.errors["getUpdates"] = [(500, {"description": "x"}), (0, {}), (404, {})]
    with pytest.raises(ExceptionGroup) as error:
        play(telegram, lambda: telegram.write(99, "hello"), lambda: False)
    text = caplog.text + repr(error.value.exceptions) + str(error.value.exceptions[0].__context__)
    assert TOKEN not in text and "bot123" not in text


def test_a_failure_inside_the_bot_does_not_stop_it(telegram, monkeypatch, caplog):
    real = Bot.message

    def message(self, chat, text, now):
        if text == "boom":
            raise RuntimeError("private text")
        return real(self, chat, text, now)

    monkeypatch.setattr(Bot, "message", message)
    play(telegram, lambda: (telegram.write(5, "boom"), telegram.write(5, "on")), lambda: telegram.sent)
    assert [m["text"] for m in telegram.sent] == ["desk: on, 60%"]
    assert "RuntimeError" in caplog.text and "private text" not in caplog.text
