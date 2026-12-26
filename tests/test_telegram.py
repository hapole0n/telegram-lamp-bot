"""The whole program against a Bot API on localhost, over real HTTP."""

import asyncio
import json
import logging
import re
import socket
import threading
import time

import pytest
from fake_telegram import TOKEN

from lampbot.access import Access
from lampbot.backends import LampError, Rest, Virtual, Wled
from lampbot.bot import Bot
from lampbot.run import clockwork, serve
from lampbot.telegram import Telegram, TelegramError


def play(fake, script, until, timeout=8.0, token=TOKEN, chats=(5,), backend=None):
    """Run the bot while script writes messages, stop when until() is true."""
    naps = []

    async def nap(seconds):
        naps.append(seconds)
        await asyncio.sleep(0.01)

    async def main():
        bot = Bot(["desk"], backend or Virtual(), Access(show=lambda s: None))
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


def ok(result):
    body = json.dumps({"ok": True, "result": result}).encode()
    return b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n%s" % (len(body), body)


def body(text, code=200):
    raw = text.encode()
    return b"HTTP/1.1 %d X\r\nContent-Length: %d\r\n\r\n%s" % (code, len(raw), raw)


BROKEN = {
    "shorter than its length": b'HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n{"ok":true,"result":[',
    "no HTTP": b"hello\r\n\r\n",
    "nothing": b"",
    "endless line": b"HTTP/1.1 200 " + b"x" * 70000 + b"\r\n\r\n",
    "broken chunks": b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\nzz\r\n",
    "no result": body('{"ok":true}'),
    "HTML": body("<html>"),
    "not UTF-8": b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n\xff\xfe",
    "very deep": body("[" * 200000),
    "error with a list": body("[]", 500),
    "error with HTML": body("<html>", 502),
    "a 404 that is not from Telegram": body("<html>", 404),
    "error without a number": body('{"ok":false}', 500),
    "parameters as a list": body('{"ok":false,"error_code":429,"parameters":[1]}', 429),
    "pause as a word": body('{"ok":false,"error_code":429,"parameters":{"retry_after":"soon"}}', 429),
    "pause without end": body('{"ok":false,"error_code":429,"parameters":{"retry_after":1e999}}', 429),
    "pause as a huge number": body('{"ok":false,"error_code":429,"parameters":{"retry_after":1%s}}' % ("0" * 400), 429),
    "pause that is no number": body('{"ok":false,"error_code":429,"parameters":{"retry_after":NaN}}', 429),
    "redirect to a file": b"HTTP/1.1 302 X\r\nLocation: file:///etc/passwd\r\nContent-Length: 0\r\n\r\n",
    "result is a number": ok(7),
    "result is an object": ok({"a": 1}),
    "updates of the wrong kind": ok([None, 7, "x", {}, {"update_id": "1"}, {"update_id": True}, {"update_id": -5}]),
}


class Raw:
    """Gives the first answers byte for byte, after that one good order and then silence."""

    def __init__(self, first, then):
        self.socket, self.first, self.then = socket.create_server(("127.0.0.1", 0)), list(first), then
        self.url = f"http://127.0.0.1:{self.socket.getsockname()[1]}"
        self.sent = []
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while True:
            try:
                client, _ = self.socket.accept()
            except OSError:
                return
            with client:
                data = b""
                while b"\r\n\r\n" not in data:
                    data += client.recv(65536)
                head, _, rest = data.partition(b"\r\n\r\n")
                length = int(re.search(rb"(?i)content-length: (\d+)", head).group(1))
                while len(rest) < length:
                    rest += client.recv(65536)
                if b"/sendMessage" in head:
                    self.sent.append(json.loads(rest))
                    client.sendall(ok({}))
                elif self.first:
                    client.sendall(self.first.pop(0))
                else:
                    good, self.then = self.then, []
                    client.sendall(ok(good))
                    time.sleep(0 if good else 0.05)

    def close(self):
        self.socket.close()


def order(number, text="on", **more):
    chat = {"id": 5, "type": "private"}
    return {"update_id": number, "message": {"date": int(time.time()), "chat": chat, "text": text, **more}}


@pytest.mark.parametrize("answer", BROKEN.values(), ids=BROKEN.keys())
def test_no_answer_of_telegram_stops_the_bot(answer, caplog):
    raw = Raw([answer], [order(1)])
    _, naps = play(raw, lambda: None, lambda: raw.sent)
    raw.close()
    assert [m["text"] for m in raw.sent] == ["desk: on, 60%"], "the next good answer works"
    assert all(0 <= nap <= 3600 for nap in naps)
    assert "bot123" not in caplog.text and TOKEN not in caplog.text


ODD = {
    "date as a word": order(1, date="x"),
    "date is no number": order(1, date=float("nan")),
    "message is a list": {"update_id": 1, "message": [1]},
    "message is a number": {"update_id": 1, "message": 7},
    "chat is a list": {"update_id": 1, "message": {"chat": [5], "text": "on"}},
    "chat number as a word": order(1, chat={"id": "5", "type": "private"}),
    "text is a list": order(1, text=["on"]),
    "half of a letter": order(1, text="\ud800"),
}


