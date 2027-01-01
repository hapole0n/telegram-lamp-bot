"""What happens with a message. No network and no clock here, so every conversation can be replayed in a test."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import datetime

from .access import Access, Bucket
from .backends import Backend, LampError
from .grammar import NotUnderstood, Request, parse
from .lamp import RGB, Fade, Lamp, nearest
from .plan import Job, Plan
from .words import EFFECT, KEYBOARD, explain, say, span

log = logging.getLogger("lampbot")
AGAIN = 30.0  # seconds until a lamp that did not answer is asked again to end an effect


def code(rgb: RGB) -> str:
    """(255, 179, 71) to #ffb347."""
    return "#" + bytes(rgb).hex()


@dataclass(frozen=True)
class Reply:
    """Text for one chat, with the buttons in its language."""

    chat: int
    text: str
    keyboard: list[list[str]] | None = None


class Bot:
    """Keeps the state of the lamps and turns texts into changes."""

    def __init__(self, lamps: Iterable[str], backend: Backend, access: Access, plan: Plan | None = None) -> None:
        self.names = list(lamps)
        self.lamps = {n: Lamp() for n in self.names}
        self.backend, self.access, self.plan = backend, access, plan or Plan()
        self.bucket, self.strangers = Bucket(), Bucket(1, 1 / 3600)
        self.language: dict[int, str] = {}
        self.quiet_until: dict[str, float] = {}
        self.listeners: list[Callable[[str, Lamp], None]] = []

    # ---- messages ----
    def message(self, chat: int, text: str, now: float) -> Reply | None:
        """Answer to one message. None means silence."""
        words = text.split()
        if not self.access.allowed(chat):
            if len(words) == 2 and words[0].lower() in ("/pair", "/start") and self.access.pair(chat, words[1], now):
                log.info("chat %d paired", chat)
                return Reply(chat, say("en", "paired") + self._help("en"), KEYBOARD["en"])
            if self.strangers.take(chat, now) > 0:
                return None  # one answer in an hour, so the bot cannot be used to flood somebody
            log.warning("chat %d is not on the list", chat)
            return Reply(chat, say("en", "stranger"))
        wait = self.bucket.take(chat, now)
        language = self.language.get(chat, "en")
        if wait > 0:
            return Reply(chat, say(language, "too_fast", n=math.ceil(wait))) if wait > 1.9 else None
        try:
            request = parse(text, self.names)
        except NotUnderstood as error:
            language = "pl" if any(c in text.lower() for c in "ąćęłńóśźż") else language
            return Reply(chat, explain(error, language))
        neutral = request.action in ("colour", "brightness", "effect") and request.language == "en"
        if not neutral or chat not in self.language:
            self.language[chat] = request.language
        language = self.language[chat]
        return Reply(
            chat,
            self._order(chat, replace(request, language=language), now),
            KEYBOARD[language] if request.action == "help" else None,
        )

    def _help(self, language: str) -> str:
        return say(language, "help", lamps=", ".join(self.names))

    def _order(self, chat: int, r: Request, now: float) -> str:
        say_ = lambda key, **v: say(r.language, key, **v)  # noqa: E731
        lamp = r.lamp or self.names[0]
        if r.action == "help":
            return self._help(r.language)
        if r.action == "whoami":
            return say_("whoami", chat=chat)
        if r.action == "status":
            return "\n".join(
                say_("status", lamp=n, state=self._state(self.lamps[n], now, r.language))
                for n in ([r.lamp] if r.lamp else self.names)
            )
        if r.action == "list":
            return "\n".join(self._planned(j, now) for j in self.plan.of(chat)) or say_("empty_list")
        if r.action == "cancel":
            n = self.plan.cancel(chat, r.value)
            return say_("cancelled", n=n) if n or r.value == "all" else say_("no_job", id=r.value)
        if r.delay or r.clock:
            try:
                return self._planned(self.plan.add(chat, r, now), now)
            except OverflowError:
                return say_("too_many", n=len(self.plan.jobs))
        return self._do(lamp, r, now)

    # ---- changes of a lamp ----
    def tick(self, now: float) -> list[Reply]:
        """End what is over and run the orders whose time has come."""
        for name, lamp in self.lamps.items():
            settled = lamp.settle(now)
            if settled != lamp and now >= self.quiet_until.get(name, 0) and not self._show(name, settled, now):
                self.quiet_until[name] = now + AGAIN
        replies = []
        for job in self.plan.due(now):
            if not self.access.allowed(job.chat):  # the access was taken away after the order had been planned
                log.warning("planned orders of chat %d were left out, it is not on the list any more", job.chat)
                self.plan.cancel(job.chat, "all")
                continue
            try:
                replies.append(Reply(job.chat, self._later(job, now)))
            except Exception as error:  # the others are due as well
                log.error("planned order %d failed: %s", job.id, type(error).__name__)
        return replies

    def _later(self, job: Job, now: float) -> str:
        """Run one planned order. The lamp may have been taken out of the command line since it was planned."""
        name = job.request.lamp or self.names[0]
        return self._do(name, job.request, now) if name in self.lamps else say(job.request.language, "gone", lamp=name)

    def _show(self, name: str, lamp: Lamp, now: float) -> bool:
        """Tell the hardware and the listeners. The new state counts only when the hardware took it."""
        try:
            self.backend.apply(name, lamp, now)
        except LampError as error:
            log.error("%s: %s", name, error)
            return False
        self.lamps[name] = lamp
        for listener in self.listeners:
            listener(name, lamp)
        return True

    def _do(self, name: str, r: Request, now: float) -> str:
        new = self.change(self.lamps[name].settle(now), r, now)
        return self._words(name, new, r) if self._show(name, new, now) else say(r.language, "broken", lamp=name)

    @staticmethod
    def change(old: Lamp, r: Request, now: float) -> Lamp:
        """The lamp after an order. With a duration it remembers where to go back."""
        if r.duration and r.value not in ("sunset", "sunrise"):
            new = Bot.change(old, replace(r, duration=None), now)
            return replace(new, until=now + r.duration, back=old.back or old)
        if old.back:
            old = replace(old, back=None, until=None)
        level = old.level(now) * 100 if old.on else 0.0
        if r.action == "on":
            lamp = replace(old, on=True, mode="", until=None, brightness=old.brightness or 60, fade=None)
            return replace(lamp, fade=Fade(level, lamp.brightness, now, r.fade)) if r.fade else lamp
        if r.action == "off":
            if r.fade and old.on:
                return replace(old, fade=Fade(level, 0, now, r.fade))
            return replace(old, on=False, mode="", until=None, fade=None)
        if r.action in ("brightness", "step"):
            target = r.value if r.action == "brightness" else min(max(old.brightness + r.value, 1), 100)
            if target == 0:
                return Bot.change(old, replace(r, action="off"), now)
            lamp = replace(old, on=True, brightness=target, fade=None)
            return replace(lamp, fade=Fade(level, target, now, r.fade)) if r.fade else lamp
        if r.action == "colour":
            return replace(old, on=True, rgb=r.value, mode="", until=None, brightness=r.level or old.brightness)
        until = now + (r.duration or 1800) if r.value in ("sunset", "sunrise") else None
        return replace(
            old, on=True, mode=r.value, since=now, until=until, fade=None, brightness=r.level or old.brightness
        )

    # ---- words ----
    def _state(self, lamp: Lamp, now: float, language: str) -> str:
        lamp = lamp.settle(now)
        if not lamp.on:
            return say(language, "is_off")
        text = say(language, "is_on", level=nearest(lamp.level(now) * 100), hex=code(lamp.rgb))
        return text + (", " + EFFECT[language][lamp.mode] if lamp.mode else "")

    def _words(self, name: str, lamp: Lamp, r: Request) -> str:
        kind = "off" if not lamp.on or r.action == "off" else "brightness" if r.action == "step" else r.action
        text = say(
            r.language,
            kind,
            lamp=name,
            level=lamp.brightness,
            hex=code(lamp.rgb),
            effect=EFFECT[r.language].get(lamp.mode, ""),
        )
        if r.level:
            text += f", {r.level}%"
        if r.duration:
            text += say(r.language, "for", time=span(r.duration, r.language))
        return text + (say(r.language, "over", time=span(r.fade, r.language)) if r.fade else "")

    def _planned(self, job: Job, now: float) -> str:
        r = job.request
        name = r.lamp or self.names[0]
        preview = self._words(name, self.change(self.lamps.get(name, Lamp()), r, now), r)
        clock = datetime.fromtimestamp(job.due, self.plan.zone).strftime("%H:%M")
        key = "daily" if r.daily else "at" if r.clock else "in"
        return say(
            r.language,
            "planned",
            id=job.id,
            what=preview,
            when=say(r.language, key, clock=clock, time=span(job.due - now, r.language)),
        )
