from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import unquote, urlparse


LIGHTS: dict[str, dict[str, Any]] = {}

LAMP_PAGE = """<!doctype html>
<html lang="pl">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>waveHome - wirtualna lampa</title>
  <style>
    :root {
      color-scheme: dark;
      font-family: Arial, Helvetica, sans-serif;
      background: #111317;
      color: #f3f5f7;
    }

    body {
      margin: 0;
      min-height: 100vh;
      display: grid;
      place-items: center;
      background:
        radial-gradient(circle at 50% 35%, rgba(70, 104, 255, 0.16), transparent 34rem),
        linear-gradient(135deg, #111317, #1d2028);
    }

    main {
      width: min(920px, calc(100vw - 32px));
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 28px;
      align-items: center;
    }

    .stage {
      min-height: 520px;
      display: grid;
      place-items: center;
      border: 1px solid rgba(255, 255, 255, 0.08);
      background: rgba(255, 255, 255, 0.04);
      border-radius: 8px;
    }

    .lamp-wrap {
      display: grid;
      place-items: center;
      gap: 18px;
    }

    .glow {
      width: 260px;
      height: 260px;
      border-radius: 50%;
      display: grid;
      place-items: center;
      background: radial-gradient(circle, var(--lamp-color), rgba(255,255,255,0.08) 62%, transparent 70%);
      opacity: var(--lamp-opacity);
      filter: blur(2px);
      box-shadow: 0 0 var(--glow-size) var(--lamp-color);
      transition: opacity 180ms ease, box-shadow 180ms ease, background 180ms ease;
    }

    .bulb {
      width: 118px;
      height: 148px;
      border-radius: 64px 64px 46px 46px;
      background: var(--lamp-color);
      box-shadow: inset -18px -28px 36px rgba(0,0,0,0.18), inset 22px 22px 26px rgba(255,255,255,0.24);
      position: relative;
      transition: background 180ms ease;
    }

    .bulb::after {
      content: "";
      position: absolute;
      width: 64px;
      height: 44px;
      left: 27px;
      bottom: -36px;
      border-radius: 8px;
      background: repeating-linear-gradient(#aeb5c1 0 7px, #7d8593 7px 12px);
    }

    .base {
      width: 88px;
      height: 24px;
      border-radius: 0 0 18px 18px;
      background: #686f7d;
      margin-top: 20px;
    }

    .panel {
      display: grid;
      gap: 18px;
      align-content: center;
    }

    h1 {
      margin: 0;
      font-size: 34px;
      letter-spacing: 0;
    }

    .status {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
    }

    .metric {
      border: 1px solid rgba(255, 255, 255, 0.08);
      border-radius: 8px;
      padding: 14px;
      background: rgba(255,255,255,0.05);
    }

    .metric span {
      display: block;
      color: #9fa7b7;
      font-size: 13px;
      margin-bottom: 6px;
    }

    .metric strong {
      font-size: 21px;
    }

    .buttons {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 10px;
    }

    button {
      min-height: 44px;
      border: 0;
      border-radius: 8px;
      background: #eef2ff;
      color: #111317;
      font-weight: 700;
      cursor: pointer;
    }

    button.secondary {
      background: #2c313c;
      color: #f3f5f7;
      border: 1px solid rgba(255,255,255,0.10);
    }

    .hint {
      color: #aeb5c1;
      line-height: 1.5;
      margin: 0;
    }

    @media (max-width: 760px) {
      main {
        grid-template-columns: 1fr;
        padding: 24px 0;
      }

      .stage {
        min-height: 380px;
      }
    }
  </style>
</head>
<body>
  <main>
    <section class="stage">
      <div class="lamp-wrap">
        <div class="glow">
          <div>
            <div class="bulb"></div>
            <div class="base"></div>
          </div>
        </div>
      </div>
    </section>

    <section class="panel">
      <h1>waveHome - wirtualna lampa</h1>
      <p class="hint">Otwórz bota Telegram i naciskaj przyciski. Ta strona odświeża się automatycznie przez lokalne demo API.</p>

      <div class="status">
        <div class="metric"><span>Zasilanie</span><strong id="power">-</strong></div>
        <div class="metric"><span>Jasność</span><strong id="brightness">-</strong></div>
        <div class="metric"><span>RGB</span><strong id="rgb">-</strong></div>
        <div class="metric"><span>Efekt</span><strong id="effect">-</strong></div>
      </div>

      <div class="buttons">
        <button data-action="on">WŁĄCZ</button>
        <button class="secondary" data-action="off">WYŁĄCZ</button>
        <button data-action="party">PARTY</button>
        <button class="secondary" data-action="dim">CIEMNIEJ</button>
        <button data-action="bright">JAŚNIEJ</button>
        <button data-action="blue">NIEBIESKI</button>
      </div>
    </section>
  </main>

  <script>
    const apiKey = "__API_KEY__";
    const deviceId = "lamp";

    function headers() {
      return {
        "Authorization": `Bearer ${apiKey}`,
        "Content-Type": "application/json",
        "Accept": "application/json",
      };
    }

    async function send(path, payload) {
      await fetch(`/devices/${deviceId}/${path}`, {
        method: "POST",
        headers: headers(),
        body: JSON.stringify(payload),
      });
      await refresh();
    }

    async function refresh() {
      const response = await fetch(`/devices/${deviceId}/status`, { headers: headers() });
      const state = await response.json();
      const rgb = state.rgb || [255, 255, 255];
      const color = `rgb(${rgb[0]}, ${rgb[1]}, ${rgb[2]})`;
      const brightness = Math.max(0, Math.min(100, Number(state.brightness || 0)));
      const on = Boolean(state.on);
      const opacity = on ? Math.max(0.16, brightness / 100) : 0.10;
      const glow = on ? Math.round(36 + brightness * 1.3) : 8;

      document.documentElement.style.setProperty("--lamp-color", on ? color : "#5f6672");
      document.documentElement.style.setProperty("--lamp-opacity", opacity);
      document.documentElement.style.setProperty("--glow-size", `${glow}px`);

      document.querySelector("#power").textContent = on ? "WŁĄCZONA" : "WYŁĄCZONA";
      document.querySelector("#brightness").textContent = `${brightness}%`;
      document.querySelector("#rgb").textContent = rgb.join(", ");
      document.querySelector("#effect").textContent = state.effect || "brak";
    }

    document.addEventListener("click", async (event) => {
      const button = event.target.closest("button[data-action]");
      if (!button) return;

      const action = button.dataset.action;
      if (action === "on") await send("power", { on: true });
      if (action === "off") await send("power", { on: false });
      if (action === "party") await send("effect", { effect: "party" });
      if (action === "dim") await send("brightness", { percent: 30 });
      if (action === "bright") await send("brightness", { percent: 90 });
      if (action === "blue") await send("color", { rgb: [0, 170, 255] });
    });

    refresh();
    setInterval(refresh, 700);
  </script>
</body>
</html>
"""


