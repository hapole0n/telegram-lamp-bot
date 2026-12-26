"""The program as it is started from a terminal, against the stand-in for Telegram."""

import contextlib
import json
import os
import re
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


def wait_for(ready):
    end = time.monotonic() + 10
    while not ready() and time.monotonic() < end:
        time.sleep(0.02)


def answers(fake, n):
    wait_for(lambda: len(fake.sent) >= n)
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
def test_demo_answers_and_ends_without_noise(way, ctrl_c):
    command = [sys.executable, "-m", "lampbot.cli", "demo"]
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
        program.send_signal(ctrl_c)  # the input stays open, nobody presses Enter
    else:
        program.stdin.close()
    assert program.wait(5) == 0
    assert program.stdout.read().strip() == ""


@pytest.mark.skipif(os.name != "posix", reason="Ctrl+C is sent as a POSIX signal")
@pytest.mark.parametrize("page", [False, True], ids=["no page", "page is open"])
def test_ctrl_c_ends_the_bot_while_it_waits_for_messages(telegram, tmp_path, ctrl_c, page):
    port = free_port()
    program = start(telegram, tmp_path / "state", *(["--port", str(port)] if page else []))
    wait_for(lambda: telegram.offsets)  # the long poll is open now, for 30 seconds
    with socket.create_connection(("127.0.0.1", port)) if page else contextlib.nullcontext() as browser:
        if page:
            browser.sendall(b"GET /events HTTP/1.1\r\n\r\n")
            assert b"text/event-stream" in browser.recv(4096)
        program.send_signal(ctrl_c)
        try:
            output = program.communicate(timeout=3)[0]
        finally:
            program.kill()
    assert program.returncode == 0 and "Traceback" not in output


def test_order_is_carried_out_once_when_the_program_is_killed(telegram, tmp_path):
    """The program dies before Telegram knows that the order has arrived, so the order comes again after the restart."""
    state = tmp_path / "state"
    state.mkdir()
    (state / "chats.json").write_text("[5]")
    program = start(telegram, state)
    telegram.write(5, "on every day at 7:00")
    first = answers(telegram, 1)
    program.kill()
    program.communicate(timeout=5)
    assert len(first) == 1 and first[0].startswith("Number 1:")

    telegram.offsets.clear()
    program = start(telegram, state)
    wait_for(lambda: 1001 in telegram.offsets)
    assert telegram.offsets[0] is None, "Telegram has sent the order a second time, now it is confirmed"
    telegram.write(5, "list")
    assert answers(telegram, 2) == first * 2, "one order in the plan, and no second answer to it"
    program.kill()
    program.communicate(timeout=5)
    assert len(json.loads((state / "plan.json").read_text())["jobs"]) == 1
    assert json.loads((state / "updates.json").read_text()) == [1000, 1001]
    if os.name == "posix":
        assert (state / "updates.json").stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("text", ["", "{", "[1", '{"a": 1}', '["x"]', "[true]", "null", "[" * 200000, "\0"])
def test_damaged_numbers_of_updates_do_not_stop_the_program(telegram, tmp_path, text):
    (tmp_path / "chats.json").write_text("[5]")
    (tmp_path / "updates.json").write_text(text)
    program = start(telegram, tmp_path)
    telegram.write(5, "on")
    assert answers(telegram, 1) == ["lamp: on, 60%"]
    program.kill()
    output = program.communicate(timeout=5)[0]
    assert "updates.json is damaged or cannot be read" in output and "Traceback" not in output
    assert json.loads((tmp_path / "updates.json").read_text()) == [1000]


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


def lampbot(*words, home, text="", **env):
    """Run the program to its end. Returns the exit code and everything that it wrote."""
    clean = {k: v for k, v in os.environ.items() if not k.startswith("LAMPBOT_")}
    result = subprocess.run(
        [sys.executable, "-m", "lampbot.cli", *map(str, words)],
        env={**clean, "HOME": str(home), "USERPROFILE": str(home), **env},
        input=text,
        capture_output=True,
        text=True,
        timeout=20,
    )
    return result.returncode, result.stdout + result.stderr


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


SECRETS = [
    "123456:SECRETone SECRETtwo",
    "123456:SECRETone\nSECRETtwo",
    "SECRETone",
    "123456:SECRETę",
    "123456 :SECRETone",
]


@pytest.mark.parametrize("command", ["check", "run"])
@pytest.mark.parametrize("secret", SECRETS)
@pytest.mark.parametrize("way", ["environment", "file", "file name"])
def test_damaged_token_is_never_shown(telegram, tmp_path, command, secret, way):
    env = {"LAMPBOT_API": telegram.url}
    if way == "file":
        file = tmp_path / "token.txt"
        file.write_text(secret, encoding="utf-8")
        file.chmod(0o600)
        env["LAMPBOT_TOKEN_FILE"] = str(file)
    else:  # somebody may also mix up the two names
        env["LAMPBOT_TOKEN" if way == "environment" else "LAMPBOT_TOKEN_FILE"] = secret
    code, output = lampbot(command, home=tmp_path, **env)
    assert code == 1 and output.count("\n") == 1 and "token" in output.lower()
    assert "SECRET" not in output and "123456" not in output and "Traceback" not in output


def test_token_behind_the_command_is_not_repeated(tmp_path):
    code, output = lampbot("check", "--token", TOKEN, home=tmp_path)
    assert code == 2 and "unrecognized arguments" in output
    assert TOKEN not in output and "TEST" not in output


