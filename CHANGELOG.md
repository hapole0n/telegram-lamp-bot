# Changelog

## 1.0.0, 26 December 2026

- Package `lampbot` with a command line: `demo`, `run`, `chats`, `check`, `say`.
- Grammar for orders in English and Polish: switch, brightness, colour, temperature, effects, length, delay, clock,
  every day, slow changes. Unknown words are errors with a suggestion.
- Nobody is allowed at the start, access by a code for pairing, `chats --remove` takes it away, limits for allowed chats and for strangers.
- No answer of Telegram, however broken, ends the program. The token never appears in its output.
- Long polling with growing pauses, a queue of answers, the pauses that Telegram asks for.
- Plan of orders on disk that survives a restart. The numbers of the last updates survive it too, so no order is carried
  out twice.
- Ctrl+C ends the program at once, also while a request to Telegram is open.
- Lamps: WLED, the REST interface of the first version, a virtual lamp on a page in the browser.
- Stand-in for Telegram for the tests, 306 tests, test vectors in `docs/vectors.json` with whole conversations.
- Container, CI, measurements and films made by scripts.
- Not tried yet with a real lamp or the real Telegram server.

## First version, 1 June 2026

- One file with a bot, buttons and a configurable REST interface, one file with a demo lamp in the browser. It is in
  `coursework/`.