@pytest.mark.parametrize("update", ODD.values(), ids=ODD.keys())
def test_no_update_stops_the_bot(update):
    raw = Raw([], [update, order(2, "blue")])
    bot, _ = play(raw, lambda: None, lambda: any("colour" in m["text"] for m in raw.sent))
    raw.close()
    assert raw.sent[-1]["text"] == "desk: colour #006eff"
    assert bot.lamps["desk"].brightness == 60


def test_repeated_update_is_carried_out_once():
    """The same number in one answer, in later answers, and beside a new one."""
    first = order(1000, "darker 20")
    raw = Raw([ok([first, first]), ok([first]), ok([first, first])], [first, order(1001, "status")])
    _, naps = play(raw, lambda: None, lambda: len(raw.sent) > 1)
    raw.close()
    assert [m["text"] for m in raw.sent] == ["desk: 40%", "desk: on, 40%, #ffffff"]
    assert len(naps) >= 2, "a pause when nothing is new, so the bot does not ask at full speed"


def test_smaller_numbers_after_a_quiet_week():
    """Telegram may start again with any number, such a message is new."""
    raw = Raw([ok([order(5000, "on")])], [order(17, "blue")])
    play(raw, lambda: None, lambda: len(raw.sent) > 1)
    raw.close()
    assert [m["text"] for m in raw.sent] == ["desk: on, 60%", "desk: colour #006eff"]


def test_number_is_on_the_disk_before_the_order_is_carried_out(tmp_path):
    """One by one, so that a crash in the middle of an answer with several orders does not lose the later ones."""
    file, seen = tmp_path / "updates.json", []

    def handle(update):
        seen.append((update["update_id"], json.loads(file.read_text())))
        if len(seen) == 2:
            raise KeyboardInterrupt

    raw = Raw([ok([order(7), order(8), order(9)])], [])
    with pytest.raises(KeyboardInterrupt):
        asyncio.run(Telegram(TOKEN, raw.url, path=file).receive(handle))
    raw.close()
    assert seen == [(7, [7]), (8, [7, 8])]
    assert list(Telegram(TOKEN, raw.url, path=file).seen) == [7, 8]


def test_numbers_that_cannot_be_saved_do_not_stop_the_bot(tmp_path, caplog):
    client = Telegram(TOKEN, "http://127.0.0.1:1", path=tmp_path / "gone" / "updates.json")
    for number in range(1200):
        client.remember(number)
    assert list(client.seen) == list(range(200, 1200)), "the last 1,000 stay in the memory"
    assert "was not saved: FileNotFoundError" in caplog.text


@pytest.mark.parametrize("kind", ["shorter than its length", "no HTTP", "nothing", "very deep", "broken chunks"])
def test_lamp_that_answers_nonsense(kind, telegram):
    raw = Raw([BROKEN[kind]] * 50, [])
    backend = Wled({"desk": raw.url})
    with pytest.raises(LampError):
        backend.apply("desk", Bot(["desk"], Virtual(), Access()).lamps["desk"], 0)
    play(telegram, lambda: telegram.write(5, "on in 1 s"), lambda: len(telegram.sent) > 1, backend=backend)
    raw.close()
    assert telegram.sent[1]["text"] == "desk does not answer. I will not repeat this order."


@pytest.mark.parametrize("url", ["foo", "ftp://a", "http://", "http://a b", "http://a:x", "http://a\nb"])
def test_address_that_no_lamp_can_have(url):
    for kind in (Rest, lambda u: Wled({"desk": u})):
        with pytest.raises(ValueError):
            kind(url)


def test_clock_goes_on_after_a_failure(monkeypatch):
    calls = []

    def tick(self, now):
        calls.append(now)
        raise RuntimeError

    monkeypatch.setattr(Bot, "tick", tick)

    async def main():
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(clockwork(Bot(["desk"], Virtual(), Access()), None, step=0.01), 0.3)

    asyncio.run(main())
    assert len(calls) > 3


@pytest.mark.parametrize("base", ["http://127.0.0.1:1", "nonsense", "http://a b"])
@pytest.mark.parametrize("token", [TOKEN, "123456:TEST part", "123456:TEST\npart", "123456:TĘST"])
def test_error_of_the_network_never_holds_the_token(token, base):
    """Not in the text and not in the errors behind it, which a traceback would show."""
    with pytest.raises(TelegramError) as error:
        asyncio.run(Telegram(token, base).call("getMe"))
    assert error.value.__context__ is None and error.value.__cause__ is None
    assert "TEST" not in str(error.value) and "part" not in str(error.value)


@pytest.mark.parametrize("part", [f"bot{TOKEN}", TOKEN.partition(":")[2]], ids=["whole", "after the colon"])
def test_description_with_the_token_is_cleaned(telegram, part):
    telegram.errors["getUpdates"] = [(400, {"description": f"no /{part}/getUpdates\n\x1b[31m here"})]
    with pytest.raises(TelegramError) as error:
        asyncio.run(Telegram(TOKEN, telegram.url).call("getUpdates"))
    assert str(error.value) == f"400 no /{'bot' if part.startswith('bot') else ''}(token)/getUpdates [31m here"
