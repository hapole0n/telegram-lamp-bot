"""Orders for later. A list on disk, so a restart does not lose them."""

from __future__ import annotations

import json
import logging
import math
import os
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .grammar import Request

log = logging.getLogger("lampbot")
MOST = 50
LATE = 3600.0  # an order that is older than an hour after a restart is dropped, nobody wants the morning light at noon


@dataclass(frozen=True)
class Job:
    """One order with the moment when it is due."""

    id: int
    chat: int
    due: float
    request: Request


def next_clock(now: float, clock: tuple[int, int], zone: ZoneInfo) -> float:
    """The nearest moment with this hour and minute on the wall. The calendar takes care of summer time."""
    here = datetime.fromtimestamp(now, zone)
    day = here.replace(hour=clock[0], minute=clock[1], second=0, microsecond=0)
    if day.timestamp() <= now:
        day = (here + timedelta(days=1)).replace(hour=clock[0], minute=clock[1], second=0, microsecond=0)
    return day.timestamp()


class Plan:
    """All waiting orders."""

    def __init__(self, path: Path | None = None, zone: str = "Europe/Warsaw") -> None:
        self.path, self.zone = path, ZoneInfo(zone)
        self.jobs: list[Job] = []
        self.last = 0
        if path and path.exists():
            self._load(json.loads(path.read_text(encoding="utf-8")))

    def add(self, chat: int, request: Request, now: float) -> Job:
        if len(self.jobs) >= MOST:
            raise OverflowError
        due = next_clock(now, request.clock, self.zone) if request.clock else now + (request.delay or 0)
        self.last += 1
        job = Job(self.last, chat, due, request)
        self.jobs.append(job)
        self._save()
        return job

    def cancel(self, chat: int, which: int | str) -> int:
        """Remove one order or all orders of a chat. Returns how many were removed."""
        keep = [j for j in self.jobs if j.chat != chat or (which != "all" and j.id != which)]
        gone = len(self.jobs) - len(keep)
        self.jobs = keep
        self._save()
        return gone

    def due(self, now: float) -> list[Job]:
        """Orders whose time has come, oldest first. Daily ones go back into the list for the next day."""
        ready = sorted((j for j in self.jobs if j.due <= now), key=lambda j: (j.due, j.id))
        if not ready:
            return []
        waiting = [j for j in self.jobs if j.due > now]
        waiting += [
            replace(j, due=next_clock(now, j.request.clock, self.zone))
            for j in ready
            if j.request.daily and j.request.clock
        ]
        self.jobs = waiting
        self._save()
        return [j for j in ready if now - j.due <= LATE]

    def of(self, chat: int) -> list[Job]:
        return sorted((j for j in self.jobs if j.chat == chat), key=lambda j: j.due)

    def next_due(self) -> float | None:
        return min((j.due for j in self.jobs), default=None)

    def _save(self) -> None:
        if not self.path:
            return
        data = {"last": self.last, "jobs": [{**asdict(j)} for j in self.jobs]}
        part = self.path.with_suffix(".part")
        try:
            part.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(part, self.path)  # a power cut leaves the old file or the new one, never half of it
        except OSError as error:  # a full disk must not stop the orders that wait in the memory
            log.error("the plan was not saved: %s", type(error).__name__)

    def _load(self, data: dict) -> None:
        self.last = data["last"]
        for j in data["jobs"]:
            r = j["request"]
            r["clock"] = tuple(r["clock"]) if r["clock"] else None
            r["value"] = tuple(r["value"]) if isinstance(r["value"], list) else r["value"]
            job = Job(j["id"], j["chat"], j["due"], Request(**r))
            if type(job.id) is not int or type(job.chat) is not int or not math.isfinite(job.due):
                raise ValueError("a number in the plan is not a number")
            self.jobs.append(job)
