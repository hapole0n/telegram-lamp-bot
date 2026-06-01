from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.error import HTTPError as UrlHttpError
from urllib.error import URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


DEFAULT_HELP = """Bot Telegram waveHome do sterowania światłem

Możesz używać przycisków poniżej albo wpisywać komendy ręcznie.

Komendy:
/status - pokaż aktualny stan światła
/wlacz [device_id] - włącz światło
/wylacz [device_id] - wyłącz światło
/jasnosc 0-100 [device_id] - ustaw jasność
/kolor #RRGGBB [device_id] - ustaw kolor RGB
/kolor R G B [device_id] - ustaw kolor RGB
/efekt nazwa [device_id] - uruchom efekt, np. party
/impreza [device_id] - skrót do efektu party
/urzadzenie device_id - ustaw domyślne urządzenie dla tego czatu
/kimjestem - pokaż identyfikator czatu Telegram
/api - pokaż skonfigurowane API docelowe
/pomoc - pokaż tę pomoc
"""


BUTTON_COMMANDS = {
    "status": "/status",
    "włącz": "/wlacz",
    "wlacz": "/wlacz",
    "wyłącz": "/wylacz",
    "wylacz": "/wylacz",
    "jasność +": "/jasniej",
    "jasnosc +": "/jasniej",
    "jasność -": "/ciemniej",
    "jasnosc -": "/ciemniej",
    "biały": "/kolor #ffffff",
    "bialy": "/kolor #ffffff",
    "ciepły": "/kolor #ffb347",
    "cieply": "/kolor #ffb347",
    "niebieski": "/kolor #00aaff",
    "party": "/impreza",
    "pomoc": "/pomoc",
}


MAIN_KEYBOARD = {
    "keyboard": [
        [{"text": "Status"}, {"text": "Włącz"}, {"text": "Wyłącz"}],
        [{"text": "Jasność -"}, {"text": "Jasność +"}, {"text": "Party"}],
        [{"text": "Biały"}, {"text": "Ciepły"}, {"text": "Niebieski"}],
        [{"text": "Pomoc"}],
    ],
    "resize_keyboard": True,
    "is_persistent": True,
}


class BotConfigError(RuntimeError):
    pass


class TargetApiHttpError(RuntimeError):
    def __init__(self, status_code: int, body: str):
        super().__init__(f"HTTP {status_code}: {body}")
        self.status_code = status_code
        self.body = body


class TargetApiConnectionError(RuntimeError):
    pass


def load_env_file(path: str | Path = ".env") -> None:
    env_path = Path(path)
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")

        if key and key not in os.environ:
            os.environ[key] = value


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def env_int(name: str, default: int) -> int:
    value = env(name)
    if not value:
        return default
    try:
        return int(value)
    except ValueError:
        return default


def parse_allowed_chat_ids(value: str) -> set[int]:
    if not value:
        return set()

    result: set[int] = set()
    for item in value.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            result.add(int(item))
        except ValueError as error:
            raise BotConfigError(
                f"Nieprawidłowa wartość TELEGRAM_ALLOWED_CHAT_IDS: {item}"
            ) from error
    return result


