"""The program as it is started from a terminal, against the stand-in for Telegram."""

import json
import os
import re
import signal
import socket
import subprocess
import sys
import time

import pytest
from fake_telegram import TOKEN

from lampbot import cli


def start(fake, state, *more, token=TOKEN):
    env = {**os.environ, "LAMPBOT_API": fake.url, "LAMPBOT_TOKEN": token, "PYTHONUNBUFFERED": "1"}
    command = [sys.executable, "-m", "lampbot.cli", "run", "--state", str(state), "--port", "0", *more]
    return subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def answers(fake, n):
    end = time.monotonic() + 10
    while len(fake.sent) < n and time.monotonic() < end:
        time.sleep(0.02)
    return [m["text"] for m in fake.sent]


def test_first_evening_with_the_bot(telegram, tmp_path):
    """Start, pairing with the code from the screen, an order, a restart that remembers the chat."""
    program = start(telegram, tmp_path / "state")
    code = re.search("/pair ([A-Z0-9]{8})", program.stdout.readline()).group(1)
    telegram.write(8, "on")
    assert answers(telegram, 1) == ["This bot belongs to somebody else."]
    telegram.write(5, f"/pair {code}")
    telegram.write(5, "on")
    assert answers(telegram, 3)[2] == "lamp: on, 60%"
    program.terminate()
    log = program.communicate(timeout=5)[0]
    assert TOKEN not in log and code not in log
    assert json.loads((tmp_path / "state" / "chats.json").read_text()) == [5]
    if os.name == "posix":
        assert (tmp_path / "state" / "chats.json").stat().st_mode & 0o077 == 0

    telegram.sent.clear()
    telegram.updates.clear()
    program = start(telegram, tmp_path / "state")
    telegram.write(5, "zgaś")
    assert answers(telegram, 1) == ["lamp: wyłączona"]
    program.terminate()
    assert "/pair" not in program.communicate(timeout=5)[0], "no open code when somebody is paired already"


def test_wrong_token_ends_with_a_sentence(telegram, tmp_path):
    program = start(telegram, tmp_path, token="1:wrong")
    text = program.communicate(timeout=10)[0]
    assert program.returncode == 1
    assert "Stopped: 401 Unauthorized" in text and "Traceback" not in text


@pytest.mark.skipif(os.name != "posix", reason="Ctrl+C is sent as a POSIX signal")
@pytest.mark.parametrize("way", ["end of input", "Ctrl+C"])
def test_demo_answers_and_ends_without_noise(tmp_path, way):
    command = [sys.executable, "-m", "lampbot.cli", "demo", "--state", str(tmp_path)]
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        command += ["--port", str(s.getsockname()[1])]
    pipe = subprocess.PIPE
    program = subprocess.Popen(command, stdin=pipe, stdout=pipe, stderr=subprocess.STDOUT, text=True)
    assert "The lamp is on http://127.0.0.1" in program.stdout.readline()
    program.stdin.write("warm 90%\n")
    program.stdin.flush()
    assert program.stdout.readline() == "lamp: colour #ffb347, 90%\n"
    if way == "Ctrl+C":
        program.send_signal(signal.SIGINT)  # the input stays open, nobody presses Enter
    else:
        program.stdin.close()
    assert program.wait(5) == 0
    assert program.stdout.read().strip() == ""


def test_say(capsys):
    assert cli.main(["say", "party", "for", "10", "minutes"]) == 0
    assert "duration=600" in capsys.readouterr().out
    assert cli.main(["say", "brightnes 40"]) == 1
    assert "Did you mean: brightness?" in capsys.readouterr().out


@pytest.mark.parametrize("spec", ["on=virtual", "lamp2=virtual", "red", "desk=wled", "desk=mains:230", "za=virtual"])
def test_lamps_that_could_never_work_are_refused(spec):
    with pytest.raises(SystemExit):
        cli.lamps([spec])


def test_two_lamps_with_one_name():
    with pytest.raises(SystemExit):
        cli.lamps(["desk", "desk=virtual"])


@pytest.mark.skipif(os.name != "posix", reason="permissions of POSIX")
def test_token_file_must_be_private(tmp_path, monkeypatch):
    file = tmp_path / "token.txt"
    file.write_text("1:x\n")
    monkeypatch.delenv("LAMPBOT_TOKEN", raising=False)
    monkeypatch.setenv("LAMPBOT_TOKEN_FILE", str(file))
    file.chmod(0o644)
    with pytest.raises(SystemExit):
        cli.token()
    file.chmod(0o600)
    assert cli.token() == "1:x"
