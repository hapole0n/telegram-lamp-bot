"""Conversations with a clock that the test moves."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from conftest import Chat

from lampbot.access import TRIES, Access
from lampbot.backends import LampError
from lampbot.bot import Bot
from lampbot.plan import MOST, Plan, next_clock

WARSAW = ZoneInfo("Europe/Warsaw")


def test_a_short_evening(chat):
    assert chat.say("on") == "desk: on, 60%"
    assert chat.light() == (153, 153, 153)
    assert chat.say("ciepły 40%") == "desk: kolor #ffb347, 40%"
    assert chat.light() == (102, 72, 28)
    assert chat.say("off") == "desk: off"
    assert chat.light() == (0, 0, 0)


def test_something_for_a_time_goes_back(chat):
    chat.say("blue 50%")
    before = chat.light()
    assert chat.say("party for 10 minutes") == "desk: party for 10 min"
    chat.wait(599)
    assert chat.bot.lamps["desk"].mode == "party"
    chat.wait(2)
    assert chat.light() == before
    chat.say("off")
    chat.say("on for 20 min")
    assert chat.light() != (0, 0, 0)
    chat.wait(1201)
    assert chat.light() == (0, 0, 0)


def test_slow_change(chat):
    chat.say("100%")
    chat.say("10% over 5 minutes")
    chat.wait(150)
    assert chat.light()[0] == pytest.approx(255 * 0.55, abs=2)
    chat.wait(151)
    assert chat.light()[0] == pytest.approx(25, abs=1)


def test_sunset_ends_in_the_dark(chat):
    chat.say("on")
    chat.say("sunset for 10 minutes")
    red = chat.light()[0]
    assert red > 150
    chat.wait(420)
    r, g, b = chat.light()
    assert b < g < r < red
    chat.wait(200)
    assert chat.light() == (0, 0, 0)
    assert not chat.bot.lamps["desk"].on


def test_order_for_later(chat):
    assert chat.say("kitchen on in 2 minutes") == "Number 1: kitchen: on, 60%, in 2 min"
    assert chat.wait(119) == []
    assert chat.wait(2) == ["kitchen: on, 60%"]
    assert chat.say("list") == "Nothing is planned."


def test_every_day_also_when_the_clocks_change():
    chat = Chat()
    chat.now = datetime(2027, 3, 27, 12, 0, tzinfo=WARSAW).timestamp()  # the night of summer time follows
    chat.say("on every day at 7:00")
    seen = []
    for _ in range(4 * 24 * 60):
        chat.now += 60
        if chat.bot.tick(chat.now):
            seen.append(datetime.fromtimestamp(chat.now, WARSAW).strftime("%d %H:%M"))
    assert seen == ["28 07:00", "29 07:00", "30 07:00", "31 07:00"]


def test_next_clock_is_today_or_tomorrow():
    noon = datetime(2026, 12, 26, 12, 0, tzinfo=WARSAW).timestamp()
    assert next_clock(noon, (12, 30), WARSAW) - noon == 1800
    assert next_clock(noon, (12, 0), WARSAW) - noon == 86400


def test_plan_survives_a_restart(tmp_path):
    chat = Chat(plan=Plan(tmp_path / "plan.json"))
    chat.say("warm 30% every day at 7:00")
    chat.say("off in 10 minutes")
    again = Chat(plan=Plan(tmp_path / "plan.json"))
    assert again.bot.plan.jobs == chat.bot.plan.jobs
    again.now = chat.now + 3 * 3600  # the computer was off for three hours, the light is not switched off now
    assert "off" not in " ".join(again.wait(1))


def test_plan_has_an_end(chat):
    for _ in range(MOST):
        chat.say("on in 1 hour")
    assert chat.say("on in 1 hour").startswith("The plan is full")
    assert chat.say("cancel all") == f"Cancelled: {MOST}"


def test_one_chat_cannot_cancel_the_plan_of_another(chat):
    chat.bot.access.chats.add(6)
    chat.say("on in 1 hour")
    assert chat.say("cancel 1", chat=6) == "There is no order number 1."
    assert len(chat.bot.plan.jobs) == 1


def test_stranger_gets_one_answer_and_no_light(chat):
    assert chat.say("on", chat=99) == "This bot belongs to somebody else."
    assert [chat.say("on", chat=99) for _ in range(50)] == [None] * 50
    assert chat.light() == (0, 0, 0)


def test_pairing(chat):
    code = chat.bot.access.new_code(chat.now)
    assert code in chat.screen[0]
    assert chat.say(f"/pair {code.lower()}", chat=7).startswith("This chat may")
    assert chat.say("on", chat=7) == "desk: on, 60%"
    assert not chat.bot.access.pair(8, code, chat.now), "a code works once"


def test_pairing_code_cannot_be_guessed(chat):
    code = chat.bot.access.new_code(chat.now)
    for _ in range(TRIES):
        assert not chat.bot.access.pair(9, "AAAAAAAA", chat.now)
    assert not chat.bot.access.pair(9, code, chat.now)


def test_wrong_code_lets_nobody_in(chat):
    """What counts is not the answer but whether the chat can switch the lamp."""
    chat.bot.access.new_code(chat.now)
    for wrong in ("AAAAAAAA", "", "ŻŻŻŻŻŻŻŻ", "\ud800"):
        chat.say(f"/pair {wrong}", chat=9)
        assert not chat.bot.access.allowed(9)
        assert chat.say("on", chat=9) in (None, "This bot belongs to somebody else.")
    assert chat.bot.access.chats == {5}
    assert chat.light() == (0, 0, 0) and not chat.bot.lamps["desk"].on


def test_owner_reads_why_the_code_is_dead(chat):
    code = chat.bot.access.new_code(chat.now)
    for _ in range(TRIES - 1):
        chat.say("/pair AAAAAAAA", chat=9)
    assert len(chat.screen) == 1
    chat.say("/pair AAAAAAAA", chat=9)
    assert "locked after 5 wrong tries" in chat.screen[1] and "lampbot run --pair" in chat.screen[1]
    for _ in range(20):
        chat.say(f"/pair {code}", chat=9)
    assert len(chat.screen) == 2, "a stranger cannot fill the screen"
    assert not chat.bot.access.allowed(9)

    chat.bot.access.new_code(chat.now)
    chat.say("/pair AAAAAAAA", chat=9, after=601)
    chat.say("/pair AAAAAAAA", chat=9)
    assert "older than 10 minutes" in chat.screen[3] and len(chat.screen) == 4


def test_chat_that_was_taken_off_the_list(tmp_path):
    """Another program changes the file, the running bot obeys at once, and planned orders end with the access."""
    chat = Chat()
    chat.bot.access = Access(tmp_path / "chats.json", chat.screen.append)
    assert chat.say(f"/pair {chat.bot.access.new_code(chat.now)}", chat=7).startswith("This chat may")
    chat.say(f"/pair {chat.bot.access.new_code(chat.now)}", chat=8)
    chat.say("on in 5 minutes", chat=7)
    chat.say("on every day at 7:00", chat=7)
    assert not Access(tmp_path / "chats.json").remove(99)
    assert Access(tmp_path / "chats.json").remove(7)
    assert chat.say("on", chat=7) == "This bot belongs to somebody else."
    assert chat.wait(400) == [] and chat.light() == (0, 0, 0)
    assert chat.bot.plan.jobs == []
    assert chat.say("kitchen on", chat=8) == "kitchen: on, 60%"


def test_damaged_list_of_chats_allows_nobody(tmp_path):
    file = tmp_path / "chats.json"
    file.write_text("[5]")
    access = Access(file)
    assert access.allowed(5)
    file.write_text("[5, ")
    assert not access.allowed(5)
    for text in ('"5"', '{"5": 1}', "[true]", "nonsense"):
        file.write_text(text)
        with pytest.raises(ValueError):
            Access(file)


def test_one_planned_order_that_fails_does_not_take_the_others(chat, monkeypatch):
    real = Bot._do

    def do(self, name, r, now):
        if name == "desk":
            raise RuntimeError
        return real(self, name, r, now)

    chat.say("desk on in 1 minute")
    chat.say("kitchen on in 1 minute")
    monkeypatch.setattr(Bot, "_do", do)
    assert chat.wait(120) == ["kitchen: on, 60%"]


def test_full_disk_does_not_stop_the_plan(tmp_path, caplog):
    chat = Chat(plan=Plan(tmp_path / "plan.json"))
    chat.say("on in 1 minute")
    chat.bot.plan.path = tmp_path / "missing" / "plan.json"
    assert chat.wait(120) == ["desk: on, 60%"]
    assert "the plan was not saved" in caplog.text


def test_pairing_code_gets_old(chat):
    code = chat.bot.access.new_code(chat.now)
    assert not chat.bot.access.pair(9, code, chat.now + 601)


def test_too_many_orders(chat):
    answers = [chat.say("darker 1", after=0.01) for _ in range(30)]
    assert sum(1 for a in answers if a and a.startswith("desk")) == 8
    assert chat.say("on", after=20) == "desk: on, 52%"


def test_lamp_that_does_not_answer():
    class Broken:
        def apply(self, name, lamp, now):
            raise LampError("HTTP 500")

    chat = Chat(backend=Broken())
    assert chat.say("on") == "desk does not answer. I will not repeat this order."
    assert not chat.bot.lamps["desk"].on, "the bot must not say that the lamp is on"


def test_dead_lamp_is_not_asked_all_the_time():
    class Dies:
        calls, dead = 0, False

        def apply(self, name, lamp, now):
            self.calls += 1
            if self.dead:
                raise LampError("TimeoutError")

    lamp = Dies()
    chat = Chat(backend=lamp)
    chat.say("on for 10 s")
    lamp.dead, lamp.calls = True, 0
    chat.wait(70)
    assert lamp.calls == 3, "after 10, 40 and 70 seconds, not 120 times"
    lamp.dead = False
    chat.wait(31)
    assert chat.light() == (0, 0, 0)


def test_planned_order_for_a_lamp_that_was_taken_away(tmp_path):
    chat = Chat(plan=Plan(tmp_path / "plan.json"))
    chat.say("kitchen on in 5 minutes")
    again = Chat(lamps=("desk",), plan=Plan(tmp_path / "plan.json"))
    again.now = chat.now
    assert again.say("list") == "Number 1: kitchen: on, 60%, in 4 min 57 s"
    assert again.wait(300) == ["There is no lamp kitchen any more, a planned order was left out."]
