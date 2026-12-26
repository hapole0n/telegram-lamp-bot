"""Who may switch the lamp. Nobody, until a chat sends the code that the program shows on its own screen."""

from __future__ import annotations

import hmac
import json
import os
import secrets
from collections.abc import Callable
from pathlib import Path

LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # without 0 O 1 I L
TRIES = 5
VALID = 600.0


class Access:
    """List of allowed chats and the pairing code."""

    def __init__(self, path: Path | None = None, show: Callable[[str], None] = print) -> None:
        self.path, self.show = path, show
        self.chats: set[int] = set(json.loads(path.read_text(encoding="utf-8"))) if path and path.exists() else set()
        self.code, self.until, self.left = "", 0.0, 0

    def new_code(self, now: float) -> str:
        """31^8 codes, five tries, ten minutes: a stranger hits with a chance of 6 to 10^12."""
        self.code = "".join(secrets.choice(LETTERS) for _ in range(8))
        self.until, self.left = now + VALID, TRIES
        self.show(f"Send this to the bot within 10 minutes: /pair {self.code}")
        return self.code

    def pair(self, chat: int, code: str, now: float) -> bool:
        """Accept a chat that knows the code. A used or guessed code is dead."""
        if not self.code or now > self.until:
            return False
        self.left -= 1
        good = hmac.compare_digest(code.strip().upper().encode(), self.code.encode())
        if good:
            self.chats.add(chat)
            self._save()
        if good or self.left <= 0:
            self.code = ""
        return good

    def allowed(self, chat: int) -> bool:
        return chat in self.chats

    def _save(self) -> None:
        if self.path:
            part = self.path.with_suffix(".part")
            part.write_text(json.dumps(sorted(self.chats)), encoding="utf-8")
            part.chmod(0o600)
            os.replace(part, self.path)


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
