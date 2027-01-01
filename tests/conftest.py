import signal
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from fake_telegram import FakeTelegram

from lampbot.access import Access
from lampbot.backends import Virtual
from lampbot.bot import Bot


class Chat:
    """A conversation with a clock that the test moves."""

    def __init__(self, lamps=("desk", "kitchen"), backend=None, plan=None) -> None:
        self.screen: list[str] = []
        self.bot = Bot(lamps, backend or Virtual(), Access(show=self.screen.append), plan)
        self.now = 1_800_000_000.0
        self.bot.access.chats.add(5)

    def say(self, text: str, chat: int = 5, after: float = 3.0) -> str | None:
        self.now += after
        reply = self.bot.message(chat, text, self.now)
        return reply.text if reply else None

    def wait(self, seconds: float) -> list[str]:
        out, end = [], self.now + seconds
        while self.now < end:
            self.now = min(self.now + 0.5, end)
            out += [r.text for r in self.bot.tick(self.now)]
        return out

    def light(self, name: str = "desk"):
        return self.bot.lamps[name].light(self.now)


@pytest.fixture
def chat():
    return Chat()


@pytest.fixture
def ctrl_c():
    """A test run in the background of a script ignores Ctrl+C, and the programs that it starts inherit that."""
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    yield signal.SIGINT
    signal.signal(signal.SIGINT, before)


@pytest.fixture
def telegram():
    fake = FakeTelegram()
    yield fake
    fake.close()