def get_light(device_id: str) -> dict[str, Any]:
    return LIGHTS.setdefault(
        device_id,
        {
            "on": False,
            "brightness": 60,
            "rgb": [255, 255, 255],
            "effect": "brak",
        },
    )


class DemoLightHandler(BaseHTTPRequestHandler):
    api_key = "demo-key"

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path in {"/", "/lamp", "/ui"}:
            self._html(LAMP_PAGE.replace("__API_KEY__", self.api_key))
            return

        if not self._authorized():
            self._json({"ok": False, "error": "brak_autoryzacji"}, 401)
            return

        route = self._route()
        if route and route[1] == "status":
            self._json(get_light(route[0]))
            return

        self._json({"ok": False, "error": "nie_znaleziono"}, 404)

    def do_POST(self) -> None:
        if not self._authorized():
            self._json({"ok": False, "error": "brak_autoryzacji"}, 401)
            return

        route = self._route()
        if not route:
            self._json({"ok": False, "error": "nie_znaleziono"}, 404)
            return

        device_id, action = route
        light = get_light(device_id)
        payload = self._read_json()

        if action == "power":
            light["on"] = bool(payload.get("on", True))
        elif action == "brightness":
            light["brightness"] = max(0, min(100, int(payload.get("percent", 100))))
            light["on"] = True
        elif action == "color":
            rgb = payload.get("rgb", [255, 255, 255])
            if not isinstance(rgb, list) or len(rgb) != 3:
                self._json({"ok": False, "error": "rgb_musi_miec_3_kanaly"}, 400)
                return
            light["rgb"] = [max(0, min(255, int(channel))) for channel in rgb]
            light["on"] = True
        elif action == "effect":
            light["effect"] = str(payload.get("effect", "brak"))
            light["on"] = True
        else:
            self._json({"ok": False, "error": "nie_znaleziono"}, 404)
            return

        self._json({"ok": True, **light})

    def log_message(self, format: str, *args: Any) -> None:
        print(f"{self.address_string()} - {format % args}")

    def _authorized(self) -> bool:
        if not self.api_key:
            return True

        auth = self.headers.get("Authorization", "")
        api_key = self.headers.get("X-API-Key", "")
        return auth == f"Bearer {self.api_key}" or api_key == self.api_key

    def _route(self) -> tuple[str, str] | None:
        path = urlparse(self.path).path.strip("/")
        parts = path.split("/")
        if len(parts) != 3 or parts[0] != "devices":
            return None
        return unquote(parts[1]), parts[2]

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw or "{}")

    def _json(self, payload: dict[str, Any], status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _html(self, html: str, status: int = 200) -> None:
        body = html.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    parser = argparse.ArgumentParser(description="Demo REST API dla bota Telegram waveHome.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9000)
    parser.add_argument("--api-key", default="demo-key")
    args = parser.parse_args()

    DemoLightHandler.api_key = args.api_key
    server = ThreadingHTTPServer((args.host, args.port), DemoLightHandler)
    print(f"Demo API lampy: http://{args.host}:{args.port}")
    print(f"Wirtualna lampa: http://{args.host}:{args.port}/")
    print("Endpointy: /devices/lamp/status, /power, /brightness, /color, /effect")
    print("Aby zatrzymać, naciśnij Ctrl+C.")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Zatrzymano.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
