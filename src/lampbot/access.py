"""Who may switch the lamp. Nobody, until a chat sends the code that the program shows on its own screen."""

from __future__ import annotations

import hmac
import json
import logging
import os
import secrets
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger("lampbot")
LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # without 0 O 1 I L
TRIES = 5
VALID = 600.0


def tell(text: str) -> None:
    """One line on the screen of the owner, at once, also when the output goes to a file."""
    print(text, flush=True)


class Access:
    """List of allowed chats and the pairing code."""

    def __init__(self, path: Path | None = None, show: Callable[[str], None] = tell) -> None:
        self.path, self.show = path, show
        self.chats: set[int] = set()
        self.mark = self._mark()
        if self.mark:
            self.chats = self._read()
        self.code, self.until, self.left = "", 0.0, 0

    def new_code(self, now: float) -> str:
        """31^8 codes, five tries, ten minutes: a stranger hits with a chance of 6 to 10^12."""
        self.code = "".join(secrets.choice(LETTERS) for _ in range(8))
        self.until, self.left = now + VALID, TRIES
        self.show(f"Send this to the bot within 10 minutes: /pair {self.code}")
        return self.code

    def pair(self, chat: int, code: str, now: float) -> bool:
        """Accept a chat that knows the code. A used, old or guessed code is dead, and the owner reads why."""
        if not self.code:
            return False
        if now > self.until:
            self.code = ""
            self.show("The code for pairing was older than 10 minutes. A new one: lampbot run --pair")
            return False
        self.left -= 1
        good = hmac.compare_digest(code.strip().upper().encode(errors="replace"), self.code.encode())
        if good or self.left <= 0:
            self.code = ""
        if good:
            self.chats.add(chat)
            self._save()
        elif not self.code:
            self.show(f"The code for pairing is locked after {TRIES} wrong tries. A new one: lampbot run --pair")
        return good

    def remove(self, chat: int) -> bool:
        """Take the access of a chat away. False when it had none."""
        if not self.allowed(chat):
            return False
        self.chats.discard(chat)
        self._save()
        return True

    def allowed(self, chat: int) -> bool:
        """Looks whether the file has changed, so `lampbot chats --remove` works at once for a running program."""
        if (mark := self._mark()) != self.mark:
            self.mark = mark
            try:
                self.chats = self._read() if mark else set()
            except (OSError, ValueError) as error:
                self.chats = set()  # a list that nobody can read allows nobody
                log.error("the list of chats cannot be read: %s", type(error).__name__)
        return chat in self.chats

    def _mark(self) -> tuple[int, int, int] | None:
        """Changes with every new version of the file. None when there is no file."""
        try:
            s = self.path.stat() if self.path else None
        except OSError:
            return None
        return (s.st_ino, s.st_mtime_ns, s.st_size) if s else None

    def _read(self) -> set[int]:
        found = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(found, list) or any(type(x) is not int for x in found):
            raise ValueError("not a list of numbers")
        return set(found)

    def _save(self) -> None:
        if self.path:
            part = self.path.with_suffix(".part")
            part.write_text(json.dumps(sorted(self.chats)), encoding="utf-8")
            part.chmod(0o600)
            os.replace(part, self.path)
            self.mark = self._mark()


class Bucket:
    """Rate limit: a chat may send 8 orders at once and then one every two seconds."""

    def __init__(self, size: float = 8, per_second: float = 0.5) -> None:
        self.size, self.rate = size, per_second
        self.level: dict[int, tuple[float, float]] = {}

    def take(self, chat: int, now: float) -> float:
        """0 when the order may pass, otherwise the seconds to wait."""
        level, since = self.level.get(chat, (self.size, now))
        level = min(self.size, level + (now - since) * self.rate)
        if level < 1:
            self.level[chat] = (level, now)
            return (1 - level) / self.rate
        self.level[chat] = (level - 1, now)
        if len(self.level) > 1000:  # a flood of strangers must not fill the memory
            self.level = dict(list(self.level.items())[-500:])
        return 0.0
