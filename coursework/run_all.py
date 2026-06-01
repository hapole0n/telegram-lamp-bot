from __future__ import annotations

import os
import socket
import sys
import threading
import time
import webbrowser
from http.server import ThreadingHTTPServer
from pathlib import Path

from demo_light_api import DemoLightHandler
from telegram_light_bot import (
    BotConfigError,
    LightBot,
    SmartHomeClient,
    TargetApiConfig,
    TelegramApi,
    TelegramConfig,
    load_env_file,
)


ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
DEFAULT_PORT = 9000


def find_free_port(start_port: int = DEFAULT_PORT, attempts: int = 20) -> int:
    for port in range(start_port, start_port + attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((HOST, port))
            except OSError:
                continue
            return port
    raise RuntimeError("Nie znaleziono wolnego portu dla lokalnego demo API.")


def configure_environment(port: int) -> str:
    load_env_file(ROOT / ".env")

    api_key = os.getenv("TARGET_API_KEY", "").strip() or "demo-key"
    os.environ["TARGET_API_BASE_URL"] = f"http://{HOST}:{port}"
    os.environ["TARGET_API_KEY"] = api_key
    os.environ.setdefault("TARGET_API_AUTH_MODE", "bearer")
    os.environ.setdefault("TARGET_DEVICE_ID", "lamp")
    os.environ.setdefault("TARGET_STATUS_PATH", "/devices/{device_id}/status")
    os.environ.setdefault("TARGET_POWER_PATH", "/devices/{device_id}/power")
    os.environ.setdefault("TARGET_BRIGHTNESS_PATH", "/devices/{device_id}/brightness")
    os.environ.setdefault("TARGET_COLOR_PATH", "/devices/{device_id}/color")
    os.environ.setdefault("TARGET_EFFECT_PATH", "/devices/{device_id}/effect")
    return api_key


def start_demo_api(port: int, api_key: str) -> ThreadingHTTPServer:
    DemoLightHandler.api_key = api_key
    server = ThreadingHTTPServer((HOST, port), DemoLightHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def main() -> None:
    port = find_free_port()
    api_key = configure_environment(port)
    server = start_demo_api(port, api_key)
    lamp_url = f"http://{HOST}:{port}/?v=wirtualna-lampa"

    print("waveHome - uruchomienie demonstracji")
    print("-----------------------------------")
    print(f"Demo API lampy: {os.environ['TARGET_API_BASE_URL']}")
    print(f"Wirtualna lampa: {lamp_url}")
    print("Otwieram stronę wirtualnej lampy w przeglądarce...")
    webbrowser.open(lamp_url)
    time.sleep(0.5)

    try:
        telegram_config = TelegramConfig.from_env()
        target_config = TargetApiConfig.from_env()
    except BotConfigError as error:
        print(f"Błąd konfiguracji: {error}")
        print("Uzupełnij plik .env, szczególnie TELEGRAM_BOT_TOKEN.")
        server.shutdown()
        server.server_close()
        sys.exit(2)

    bot = LightBot(
        telegram=TelegramApi(telegram_config),
        smart_home=SmartHomeClient(target_config),
        telegram_config=telegram_config,
        target_config=target_config,
    )

    try:
        print("Uruchamiam bota Telegram. Zatrzymanie całości: Ctrl+C.")
        bot.run()
    finally:
        print("Zatrzymuję lokalne demo API...")
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