@dataclass(frozen=True)
class TargetApiConfig:
    base_url: str
    api_key: str = ""
    auth_mode: str = "bearer"
    api_key_header: str = "Authorization"
    api_key_prefix: str = "Bearer"
    device_id: str = "lamp"
    timeout_seconds: float = 5.0
    status_method: str = "GET"
    status_path: str = "/devices/{device_id}/status"
    power_method: str = "POST"
    power_path: str = "/devices/{device_id}/power"
    power_payload: str = '{"on": {on}}'
    power_on_method: str = ""
    power_on_path: str = ""
    power_on_payload: str = ""
    power_off_method: str = ""
    power_off_path: str = ""
    power_off_payload: str = ""
    brightness_method: str = "POST"
    brightness_path: str = "/devices/{device_id}/brightness"
    brightness_payload: str = '{"percent": {percent}}'
    color_method: str = "POST"
    color_path: str = "/devices/{device_id}/color"
    color_payload: str = '{"rgb": [{r}, {g}, {b}]}'
    effect_method: str = "POST"
    effect_path: str = "/devices/{device_id}/effect"
    effect_payload: str = '{"effect": "{effect}"}'

    @classmethod
    def from_env(cls) -> "TargetApiConfig":
        base_url = env("TARGET_API_BASE_URL")
        if not base_url:
            raise BotConfigError("Wymagana jest zmienna TARGET_API_BASE_URL")

        timeout_raw = env("TARGET_API_TIMEOUT_SECONDS", "5")
        try:
            timeout = float(timeout_raw)
        except ValueError:
            timeout = 5.0

        return cls(
            base_url=base_url.rstrip("/"),
            api_key=env("TARGET_API_KEY"),
            auth_mode=env("TARGET_API_AUTH_MODE", "bearer").lower(),
            api_key_header=env("TARGET_API_KEY_HEADER", "Authorization"),
            api_key_prefix=env("TARGET_API_KEY_PREFIX", "Bearer"),
            device_id=env("TARGET_DEVICE_ID", "lamp"),
            timeout_seconds=timeout,
            status_method=env("TARGET_STATUS_METHOD", "GET").upper(),
            status_path=env("TARGET_STATUS_PATH", "/devices/{device_id}/status"),
            power_method=env("TARGET_POWER_METHOD", "POST").upper(),
            power_path=env("TARGET_POWER_PATH", "/devices/{device_id}/power"),
            power_payload=env("TARGET_POWER_PAYLOAD", '{"on": {on}}'),
            power_on_method=env("TARGET_POWER_ON_METHOD").upper(),
            power_on_path=env("TARGET_POWER_ON_PATH"),
            power_on_payload=env("TARGET_POWER_ON_PAYLOAD"),
            power_off_method=env("TARGET_POWER_OFF_METHOD").upper(),
            power_off_path=env("TARGET_POWER_OFF_PATH"),
            power_off_payload=env("TARGET_POWER_OFF_PAYLOAD"),
            brightness_method=env("TARGET_BRIGHTNESS_METHOD", "POST").upper(),
            brightness_path=env("TARGET_BRIGHTNESS_PATH", "/devices/{device_id}/brightness"),
            brightness_payload=env("TARGET_BRIGHTNESS_PAYLOAD", '{"percent": {percent}}'),
            color_method=env("TARGET_COLOR_METHOD", "POST").upper(),
            color_path=env("TARGET_COLOR_PATH", "/devices/{device_id}/color"),
            color_payload=env("TARGET_COLOR_PAYLOAD", '{"rgb": [{r}, {g}, {b}]}'),
            effect_method=env("TARGET_EFFECT_METHOD", "POST").upper(),
            effect_path=env("TARGET_EFFECT_PATH", "/devices/{device_id}/effect"),
            effect_payload=env("TARGET_EFFECT_PAYLOAD", '{"effect": "{effect}"}'),
        )


@dataclass(frozen=True)
class TelegramConfig:
    token: str
    allowed_chat_ids: set[int]
    poll_timeout_seconds: int = 30

    @classmethod
    def from_env(cls) -> "TelegramConfig":
        token = env("TELEGRAM_BOT_TOKEN")
        if not token:
            raise BotConfigError("Wymagana jest zmienna TELEGRAM_BOT_TOKEN")

        return cls(
            token=token,
            allowed_chat_ids=parse_allowed_chat_ids(env("TELEGRAM_ALLOWED_CHAT_IDS")),
            poll_timeout_seconds=env_int("TELEGRAM_POLL_TIMEOUT_SECONDS", 30),
        )


