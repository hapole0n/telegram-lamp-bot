"""The lamp in the browser. It has no buttons and no key: whoever opens it cannot switch anything."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from importlib.resources import files

from .bot import Bot
from .lamp import Lamp

FILES = {
    "/": ("page.html", "text/html; charset=utf-8"),
    "/room.png": ("room.png", "image/png"),
    "/light.png": ("light.png", "image/png"),
}


class Page:
    """Tiny HTTP server: three files and a stream of events with the colour of every lamp."""

    def __init__(self, bot: Bot, clock: Callable[[], float] = time.time, frames: float = 10) -> None:
        self.bot, self.clock, self.frames = bot, clock, frames
        self.changed = asyncio.Event()
        bot.listeners.append(lambda name, lamp: self.changed.set())

    def state(self) -> str:
        now = self.clock()
        return json.dumps(
            {
                n: {"light": lamp.light(now), "text": self.bot._state(lamp, now, "en")}
                for n, lamp in self.bot.lamps.items()
            }
        )

    def moving(self) -> bool:
        now = self.clock()
        lamps: list[Lamp] = [lamp.settle(now) for lamp in self.bot.lamps.values()]
        return any(x.on and (x.mode or x.fade) for x in lamps)

    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            line = (await asyncio.wait_for(reader.readline(), 5)).split()
            path = line[1].decode("ascii", "replace").split("?")[0] if len(line) > 1 else ""
            if not line or line[0] != b"GET":
                writer.write(b"HTTP/1.1 405 Method Not Allowed\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            elif path == "/events":
                await self._events(writer)
            elif path in FILES:
                name, kind = FILES[path]
                body = files("lampbot").joinpath("web", name).read_bytes()
                writer.write(self._head(200, kind, len(body)) + body)
            else:
                writer.write(self._head(404, "text/plain", 0))
            await writer.drain()
        except (TimeoutError, ConnectionError, ValueError):
            pass
        finally:
            writer.close()

    @staticmethod
    def _head(code: int, kind: str, length: int) -> bytes:
        return (
            f"HTTP/1.1 {code} {'OK' if code == 200 else 'Not Found'}\r\n"
            f"Content-Type: {kind}\r\nContent-Length: {length}\r\n"
            "Content-Security-Policy: default-src 'self' 'unsafe-inline'\r\nX-Content-Type-Options: nosniff\r\n"
            "Connection: close\r\n\r\n"
        ).encode()

    async def _events(self, writer: asyncio.StreamWriter) -> None:
        head = "HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nCache-Control: no-store\r\n\r\n"
        writer.write(head.encode())
        while True:
            writer.write(f"data: {self.state()}\n\n".encode())
            await writer.drain()
            self.changed.clear()
            try:
                await asyncio.wait_for(self.changed.wait(), 1 / self.frames if self.moving() else 1)
            except TimeoutError:
                continue

    async def start(self, host: str = "127.0.0.1", port: int = 8095) -> asyncio.Server:
        return await asyncio.start_server(self._client, host, port)

    async def serve(self, host: str = "127.0.0.1", port: int = 8095) -> None:
        server = await self.start(host, port)
        async with server:
            await server.serve_forever()
