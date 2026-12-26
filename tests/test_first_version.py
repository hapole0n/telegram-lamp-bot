"""What was wrong with the bot of June 2026, shown on the original files in coursework/."""

import importlib.util
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from lampbot.backends import LampError, Rest
from lampbot.grammar import NotUnderstood, parse
from lampbot.lamp import WARM, Fade, Lamp

OLD = Path(__file__).parents[1] / "coursework"


def load(name):
    spec = importlib.util.spec_from_file_location(name, OLD / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def lamp():
    """The demo lamp of the first version on a free port."""
    demo = load("demo_light_api")
    demo.DemoLightHandler.log_message = lambda *a: None
    server = ThreadingHTTPServer(("127.0.0.1", 0), demo.DemoLightHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    demo.url = f"http://127.0.0.1:{server.server_port}"
    yield demo
    server.shutdown()


@pytest.fixture
def old(lamp):
    """The old bot with its example configuration: the list of chats is empty."""
    bot = load("telegram_light_bot")

    class Wire:
        sent = []

        def send_message(self, chat, text):
            self.sent.append((chat, text))

    telegram = bot.TelegramConfig("token", bot.parse_allowed_chat_ids(""))
    target = bot.TargetApiConfig(base_url=lamp.url, api_key="demo-key")
    return bot.LightBot(Wire(), bot.SmartHomeClient(target), telegram, target)


def write(bot, chat, text):
    bot.handle_update({"message": {"chat": {"id": chat}, "text": text}})
    return bot.telegram.sent[-1][1]


def test_a_stranger_could_switch_the_lamp(old, lamp):
    assert "WŁĄCZONA" in write(old, 666, "/on")
    assert lamp.get_light("lamp")["on"] is True


def test_a_stranger_could_read_the_address_of_the_house(old, lamp):
    assert lamp.url in write(old, 666, "/api")


def test_the_name_of_an_effect_could_add_fields_to_the_json(old):
    client = old.smart_home
    payload = client._render_payload(old.target_config.effect_payload, {"effect": 'x","on":false,"y":"'})
    assert payload == {"effect": "x", "on": False, "y": ""}
    with pytest.raises(NotUnderstood):
        parse('effect x","on":false,"y":"')


def test_the_page_gave_the_key_to_everybody(lamp):
    from urllib.request import urlopen

    assert 'const apiKey = "demo-key"' in urlopen(lamp.url + "/").read().decode()


def test_the_new_bot_can_drive_the_old_lamp(lamp):
    rest, now = Rest(lamp.url, "demo-key"), time.time()
    rest.apply("hall lamp", Lamp(on=True, brightness=40, rgb=WARM), now)
    assert lamp.get_light("hall lamp") == {"on": True, "brightness": 40, "rgb": list(WARM), "effect": "none"}
    rest.apply("hall lamp", Lamp(on=True, brightness=40, fade=Fade(40, 10, now, 60)), now)
    assert lamp.get_light("hall lamp")["brightness"] == 10
    rest.apply("hall lamp", Lamp(), now)
    assert lamp.get_light("hall lamp")["on"] is False


def test_errors_of_the_lamp_do_not_show_its_address(lamp):
    with pytest.raises(LampError) as error:
        Rest(lamp.url, "wrong key").apply("lamp", Lamp(on=True), 0)
    assert str(error.value) == "HTTP 401"
    with pytest.raises(LampError) as error:
        Rest("http://127.0.0.1:9", "k").apply("lamp", Lamp(on=True), 0)
    assert "127.0.0.1" not in str(error.value)