class SmartHomeClient:
    def __init__(self, config: TargetApiConfig):
        self.config = config

    def status(self, device_id: str) -> dict[str, Any]:
        return self._request(
            self.config.status_method,
            self.config.status_path,
            device_id=device_id,
        )

    def set_power(self, device_id: str, on: bool) -> dict[str, Any]:
        if on and self.config.power_on_path:
            return self._request(
                self.config.power_on_method or self.config.power_method,
                self.config.power_on_path,
                payload_template=self.config.power_on_payload or self.config.power_payload,
                device_id=device_id,
                on=True,
            )

        if not on and self.config.power_off_path:
            return self._request(
                self.config.power_off_method or self.config.power_method,
                self.config.power_off_path,
                payload_template=self.config.power_off_payload or self.config.power_payload,
                device_id=device_id,
                on=False,
            )

        return self._request(
            self.config.power_method,
            self.config.power_path,
            payload_template=self.config.power_payload,
            device_id=device_id,
            on=on,
        )

    def set_brightness(self, device_id: str, percent: int) -> dict[str, Any]:
        return self._request(
            self.config.brightness_method,
            self.config.brightness_path,
            payload_template=self.config.brightness_payload,
            device_id=device_id,
            percent=max(0, min(100, percent)),
        )

    def set_color(self, device_id: str, rgb: tuple[int, int, int]) -> dict[str, Any]:
        r, g, b = rgb
        return self._request(
            self.config.color_method,
            self.config.color_path,
            payload_template=self.config.color_payload,
            device_id=device_id,
            r=r,
            g=g,
            b=b,
        )

    def activate_effect(self, device_id: str, effect: str) -> dict[str, Any]:
        return self._request(
            self.config.effect_method,
            self.config.effect_path,
            payload_template=self.config.effect_payload,
            device_id=device_id,
            effect=effect,
        )

    def _request(
        self,
        method: str,
        path_template: str,
        payload_template: str | None = None,
        **context: Any,
    ) -> dict[str, Any]:
        path = self._render_path(path_template, context)
        url = f"{self.config.base_url}{path}"
        headers = self._headers()
        payload = self._render_payload(payload_template, context) if payload_template else None

        body = None
        if method not in {"GET", "DELETE"} and payload is not None:
            body = json.dumps(payload).encode("utf-8")

        try:
            with urlopen(
                Request(url, data=body, headers=headers, method=method),
                timeout=self.config.timeout_seconds,
            ) as response:
                content = response.read()
        except UrlHttpError as error:
            error_body = error.read().decode("utf-8", errors="replace")
            raise TargetApiHttpError(error.code, error_body) from error
        except URLError as error:
            raise TargetApiConnectionError(str(error.reason)) from error

        if not content:
            return {"ok": True}

        text = content.decode("utf-8", errors="replace")
        try:
            return json.loads(text)
        except ValueError:
            return {"ok": True, "text": text}

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "waveHome-Telegram-Light-Bot/1.0",
        }

        if not self.config.api_key or self.config.auth_mode == "none":
            return headers

        if self.config.auth_mode == "api-key":
            header_name = self.config.api_key_header or "X-API-Key"
            headers[header_name] = self.config.api_key
            return headers

        header_name = self.config.api_key_header or "Authorization"
        prefix = self.config.api_key_prefix.strip()
        headers[header_name] = (
            f"{prefix} {self.config.api_key}" if prefix else self.config.api_key
        )
        return headers

    def _render_path(self, template: str, context: dict[str, Any]) -> str:
        safe_context = {
            key: quote(str(value), safe="")
            for key, value in self._format_context(context).items()
        }
        path = self._replace_placeholders(template, safe_context)
        return path if path.startswith("/") else f"/{path}"

    def _render_payload(self, template: str, context: dict[str, Any]) -> Any:
        text = self._replace_placeholders(template, self._format_context(context))
        return json.loads(text)

    def _replace_placeholders(self, template: str, context: dict[str, Any]) -> str:
        result = template
        for key, value in context.items():
            result = result.replace("{" + key + "}", str(value))
        return result

    def _format_context(self, context: dict[str, Any]) -> dict[str, Any]:
        formatted = dict(context)
        for key, value in list(formatted.items()):
            if isinstance(value, bool):
                formatted[key] = "true" if value else "false"
        return formatted


class TelegramApi:
    def __init__(self, config: TelegramConfig):
        self.config = config
        self.base_url = f"https://api.telegram.org/bot{config.token}"

    def get_updates(self, offset: int | None) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {
            "timeout": self.config.poll_timeout_seconds,
            "allowed_updates": json.dumps(["message"]),
        }
        if offset is not None:
            payload["offset"] = offset

        data = self._request_json(
            "GET",
            f"{self.base_url}/getUpdates?{urlencode(payload)}",
            timeout=self.config.poll_timeout_seconds + 10,
        )
        if not data.get("ok"):
            raise RuntimeError(data)
        return data.get("result", [])

    def send_message(self, chat_id: int, text: str) -> None:
        self._request_json(
            "POST",
            f"{self.base_url}/sendMessage",
            payload={
                "chat_id": chat_id,
                "text": text,
                "disable_web_page_preview": True,
                "reply_markup": MAIN_KEYBOARD,
            },
            timeout=self.config.poll_timeout_seconds + 10,
        )

    def _request_json(
        self,
        method: str,
        url: str,
        payload: dict[str, Any] | None = None,
        timeout: int = 15,
    ) -> dict[str, Any]:
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = Request(
            url,
            data=body,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "User-Agent": "waveHome-Telegram-Light-Bot/1.0",
            },
            method=method,
        )

        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))


