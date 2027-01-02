**English** | [Polski](README.pl.md)

![Lamp Bot: orders are written into a chat and the lamp in a pixel art room changes with them](docs/assets/banner.webp)

[![CI](https://github.com/hapole0n/telegram-lamp-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/hapole0n/telegram-lamp-bot/actions/workflows/ci.yml)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-000080)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-008080)](pyproject.toml)

A Telegram bot that switches lamps. It reads orders such as `warm 90%`, `party for 10 minutes` or `zgaś o 23:15` and
drives a WLED strip, a lamp with a REST interface or a lamp on a page in the browser. The first version is from June
2026, and with its example settings it obeyed a stranger 200 times out of 200. This version did it 0 times.

![Thirty seconds of the running program: chat, room and the red, green and blue light](docs/assets/demo.webp)

The answers and the light in this film were recorded from the running program in real time. The windows around them are
drawn afterwards. The Telegram server was a stand-in from [`tests/fake_telegram.py`](tests/fake_telegram.py).

**What was tried:** the whole program over HTTP against that stand-in, the page in Chromium, the first version of the
lamp from June. **What was not:** version 1.0.0 has not yet run with a real lamp or against Telegram itself.

## Try it without Telegram

```bash
git clone https://github.com/hapole0n/telegram-lamp-bot.git
cd telegram-lamp-bot
python3 -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
lampbot demo                                      # lamp on http://127.0.0.1:8095, orders in the terminal
```

![The page of the program in Chromium, three lamps are on](docs/assets/page.png)

This is a screenshot of the page. It shows the first lamp in the room and all lamps in the list below. It has no
buttons, so whoever opens it can look and nothing else.

## Results

| What | Result |
|---|---|
| Orders of a stranger that the first version carried out | 200 of 200 |
| Orders of a stranger that this version carried out | 0 of 200, with 1 answer in total |
| Orders answered exactly once and in the right order while 221 of 657 requests failed | 300 of 300 |
| Phrases built from the grammar and understood with the right meaning | 5,040 of 5,040 |
| Random texts that ended in something else than an order or a refusal | 0 of 200,000 |
| From the message on the server to the changed lamp, median and 95% | 0.6 ms and 4.6 ms, on one computer |
| Tests | 306 |

![Share of orders against the time from the message to the light](docs/assets/delay.png)

The delay is that of the program alone, on two cores that were busy with other jobs at the same time. With Telegram the
way through the internet comes on top, and I have not measured it. `python tools/measure.py` repeats everything and
writes [`results.json`](results.json).

## What you can write

| Order | Examples |
|---|---|
| Switch | `on`, `off`, `włącz`, `zgaś` |
| Brightness | `40%`, `brighter`, `darker 20`, `10% over 5 minutes` |
| Colour | `warm`, `blue 40%`, `#ffb347`, `255 136 0`, `2700K` |
| Effect | `party`, `fire`, `rainbow`, `breathe`, `sunset`, `sunrise` |
| Length | `party for 10 minutes`, `on for 20 min`, `ogień na godzinę` |
| Later | `sunset in 30 minutes`, `off at 23:15`, `on every day at 7:00` |
| Plan | `list`, `cancel 3`, `anuluj wszystko` |
| Which lamp | `kitchen 40%`, `włącz lampę w kuchni` when a lamp has the name `kuchni` |

An unknown word is an error with a suggestion (`partyy`: did you mean party?). `party 10 minutes` gets a question,
because it can mean for ten minutes or in ten minutes. After `party for 10 minutes` the lamp goes back to the state it
had before.

![The six effects side by side in the same room](docs/assets/effects.webp)

![The light of every effect over time](docs/assets/light.png)

In the film sunset and sunrise take eight seconds. In the program they take half an hour, or as long as you write.

## How it works

```mermaid
flowchart LR
  T[Telegram Bot API] -- long polling --> C[telegram.py]
  C --> B[bot.py]
  B -- who may --> A[access.py]
  B -- what is meant --> G[grammar.py]
  B -- later --> P[plan.py]
  B --> K[backends.py]
  K --> W[WLED strip]
  K --> R[REST lamp]
  K --> V[virtual lamp]
  B -- events --> S[page.py, browser]
  B -- answers --> C
```

`bot.py` has no network and no clock. It gets a chat, a text and a time, so a test can replay a week of orders in a
moment. The state of a lamp is a value that never changes, and its light is a function of time. That is why the page,
the films and the tests all show the same colours. In Chromium the room of the page and the one in the films differ by
0 of 255 levels in every pixel (`tools/screenshot.py`).

[`docs/vectors.json`](docs/vectors.json) is for programs in other languages. It holds 50 texts with their meaning, 50
values of light, and three conversations in English and Polish with the exact answer to every message. The light is
written a second time in JavaScript in [`tests/light.mjs`](tests/light.mjs), and a test compares all values.

## Security: what a stranger could do

![The same four orders of a stranger: the first version obeys, this one does not](docs/assets/stranger.webp)

Anybody can find a bot by its name in Telegram and write to it. In the first version the list of allowed chats was empty
by default, and empty meant everybody. The film shows both programs, each as it is after the installation. The stranger
on the left turns the lamp on, makes it red and asks for `/api`, and the bot tells him the address of the lamp in the
home network. Both programs and the stranger ran on one computer, so the address in the film is 127.0.0.1.

What this version does:

- **Nobody is allowed at the start.** The program shows a code on its own screen, and a chat that sends `/pair` with
  this code gets access. The code has 8 characters out of 31, lives ten minutes and dies after five wrong tries. The
  chance to guess it is about 6 in 10^12.
- **A stranger can use up the code**, but gets nothing for it. After five wrong tries the program writes on its own
  screen that the code is locked, and `lampbot run --pair` shows a new one.
- **A stranger gets one short answer an hour**, then silence. The answer says nothing about the lamp. Groups are ignored.
- **An allowed chat may send 8 orders at once**, then one every two seconds.
- **The token** comes from `LAMPBOT_TOKEN` or from a file named in `LAMPBOT_TOKEN_FILE`. A file that other users can
  read is refused, and there is no option for the command line, because other users see it in the list of processes. The
  token is a part of every address of the Bot API, so an error of the network is reduced to its kind before anybody can
  print it. Something that does not look like a token is refused without repeating it. Tests look for the token in the
  output of the whole program, also when it is damaged by a blank or a line break.
- **The log** has the time, the number of the chat and the kind of failure. Texts of messages are not written there.
- **The state** (allowed chats, plan and the numbers of the last updates) lies in `~/.lampbot`, on Linux and macOS a
  folder that only its owner can open.
- **Access can be taken away.** `lampbot chats` shows the numbers of the allowed chats and `lampbot chats --remove 123`
  takes one off the list. A running program obeys at once, and the planned orders of this chat are left out.

What stays open: whoever holds the token can read and answer the messages of the bot. If it leaks, revoke it at
BotFather. Whoever has the unlocked phone or the Telegram account of an allowed person can switch the lamp. A text that
an allowed person forwards into the chat counts as an order too, whoever wrote it. Chats with bots are not end-to-end
encrypted, so Telegram can read the orders. The REST and WLED lamps are driven over plain HTTP, which is fine only
inside your own network.

## What went wrong and what I changed

The first six rows are mistakes of the version from June. `tests/test_first_version.py` shows four of them on the
original files.

| What was wrong | What I changed |
|---|---|
| An empty list of chats let everybody in | Nobody gets in without the code for pairing |
| `/api` told every chat the address of the lamp | There is no such order, and errors do not name addresses |
| The name of an effect went into the JSON as plain text, so `x","on":false` added a field | Only effects from the grammar, JSON from a serializer |
| The page of the demo lamp had the key for switching in its source | The page only shows and needs no key |
| When sending an answer failed, the answer was lost | A queue with up to six tries, and the pause that Telegram asks for is kept |
| After every failure the same pause of three seconds | The pause doubles up to one minute, with some chance in it |
| New version: `return` inside `except*` is a syntax error, so the program did not start | The group of errors is split by hand, and a test starts the real program |
| New version: after Ctrl+C the demo waited for one more Enter, and the end of the input gave a long error | A thread of its own reads the terminal, a test checks both ways to end |
| New version: a token with a blank or a line break in it appeared in a long error, with the whole address | The form of the token is checked first, and errors of the network keep only their kind |
| New version: half of an answer from Telegram ended the program | 22 kinds of broken answers are tested over real HTTP, after each the next good one works |
| New version: the demo wrote its orders into the plan of the real bot | The demo keeps everything in the memory |
| New version: an update that came three times was carried out three times | The numbers of the last 1,000 updates are remembered |
| New version: after a crash at the wrong moment and a restart, an order was carried out a second time | The numbers are on the disk before the order is carried out, a test kills the program and starts it again |
| New version: after Ctrl+C `lampbot run` went on for up to half a minute, until the open request to Telegram was over | Every request has a thread of its own that the end does not wait for, a test presses Ctrl+C |
| Films: 30 seconds as a list of frames took 3.5 GB of memory | The frames go to ffmpeg one by one |
| Films: lossy WebP left old blocks of colour behind when the light changed slowly | WebP without loss |

## With Telegram and a real lamp

1. Write to `@BotFather` in Telegram, create a bot and copy its token.
2. Put the token into a file and start the program:

```bash
( umask 077; cat > token.txt )            # paste the token, then Enter and Ctrl+D
export LAMPBOT_TOKEN_FILE=token.txt
lampbot check                             # does Telegram accept the token
lampbot run --lamp desk=wled:http://wled-desk.local --lamp shelf=virtual
```

3. Send the line with `/pair` from the terminal to your bot. `lampbot run --pair` shows a code for one more chat.

`--lamp hall=rest:http://127.0.0.1:9000` drives a lamp with the interface of the first version, its key is read from
`LAMPBOT_REST_KEY`. The Dockerfile and `compose.yaml` do the same in a container, with the token in a file `.env`:
`docker compose up`. To remove a chat there: `docker compose run --rm lampbot chats --state /state --remove 123`.

## Structure

| Path | What |
|---|---|
| `src/lampbot/` | the package, 12 small modules, no libraries apart from the time zones on Windows |
| `src/lampbot/web/` | the page and the room, two pictures and one HTML file |
| `tests/` | 306 tests, with the stand-in for Telegram |
| `tools/` | measurements, recording, films, the drawing of the room |
| `coursework/` | the first version from June 2026 |

The films are on the page of the [release](https://github.com/hapole0n/telegram-lamp-bot/releases/latest) as mp4.
To draw everything again: `pip install -e ".[assets]"`, then `python tools/record.py && python tools/make_assets.py`,
which needs ffmpeg with WebP.

## Limitations

- Not tried yet with real hardware or the real Telegram server. The numbers of the WLED effects come from its source
  file `FX.h`, but no strip has received them from this program.
- An answer is lost after six failed tries. If Telegram takes an answer and the connection breaks before it confirms it,
  the answer can arrive more than once.
- Planned orders wait on disk. After a restart those that are more than an hour late are left out, and messages older
  than a minute are not carried out. An order that the program was working on when it crashed may be lost.
- The program remembers the state of a lamp and does not ask the lamp, so a change with a wall switch stays unknown.
- The parser knows two languages and a fixed list of words.

## About

The first version was made in June 2026 as an extra way to control the lamp of waveHome, a smart home project of a
teammate at Lublin University of Technology. The lamp and the server of waveHome are his and are not in this repository.
Here the first version is shown only with its own demo lamp.

The files in `coursework/` were put into git in December 2026, each commit carries the date of its file. The date of
`coursework/.env.example` is not known, so it came in with a commit of December. Everything else carries the day on
which it was written.

Licence: [MIT](LICENSE). Fonts in the pictures: Liberation and VT323, SIL Open Font License, its
text is next to them in `tools/style/fonts/`.

Oleh Kropyva, `mail@kropyva.com`, [hapole0n.github.io](https://hapole0n.github.io)
