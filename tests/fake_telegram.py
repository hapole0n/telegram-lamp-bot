"""A small Bot API on localhost: long polling with offsets, sendMessage, and failures on order."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = "123456:TEST-token_that-must-never-be-printed"


class FakeTelegram:
    def __init__(self) -> None:
        self.updates: list[dict] = []
        self.last = 999
        self.sent: list[dict] = []
        self.errors: dict[str, list[tuple[int, dict]]] = {"getUpdates": [], "sendMessage": []}
        self.calls: list[str] = []
        self.offsets: list[int | None] = []
        self.new = threading.Condition()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                token, method = self.path.removeprefix("/bot").split("/", 1)
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.calls.append(method)
                if token != TOKEN:
                    return self.answer(401, {"ok": False, "error_code": 401, "description": "Unauthorized"})
                if fake.errors.get(method):
                    code, extra = fake.errors[method].pop(0)
                    if code == 0:
                        self.close_connection = True
                        return self.connection.close()
                    return self.answer(code, {"ok": False, "error_code": code, "description": "on order", **extra})
                self.answer(200, {"ok": True, "result": getattr(fake, method)(body)})

            def answer(self, code: int, data: dict) -> None:
                raw = json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *args) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def write(self, chat: int, text: str, kind: str = "private", age: float = 0, **extra: object) -> None:
        """A person writes a message."""
        with self.new:
            self.last += 1
            number = self.last
            message = {
                "message_id": number,
                "date": int(time.time() - age),
                "chat": {"id": chat, "type": kind},
                "text": text,
                **extra,
            }
            self.updates.append({"update_id": number, "message": message})
            self.new.notify_all()

    def getUpdates(self, body: dict) -> list[dict]:
        offset, until = body.get("offset"), time.monotonic() + body.get("timeout", 0)
        self.offsets.append(offset)
        with self.new:
            while True:
                found = [u for u in self.updates if offset is None or u["update_id"] >= offset]
                if found or not self.new.wait(max(until - time.monotonic(), 0)):
                    return found[:100]

    def sendMessage(self, body: dict) -> dict:
        self.sent.append(body)
        return {"message_id": len(self.sent)}

    def getMe(self, body: dict) -> dict:
        return {"id": 1, "is_bot": True, "username": "lamp_test_bot"}

    def close(self) -> None:
        self.server.shutdown()