def test_check(telegram, tmp_path):
    env = {"LAMPBOT_API": telegram.url, "LAMPBOT_TOKEN": TOKEN}
    assert lampbot("check", home=tmp_path, **env) == (0, "The token works: https://t.me/lamp_test_bot\n")
    telegram.getMe = lambda body: {"username": TOKEN.partition(":")[2]}
    assert lampbot("check", home=tmp_path, **env) == (0, "The token works: https://t.me/(token)\n")
    telegram.getMe = lambda body: []
    assert lampbot("check", home=tmp_path, **env) == (1, "Telegram says: strange answer, no name of a bot\n")


def test_demo_and_run_have_separate_plans(telegram, tmp_path):
    """An order in the demo leaves nothing behind, and the demo does not carry out the plan of the real bot."""
    state = tmp_path / ".lampbot"
    code, output = lampbot("demo", "--port", free_port(), home=tmp_path, text="on every day at 7:00\nlist\n")
    assert code == 0 and output.count("every day at 07:00") == 2
    assert not state.exists()

    state.mkdir()
    job = {"id": 1, "chat": 5, "due": time.time() - 5, "request": {"action": "on", "value": None, "clock": None}}
    plan = json.dumps({"last": 1, "jobs": [job]})
    (state / "plan.json").write_text(plan)
    (state / "chats.json").write_text("[5]")
    code, output = lampbot("demo", "--port", free_port(), home=tmp_path, text="list\nstatus\n")
    assert "Nothing is planned." in output and "lamp: off" in output
    assert (state / "plan.json").read_text() == plan and (state / "chats.json").read_text() == "[5]"
    program = start(telegram, state)
    assert answers(telegram, 1) == ["lamp: on, 60%"], "the real bot still has its order"
    program.terminate()
    program.communicate(timeout=5)


def test_chats_can_be_listed_and_removed(tmp_path):
    state = tmp_path / ".lampbot"
    assert lampbot("chats", home=tmp_path) == (0, "No chat is allowed.\n")
    state.mkdir()
    (state / "chats.json").write_text("[5, 7]")
    assert lampbot("chats", home=tmp_path) == (0, "5\n7\n")
    assert lampbot("chats", "--remove", 9, home=tmp_path) == (1, "Chat 9 is not on the list.\n")
    code, output = lampbot("chats", "--remove", 5, home=tmp_path)
    assert code == 0 and output.startswith("Chat 5 may not switch the lamp any more.")
    assert json.loads((state / "chats.json").read_text()) == [7]


def test_owner_reads_on_the_screen_that_the_code_is_locked(telegram, tmp_path):
    program = start(telegram, tmp_path / "state")
    program.stdout.readline()
    for _ in range(5):
        telegram.write(99, "/pair AAAAAAAA")
    lines = [program.stdout.readline() for _ in range(2)]
    assert any("The code for pairing is locked after 5 wrong tries" in line for line in lines), lines
    program.terminate()
    program.communicate(timeout=5)


@pytest.mark.parametrize(
    ("words", "sentence"),
    [
        (["--zone", "Mars"], "Mars: there is no such time zone"),
        (["--zone", "../../etc/passwd"], "there is no such time zone"),
        (["--lamp", "x=rest:foo"], "x=rest:foo: the address of a lamp looks like http://"),
        (["--lamp", "x=wled:foo"], "x=wled:foo: the address of a lamp looks like http://"),
        (["--port", "99999"], "--port 99999: the page"),
        (["--port", "-1"], "--port -1: the page"),
        (["--host", "300.1.1.1"], "the page cannot open on 300.1.1.1"),
    ],
)
@pytest.mark.parametrize("command", ["demo", "run"])
def test_slips_in_the_command_line_end_with_a_sentence(telegram, tmp_path, command, words, sentence):
    env = {"LAMPBOT_API": telegram.url, "LAMPBOT_TOKEN": TOKEN}
    code, output = lampbot(command, *words, home=tmp_path, **env)
    assert code == 1 and sentence in output
    assert output.count("\n") == 1 and "Traceback" not in output


@pytest.mark.parametrize("command", ["demo", "run"])
def test_port_that_is_taken(telegram, tmp_path, command):
    port = telegram.server.server_port
    env = {"LAMPBOT_API": telegram.url, "LAMPBOT_TOKEN": TOKEN}
    code, output = lampbot(command, "--port", port, home=tmp_path, **env)
    assert code == 1 and f"cannot open on 127.0.0.1:{port}, the port is in use" in output
    assert output.count("\n") == 1, "no code for pairing and no traceback before it"


def test_demo_without_a_page_is_refused(tmp_path):
    code, output = lampbot("demo", "--port", 0, home=tmp_path)
    assert code == 1 and "the page of the demo needs a port from 1 to 65535" in output


@pytest.mark.parametrize("name", ["plan.json", "chats.json"])
@pytest.mark.parametrize("text", ["", "{", "[]x", "7", '{"last": 1}', '{"last": 1, "jobs": [{"id": 1}]}', "null"])
def test_damaged_file_ends_with_a_sentence(telegram, tmp_path, name, text):
    (tmp_path / name).write_text(text)
    env = {"LAMPBOT_API": telegram.url, "LAMPBOT_TOKEN": TOKEN}
    code, output = lampbot("run", "--port", 0, "--state", tmp_path, home=tmp_path, **env)
    assert code == 1 and f"{name} is damaged or cannot be read" in output and output.count("\n") == 1
    assert (tmp_path / name).read_text() == text, "nothing is thrown away"
