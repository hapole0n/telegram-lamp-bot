"""Numbers of the readme, written to results.json. python tools/measure.py"""

from __future__ import annotations

import asyncio
import importlib.util
import itertools
import json
import platform
import random
import statistics
import subprocess
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from fake_telegram import TOKEN, FakeTelegram  # noqa: E402

from lampbot.access import Access  # noqa: E402
from lampbot.backends import Virtual  # noqa: E402
from lampbot.bot import Bot  # noqa: E402
from lampbot.grammar import CLAUSES, COLOURS, EFFECTS, FILLER, SIMPLE, UNITS, NotUnderstood, parse  # noqa: E402
from lampbot.lamp import kelvin  # noqa: E402
from lampbot.run import serve  # noqa: E402
from lampbot.telegram import Telegram  # noqa: E402

LAMPS = ["desk", "kitchen"]


def phrases() -> dict:
    """Every combination of an order, a lamp, a time and a way of writing, compared with the meaning it was made from."""
    orders = [(w, (n, None)) for w, n in SIMPLE.items() if n in ("on", "off", "status", "list", "help")]
    orders += [(w, ("colour", c)) for w, c in COLOURS.items()] + [(w, ("effect", e)) for w, e in EFFECTS.items()]
    orders += [(f"{p}%", ("brightness", p)) for p in (1, 40, 100)] + [("2700K", ("colour", kelvin(2700)))]
    orders += [("#ffb347", ("colour", (255, 179, 71))), ("255 136 0", ("colour", (255, 136, 0)))]
    times = [
        ("", {}),
        ("in 30 minutes", {"delay": 1800}),
        ("za 2 godziny", {"delay": 7200}),
        ("at 23:15", {"clock": (23, 15)}),
        ("codziennie o 7:00", {"clock": (7, 0), "daily": True}),
        ("for 1 h 30 min", {"duration": 5400}),
        ("na 10 minut", {"duration": 600}),
    ]
    right = total = 0
    for (order, meaning), lamp, (words, clause) in itertools.product(orders, ["", *LAMPS], times):
        for text in (f"{lamp} {order} {words}", f"{words} {order} {lamp}", f"/{order} {lamp} {words}".upper()):
            total += 1
            r = parse(text, LAMPS)
            got = {k: getattr(r, k) for k in ("delay", "clock", "daily", "duration") if getattr(r, k)}
            right += (r.action, r.value) == meaning and r.lamp == (lamp or None) and got == clause
    return {"phrases": total, "understood": right}


def noise(n: int = 200_000) -> dict:
    """Random sentences from the words of the grammar and from rubbish. Every one is an order or a refusal."""
    rng, orders, refused = random.Random(2026), 0, 0
    words = [*SIMPLE, *COLOURS, *EFFECTS, *CLAUSES, *UNITS, *sorted(FILLER), *LAMPS]
    words += [
        "7:00",
        "99:99",
        "12",
        "300",
        "%",
        "#",
        "#abc",
        "-5",
        "żółć",
        '"',
        "{",
        "\\",
        "\u202e",
        "0",
        "1e9",
        "x" * 50,
    ]
    for _ in range(n):
        try:
            parse(" ".join(rng.choices(words, k=rng.randint(0, 9))), LAMPS)
            orders += 1
        except NotUnderstood:
            refused += 1
    return {"random_texts": n, "orders": orders, "refused": refused, "other_errors": n - orders - refused}


async def _session(fake: FakeTelegram, chats: range, work, nap: float = 0.0) -> Bot:
    async def sleep(seconds: float) -> None:
        await asyncio.sleep(min(seconds, nap) if nap else seconds)

    bot = Bot(["lamp"], Virtual(), Access(show=lambda s: None))
    bot.access.chats.update(chats)
    task = asyncio.create_task(serve(bot, Telegram(TOKEN, fake.url, poll=2, sleep=sleep)))
    await work(bot)
    task.cancel()
    return bot


def delay(n: int = 300) -> dict:
    """From the message on the server to the changed lamp and to the answer on the server, over HTTP on one computer."""
    fake, light, answer = FakeTelegram(), [], []

    async def work(bot: Bot) -> None:
        moment = []
        bot.listeners.append(lambda name, lamp: moment.append(time.perf_counter()))
        await asyncio.sleep(0.3)
        for k in range(n):
            moment.clear()
            start, before = time.perf_counter(), len(fake.sent)
            fake.write(k % 100, "on" if k % 2 == 0 else "off")
            while len(fake.sent) == before:
                await asyncio.sleep(0.0005)
            answer.append(1000 * (time.perf_counter() - start))
            light.append(1000 * (moment[0] - start))

    asyncio.run(_session(fake, range(100), work))
    fake.close()
    q = statistics.quantiles(light, n=20)
    return {
        "orders": n,
        "light_median_ms": round(statistics.median(light), 1),
        "light_95_percent_ms": round(q[18], 1),
        "answer_median_ms": round(statistics.median(answer), 1),
        "all_light_ms": [round(x, 2) for x in light],
    }