class LightBot:
    def __init__(
        self,
        telegram: TelegramApi,
        smart_home: SmartHomeClient,
        telegram_config: TelegramConfig,
        target_config: TargetApiConfig,
    ):
        self.telegram = telegram
        self.smart_home = smart_home
        self.telegram_config = telegram_config
        self.target_config = target_config
        self.chat_devices: dict[int, str] = {}
        self.chat_brightness: dict[int, int] = {}

    def run(self) -> None:
        print("Bot Telegram waveHome jest uruchomiony. Zatrzymanie: Ctrl+C.")
        offset: int | None = None

        while True:
            try:
                updates = self.telegram.get_updates(offset)
                for update in updates:
                    offset = update["update_id"] + 1
                    self.handle_update(update)
            except KeyboardInterrupt:
                print("Zatrzymano.")
                return
            except Exception as error:
                print(f"Błąd pobierania wiadomości: {error}", file=sys.stderr)
                time.sleep(3)

    def handle_update(self, update: dict[str, Any]) -> None:
        message = update.get("message") or {}
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        text = (message.get("text") or "").strip()

        if not isinstance(chat_id, int) or not text:
            return

        if not self._is_allowed(chat_id):
            self.telegram.send_message(
                chat_id,
                "Brak dostępu. Dodaj ten identyfikator czatu do TELEGRAM_ALLOWED_CHAT_IDS.",
            )
            return

        try:
            reply = self.handle_text(chat_id, text)
        except TargetApiHttpError as error:
            reply = self._format_http_error(error)
        except TargetApiConnectionError as error:
            reply = f"Błąd połączenia z API docelowym: {error}"
        except Exception as error:
            reply = f"Błąd bota: {error}"

        self.telegram.send_message(chat_id, reply)

    def handle_text(self, chat_id: int, text: str) -> str:
        text = BUTTON_COMMANDS.get(text.strip().lower(), text)
        parts = text.split()
        command = parts[0].split("@", 1)[0].lower()
        args = parts[1:]

        if command in {"/start", "/help", "/pomoc"}:
            return DEFAULT_HELP + "\nKlawiatura z przyciskami została włączona automatycznie."

        if command == "/api":
            return (
                f"API docelowe: {self.target_config.base_url}\n"
                f"Domyślne urządzenie: {self._device_for_chat(chat_id)}\n"
                f"Tryb autoryzacji: {self.target_config.auth_mode}"
            )

        if command in {"/whoami", "/kimjestem"}:
            return f"Identyfikator tego czatu Telegram: {chat_id}"

        if command in {"/device", "/urzadzenie"}:
            if not args:
                return f"Aktualne urządzenie: {self._device_for_chat(chat_id)}"
            self.chat_devices[chat_id] = args[0]
            return f"Ustawiono aktualne urządzenie: {args[0]}"

        if command == "/status":
            device_id = self._device_from_tail(chat_id, args)
            data = self.smart_home.status(device_id)
            return self._format_status(device_id, data)

        if command in {"/on", "/wlacz"}:
            device_id = self._device_from_tail(chat_id, args)
            self.smart_home.set_power(device_id, True)
            return f"Lampa {device_id}: WŁĄCZONA"

        if command in {"/off", "/wylacz"}:
            device_id = self._device_from_tail(chat_id, args)
            self.smart_home.set_power(device_id, False)
            return f"Lampa {device_id}: WYŁĄCZONA"

        if command in {"/brightness", "/jasnosc"}:
            if not args:
                return "Użycie: /jasnosc 70 [device_id]"
            percent = self._parse_percent(args[0])
            device_id = self._device_from_tail(chat_id, args[1:])
            self.smart_home.set_brightness(device_id, percent)
            self.chat_brightness[chat_id] = percent
            return f"Lampa {device_id}: jasność {percent}%"

        if command in {"/brighter", "/jasniej", "/darker", "/ciemniej"}:
            device_id = self._device_from_tail(chat_id, args)
            current = self._current_brightness(chat_id, device_id)
            delta = 10 if command in {"/brighter", "/jasniej"} else -10
            percent = max(0, min(100, current + delta))
            self.smart_home.set_brightness(device_id, percent)
            self.chat_brightness[chat_id] = percent
            return f"Lampa {device_id}: jasność {percent}%"

        if command in {"/color", "/kolor"}:
            if not args:
                return "Użycie: /kolor #ff8800 [device_id] albo /kolor 255 136 0 [device_id]"
            rgb, remaining = self._parse_color_args(args)
            device_id = self._device_from_tail(chat_id, remaining)
            self.smart_home.set_color(device_id, rgb)
            return f"Lampa {device_id}: RGB {rgb[0]}, {rgb[1]}, {rgb[2]}"

        if command in {"/effect", "/efekt", "/party", "/impreza"}:
            if command in {"/party", "/impreza"}:
                effect = "party"
                remaining = args
            else:
                if not args:
                    return "Użycie: /efekt party [device_id]"
                effect = args[0]
                remaining = args[1:]
            device_id = self._device_from_tail(chat_id, remaining)
            self.smart_home.activate_effect(device_id, effect)
            return f"Lampa {device_id}: efekt {effect}"

        return "Nieznana komenda. Użyj /pomoc."

    def _is_allowed(self, chat_id: int) -> bool:
        allowed = self.telegram_config.allowed_chat_ids
        return not allowed or chat_id in allowed

    def _device_for_chat(self, chat_id: int) -> str:
        return self.chat_devices.get(chat_id, self.target_config.device_id)

    def _device_from_tail(self, chat_id: int, args: list[str]) -> str:
        return args[0] if args else self._device_for_chat(chat_id)

    def _parse_percent(self, value: str) -> int:
        try:
            percent = int(value)
        except ValueError as error:
            raise ValueError("Jasność musi być liczbą od 0 do 100") from error

        if not 0 <= percent <= 100:
            raise ValueError("Jasność musi być w zakresie od 0 do 100")
        return percent

    def _current_brightness(self, chat_id: int, device_id: str) -> int:
        try:
            status = self.smart_home.status(device_id)
        except Exception:
            return self.chat_brightness.get(chat_id, 50)

        for key in ("brightness", "percent", "brightness_pct"):
            value = status.get(key) if isinstance(status, dict) else None
            if value is None:
                continue
            try:
                return max(0, min(100, int(value)))
            except (TypeError, ValueError):
                continue

        return self.chat_brightness.get(chat_id, 50)

    def _parse_color_args(self, args: list[str]) -> tuple[tuple[int, int, int], list[str]]:
        first = args[0].strip()
        if first.startswith("#"):
            if len(first) != 7:
                raise ValueError("Kolor HEX musi wyglądać tak: #ff8800")
            try:
                rgb = tuple(int(first[index : index + 2], 16) for index in (1, 3, 5))
            except ValueError as error:
                raise ValueError("Kolor HEX musi wyglądać tak: #ff8800") from error
            return (rgb[0], rgb[1], rgb[2]), args[1:]

        if len(args) < 3:
            raise ValueError("Kolor RGB wymaga trzech liczb: /kolor 255 136 0")

        try:
            rgb = tuple(int(value) for value in args[:3])
        except ValueError as error:
            raise ValueError("Kanały RGB muszą być liczbami od 0 do 255") from error

        if any(channel < 0 or channel > 255 for channel in rgb):
            raise ValueError("Kanały RGB muszą być w zakresie od 0 do 255")

        return (rgb[0], rgb[1], rgb[2]), args[3:]

    def _format_status(self, device_id: str, data: dict[str, Any]) -> str:
        if not isinstance(data, dict):
            return f"Status lampy {device_id}:\n{data}"

        labels = {
            "on": "zasilanie",
            "power": "zasilanie",
            "state": "stan",
            "brightness": "jasność",
            "percent": "procent",
            "rgb": "RGB",
            "effect": "efekt",
        }
        fields = []
        for key in ("on", "power", "state", "brightness", "percent", "rgb", "effect"):
            if key in data:
                fields.append(f"{labels[key]}: {data[key]}")

        if fields:
            return f"Status lampy {device_id}:\n" + "\n".join(fields)

        return f"Status lampy {device_id}:\n{json.dumps(data, ensure_ascii=False, indent=2)}"

    def _format_http_error(self, error: TargetApiHttpError) -> str:
        return f"API docelowe zwróciło HTTP {error.status_code}: {error.body[:500]}"


def main() -> None:
    load_env_file()

    try:
        telegram_config = TelegramConfig.from_env()
        target_config = TargetApiConfig.from_env()
    except BotConfigError as error:
        print(f"Błąd konfiguracji: {error}", file=sys.stderr)
        sys.exit(2)

    bot = LightBot(
        telegram=TelegramApi(telegram_config),
        smart_home=SmartHomeClient(target_config),
        telegram_config=telegram_config,
        target_config=target_config,
    )
    bot.run()


if __name__ == "__main__":
    main()
