from __future__ import annotations

import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent


def load_env() -> dict[str, str]:
    env_path = ROOT / ".env"
    if not env_path.exists():
        return {}

    values: dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def request_json(url: str, headers: dict[str, str] | None = None, timeout: int = 10):
    request = Request(url, headers=headers or {"User-Agent": "waveHome-check"})
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def check_telegram(env: dict[str, str]) -> None:
    token = env.get("TELEGRAM_BOT_TOKEN", "")
    if not token:
        print("[BŁĄD] TELEGRAM_BOT_TOKEN jest pusty.")
        return
    if "replace" in token.lower() or "token" in token.lower() or "botfather" in token.lower():
        print("[BŁĄD] TELEGRAM_BOT_TOKEN nadal wygląda jak tekst przykładowy.")
        return

    try:
        data = request_json(f"https://api.telegram.org/bot{token}/getMe")
        if not data.get("ok"):
            print("[BŁĄD] Telegram odrzucił token bota.")
            print(data.get("description", data))
            return

        result = data.get("result", {})
        username = result.get("username", "<nieznany>")
        print(f"[OK] Token Telegram działa. Otwórz: https://t.me/{username}")

        updates_url = (
            f"https://api.telegram.org/bot{token}/getUpdates?"
            + urlencode({"timeout": 1, "limit": 1})
        )
        request_json(updates_url, timeout=5)
        print("[OK] Długie odpytywanie Telegram jest dostępne.")
    except HTTPError as error:
        print(f"[BŁĄD] Telegram zwrócił HTTP {error.code}.")
        print(error.read().decode("utf-8", errors="replace")[:500])
    except URLError as error:
        print(f"[BŁĄD] Brak połączenia z Telegram: {error.reason}")


def check_target_api(env: dict[str, str]) -> None:
    base_url = env.get("TARGET_API_BASE_URL", "").rstrip("/")
    device_id = env.get("TARGET_DEVICE_ID", "lamp")
    api_key = env.get("TARGET_API_KEY", "")
    status_path = env.get("TARGET_STATUS_PATH", "/devices/{device_id}/status")

    if not base_url:
        print("[BŁĄD] TARGET_API_BASE_URL jest pusty.")
        return

    url = f"{base_url}{status_path.replace('{device_id}', device_id)}"
    headers = {"Accept": "application/json", "User-Agent": "waveHome-check"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        data = request_json(url, headers=headers, timeout=5)
        print(f"[OK] API docelowe działa: {url}")
        print(json.dumps(data, ensure_ascii=False)[:300])
    except HTTPError as error:
        print(f"[BŁĄD] API docelowe zwróciło HTTP {error.code}: {url}")
        print(error.read().decode("utf-8", errors="replace")[:500])
    except URLError as error:
        print(f"[BŁĄD] Brak połączenia z API docelowym: {url}")
        print(error.reason)


def main() -> None:
    print("Sprawdzenie konfiguracji bota Telegram waveHome")
    print("----------------------------------------------")
    env = load_env()
    if not env:
        print("[BŁĄD] Nie znaleziono pliku .env. Utwórz go najpierw z .env.example.")
        return

    check_telegram(env)
    check_target_api(env)
    print("----------------------------------------------")
    print("Jeżeli obie kontrole są OK, w PyCharm uruchom plik run_all.py.")


if __name__ == "__main__":
    main()