def storm(n: int = 300, share: float = 0.3) -> dict:
    """Orders while about a third of all requests fail: 500, 502, 429 or a connection that is cut. The pauses are shortened."""
    fake, rng = FakeTelegram(), random.Random(7)
    kinds = [(500, {}), (502, {}), (429, {"parameters": {"retry_after": 1}}), (0, {})]
    failed = [0]

    class Dice(list):
        def __bool__(self) -> bool:
            return rng.random() < share

        def pop(self, _=0):
            failed[0] += 1
            return rng.choice(kinds)

    fake.errors = {"getUpdates": Dice(), "sendMessage": Dice()}

    async def work(bot: Bot) -> None:
        for k in range(n):
            fake.write(k, "10%" if k % 2 else "20%")
            await asyncio.sleep(0.005)
        end = time.monotonic() + 60
        while len(fake.sent) < n and time.monotonic() < end:
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.5)

    asyncio.run(_session(fake, range(n), work, nap=0.01))
    fake.close()
    chats = [m["chat_id"] for m in fake.sent]
    return {
        "orders": n,
        "failed_requests": failed[0],
        "requests": len(fake.calls),
        "answered_once": sum(chats.count(k) == 1 for k in range(n)),
        "in_order": chats == sorted(chats),
    }


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "coursework" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _first_version():
    """The bot of June with its example configuration and its demo lamp, which listens on a free port."""
    demo, old = _load("demo_light_api"), _load("telegram_light_bot")
    demo.DemoLightHandler.log_message = lambda *a: None
    server = ThreadingHTTPServer(("127.0.0.1", 0), demo.DemoLightHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    class Wire:
        sent = []

        def send_message(self, chat: int, text: str) -> None:
            self.sent.append(text)

    telegram = old.TelegramConfig("token", old.parse_allowed_chat_ids(""))
    target = old.TargetApiConfig(base_url=f"http://127.0.0.1:{server.server_port}", api_key="demo-key")
    return old.LightBot(Wire(), old.SmartHomeClient(target), telegram, target), Wire.sent, demo, server


def both_versions(texts: list[str]) -> list:
    """A stranger writes the same to both versions, each as it is after the installation.

    For every text and version: the answer, and the light of the lamp."""
    first, sent, demo, server = _first_version()
    new, now, rows = Bot(["lamp"], Virtual(), Access(show=lambda s: None)), 1_800_000_000.0, []
    for k, text in enumerate(texts):
        first.handle_update({"message": {"chat": {"id": 666}, "text": text}})
        state = demo.get_light("lamp")
        light = tuple(round(c * state["brightness"] / 100) if state["on"] else 0 for c in state["rgb"])
        reply = new.message(666, text, now + k)
        rows.append(((sent[-1], light), (reply.text if reply else "", new.lamps["lamp"].light(now + k))))
    server.shutdown()
    return rows


def stranger(n: int = 200) -> dict:
    """How often each version does what a stranger wants."""
    wanted = [k % 2 == 0 for k in range(n)]
    rows = both_versions(["/on" if on else "/off" for on in wanted])
    return {
        "orders": n,
        "first_version_obeyed": sum(any(old[1]) is on for (old, _), on in zip(rows, wanted, strict=True)),
        "first_version_answers": sum(bool(old[0]) for old, _ in rows),
        "lamp_switched": sum(any(new[1]) for _, new in rows),
        "answers": sum(bool(new[0]) for _, new in rows),
    }


def tests() -> int:
    """How many tests there are."""
    command = [sys.executable, "-m", "pytest", "--collect-only", "-q", str(ROOT / "tests")]
    listed = subprocess.run(command, capture_output=True, text=True, check=True, cwd=ROOT).stdout
    return sum("::" in line for line in listed.splitlines())


def main() -> None:
    out = {"python": platform.python_version(), "system": f"{platform.system()} {platform.machine()}"}
    for part in (phrases, noise, delay, storm, stranger):
        out[part.__name__] = part()
        print(part.__name__, {k: v for k, v in out[part.__name__].items() if k != "all_light_ms"}, flush=True)
    out["tests"] = tests()
    times = json.dumps(out["delay"].pop("all_light_ms"))
    out["delay"]["all_light_ms"] = "HERE"
    text = json.dumps(out, indent=1).replace('"HERE"', times)
    (ROOT / "results.json").write_text(text + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
