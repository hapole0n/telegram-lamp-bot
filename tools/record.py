"""Starts `lampbot run` against the stand-in for Telegram, writes orders into the chat and records what happens.

The answers and every colour of the lamp in docs/session.json come from the running program, in real time.
python tools/record.py"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from fake_telegram import TOKEN, FakeTelegram  # noqa: E402

CHAT = 5
SCRIPT = [
    (1.0, "on"),
    (3.0, "warm 90%"),
    (5.2, "party for 4 s"),
    (10.4, "niebieski"),
    (12.6, "ogień"),
    (16.0, "10% przez 3 s"),
    (20.0, "zgaś"),
    (22.0, "tęcza 100% za 3 s"),
    (28.6, "zgaś"),
]
END = 30.4


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> None:
    fake, port = FakeTelegram(), free_port()
    env = {**os.environ, "LAMPBOT_API": fake.url, "LAMPBOT_TOKEN": TOKEN, "PYTHONUNBUFFERED": "1"}
    with tempfile.TemporaryDirectory() as state:
        command = [sys.executable, "-m", "lampbot.cli", "run", "--state", state, "--port", str(port)]
        program = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        try:
            code = re.search("/pair ([A-Z0-9]{8})", program.stdout.readline()).group(1)
            fake.write(CHAT, f"/pair {code}")
            while not fake.sent:
                time.sleep(0.02)
            light: list[tuple[float, list[int], str]] = []
            start = time.monotonic()

            def watch() -> None:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/events", timeout=10) as stream:
                    for line in stream:
                        if line.startswith(b"data: "):
                            lamp = json.loads(line[6:])["lamp"]
                            light.append((round(time.monotonic() - start, 3), lamp["light"], lamp["text"]))

            threading.Thread(target=watch, daemon=True).start()
            chat: list[tuple[float, str, str]] = []
            seen, todo = 1, list(SCRIPT)
            while (now := time.monotonic() - start) < END:
                if todo and now >= todo[0][0]:
                    text = todo.pop(0)[1]
                    fake.write(CHAT, text)
                    chat.append((round(now, 3), "person", text))
                for message in fake.sent[seen:]:
                    chat.append((round(now, 3), "bot", message["text"]))
                    seen += 1
                time.sleep(0.01)
        finally:
            program.terminate()
            program.wait(5)
            fake.close()
    file = ROOT / "docs" / "session.json"
    rows = ",\n  ".join(json.dumps(x, ensure_ascii=False) for x in chat)
    colours = ",\n  ".join(json.dumps(x) for x in light)
    file.write_text(
        f'{{\n "seconds": {END},\n "chat": [\n  {rows}\n ],\n "light": [\n  {colours}\n ]\n}}\n',
        encoding="utf-8",
        newline="\n",
    )
    print(f"{len(chat)} messages, {len(light)} states of the lamp")
    for row in chat:
        print(*row)


if __name__ == "__main__":
    main()
