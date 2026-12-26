[English](README.md) | **Polski**

![Lamp Bot: polecenia wpisywane na czacie od razu zmieniają lampę w pokoju z pikseli](docs/assets/banner.webp)

[![CI](https://github.com/hapole0n/telegram-lamp-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/hapole0n/telegram-lamp-bot/actions/workflows/ci.yml)
[![Licencja: MIT](https://img.shields.io/badge/licencja-MIT-000080)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-008080)](pyproject.toml)

Bot na Telegramie, który steruje lampami. Rozumie polecenia takie jak `ciepły 90%`, `impreza na 10 minut` albo
`zgaś o 23:15` i obsługuje taśmę z WLED, lampę z interfejsem REST oraz lampę na stronie w przeglądarce. Pierwsza wersja
jest z czerwca 2026 i z przykładowymi ustawieniami posłuchała obcej osoby 200 razy na 200. Obecna wersja nie zrobiła
tego ani razu.

![Trzydzieści sekund działającego programu: czat, pokój oraz czerwone, zielone i niebieskie światło](docs/assets/demo.webp)

Odpowiedzi i światło na tym filmie zostały nagrane z działającego programu w czasie rzeczywistym, a okna wokół nich
dorysował skrypt. Serwer Telegrama zastępował program z pliku [`tests/fake_telegram.py`](tests/fake_telegram.py).

**Co sprawdziłem:** cały program przez HTTP z tym zastępczym serwerem, stronę w Chromium i lampę z pierwszej wersji.
**Czego nie sprawdziłem:** wersja 1.0.0 nie działała jeszcze z prawdziwą lampą ani z prawdziwym Telegramem.

## Wypróbuj bez Telegrama

```bash
git clone https://github.com/hapole0n/telegram-lamp-bot.git
cd telegram-lamp-bot
python3 -m venv .venv && . .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
lampbot demo                                      # lampa: http://127.0.0.1:8095, polecenia w terminalu
```

![Strona programu w Chromium, świecą się trzy lampy](docs/assets/page.png)

To zrzut ekranu strony. W pokoju widać pierwszą lampę, a na liście pod nim wszystkie. Strona nie ma przycisków, więc
kto ją otworzy, może tylko patrzeć.

## Wyniki

| Co | Wynik |
|---|---|
| Polecenia obcej osoby wykonane przez pierwszą wersję | 200 z 200 |
| Polecenia obcej osoby wykonane przez obecną wersję | 0 z 200, w sumie 1 odpowiedź |
| Polecenia z dokładnie jedną odpowiedzią, w dobrej kolejności, gdy zawiodło 221 z 657 zapytań | 300 z 300 |
| Zdania ułożone z gramatyki i odczytane zgodnie ze znaczeniem | 5040 z 5040 |
| Losowe teksty, które skończyły się czymś innym niż polecenie albo odmowa | 0 z 200 000 |
| Od wiadomości na serwerze do zmiany lampy, mediana i 95% | 0,6 ms i 4,6 ms, na jednym komputerze |
| Testy | 306 |

![Odsetek poleceń w zależności od czasu od wiadomości do światła](docs/assets/delay.png)

Ten czas dotyczy samego programu na dwóch rdzeniach, które jednocześnie robiły coś innego. Przy prawdziwym Telegramie dochodzi
droga przez internet, której nie mierzyłem. `python tools/measure.py` powtarza wszystkie pomiary i zapisuje
[`results.json`](results.json).

## Co można napisać

| Polecenie | Przykłady |
|---|---|
| Włączanie | `włącz`, `zgaś`, `on`, `off` |
| Jasność | `40%`, `jaśniej`, `ciemniej 20`, `10% przez 5 minut` |
| Kolor | `ciepły`, `niebieski 40%`, `#ffb347`, `255 136 0`, `2700K` |
| Efekt | `impreza`, `ogień`, `tęcza`, `oddech`, `zachód`, `wschód` |
| Czas trwania | `impreza na 10 minut`, `ogień na godzinę` |
| Później | `zachód słońca za pół godziny`, `zgaś o 23:15`, `włącz codziennie o 7:00` |
| Plan | `lista`, `anuluj 3`, `anuluj wszystko` |
| Wybór lampy | `kitchen 40%`, a jeśli lampa nazywa się `kuchni`, to `włącz lampę w kuchni` |

Polskie litery i ukośnik na początku można pominąć. Na nieznane słowo bot odpowiada błędem z podpowiedzią (`partyy`:
może chodziło o party). Na `impreza 10 minut` pyta, czy to znaczy na dziesięć minut, czy za dziesięć minut. Po
poleceniu `impreza na 10 minut` lampa wraca do stanu sprzed imprezy.

![Sześć efektów obok siebie w tym samym pokoju](docs/assets/effects.webp)

![Światło każdego efektu w czasie](docs/assets/light.png)

Na filmie zachód i wschód słońca trwają osiem sekund. W programie zajmują pół godziny albo tyle, ile się napisze.

## Jak to działa

```mermaid
flowchart LR
  T[Telegram Bot API] -- long polling --> C[telegram.py]
  C --> B[bot.py]
  B -- komu wolno --> A[access.py]
  B -- co to znaczy --> G[grammar.py]
  B -- na później --> P[plan.py]
  B --> K[backends.py]
  K --> W[taśma WLED]
  K --> R[lampa REST]
  K --> V[lampa wirtualna]
  B -- zdarzenia --> S[page.py, przeglądarka]
  B -- odpowiedzi --> C
```

`bot.py` nie korzysta z sieci ani z zegara. Dostaje czat, tekst i czas, dlatego test może w jednej chwili odtworzyć
polecenia z całego tygodnia. Stan lampy to niezmienna wartość, a światło jest funkcją czasu, więc strona, filmy i testy
pokazują te same kolory. Pokój na stronie w Chromium i pokój na filmach różnią się w każdym pikselu o 0 z 255 poziomów
(`tools/screenshot.py`).

Plik [`docs/vectors.json`](docs/vectors.json) jest dla programów w innych językach. Zawiera 50 tekstów z ich znaczeniem,
50 wartości światła i trzy rozmowy po polsku i po angielsku z dokładną odpowiedzią na każdą wiadomość. To samo światło
liczy jeszcze raz [`tests/light.mjs`](tests/light.mjs) w JavaScripcie, a test porównuje wszystkie wartości.

## Bezpieczeństwo: co mógł zrobić obcy

![Te same cztery polecenia obcej osoby: pierwsza wersja słucha, obecna nie](docs/assets/stranger.webp)

Bota na Telegramie każdy może znaleźć po nazwie i do niego napisać. W pierwszej wersji lista dozwolonych czatów była
domyślnie pusta, a pusta lista oznaczała, że wolno wszystkim. Film pokazuje oba programy w takim stanie, w jakim są
zaraz po instalacji. Obcy po lewej włącza lampę, zmienia jej kolor na czerwony i pisze `/api`, a bot podaje mu adres
lampy w domowej sieci. Oba programy i obcy działali na jednym komputerze, dlatego adres na filmie to 127.0.0.1.

Co robi obecna wersja:

- **Na początku nie wolno nikomu.** Program pokazuje kod na własnym ekranie, a dostęp dostaje czat, który wyśle `/pair`
  z tym kodem. Kod ma 8 znaków z 31 możliwych, jest ważny dziesięć minut i przepada po pięciu błędnych próbach. Szansa,
  że ktoś go zgadnie, wynosi około 6 do 10^12.
- **Obcy może zużyć kod**, ale nic na tym nie zyska. Po pięciu błędnych próbach program pisze na własnym ekranie, że kod
  jest zablokowany, a `lampbot run --pair` pokazuje nowy.
- **Obcy dostaje jedną krótką odpowiedź na godzinę**, a potem bot milczy. Odpowiedź nie mówi nic o lampie. Grupy są
  pomijane.
- **Dozwolony czat może wysłać 8 poleceń naraz**, potem jedno na dwie sekundy.
- **Token** pochodzi ze zmiennej `LAMPBOT_TOKEN` albo z pliku podanego w `LAMPBOT_TOKEN_FILE`. Program odrzuca plik,
  który mogą czytać inni użytkownicy. Tokenu nie da się podać w wierszu poleceń, bo byłby widoczny na liście procesów.
  Token jest częścią każdego adresu Bot API, dlatego z błędu sieci zostaje tylko jego rodzaj, zanim cokolwiek trafi na
  ekran. Tekst, który nie wygląda jak token, program odrzuca bez powtarzania go. Testy szukają tokenu w tym, co wypisuje
  cały program, także wtedy, gdy token jest uszkodzony przez spację albo nowy wiersz.
- **W dzienniku** są czas, numer czatu i rodzaj błędu. Treść wiadomości tam nie trafia.
- **Stan** (dozwolone czaty, plan i numery ostatnich wiadomości) leży w `~/.lampbot`. Na Linuksie i macOS ten folder
  może otworzyć tylko właściciel.
- **Dostęp można odebrać.** `lampbot chats` pokazuje numery dozwolonych czatów, a `lampbot chats --remove 123` usuwa
  jeden z listy. Działający program stosuje się do tego od razu i pomija zaplanowane polecenia tego czatu.

Co pozostaje otwarte: kto ma token, może czytać wiadomości bota i na nie odpowiadać. Jeśli token wycieknie, trzeba go
unieważnić u BotFathera. Kto ma odblokowany telefon albo konto Telegram osoby z listy, może sterować lampą. Tekst, który
taka osoba przekaże do czatu z botem, też jest poleceniem, bez względu na to, kto go napisał. Czaty z botami nie są
szyfrowane od końca do końca, więc Telegram może przeczytać polecenia. Lampy REST i WLED działają przez zwykłe HTTP, co
wystarcza tylko we własnej sieci.

## Co poszło źle i co zmieniłem

Pierwsze sześć wierszy to błędy mojej wersji z czerwca. Cztery z nich `tests/test_first_version.py` pokazuje na
oryginalnych plikach.

| Co było źle | Co zmieniłem |
|---|---|
| Pusta lista czatów wpuszczała wszystkich | Bez kodu parowania nikt nie ma dostępu |
| `/api` podawało każdemu adres lampy | Nie ma takiego polecenia, a błędy nie zawierają adresów |
| Nazwa efektu trafiała do JSON jako zwykły tekst, więc `x","on":false` dopisywało pole | Tylko efekty z gramatyki, JSON tworzy serializer |
| Strona lampy miała w źródle klucz do sterowania | Strona tylko pokazuje i nie potrzebuje klucza |
| Gdy wysłanie odpowiedzi się nie udało, odpowiedź przepadała | Kolejka i do sześciu prób, z przerwą, o którą prosi Telegram |
| Po każdym błędzie taka sama przerwa trzech sekund | Przerwa podwaja się aż do minuty i jest trochę losowa |
| Nowa wersja: `return` wewnątrz `except*` to błąd składni, więc program się nie uruchamiał | Program sam rozdziela grupę błędów, a test uruchamia prawdziwy program |
| Nowa wersja: po Ctrl+C demo czekało jeszcze na Enter, a koniec danych wejściowych dawał długi błąd | Terminal czyta osobny wątek, a test sprawdza oba sposoby zakończenia |
| Nowa wersja: token ze spacją albo nowym wierszem w środku pojawiał się w długim błędzie razem z całym adresem | Program najpierw sprawdza postać tokenu, a z błędu sieci zostaje tylko jego rodzaj |
| Nowa wersja: połowa odpowiedzi Telegrama kończyła program | Testy sprawdzają przez prawdziwe HTTP 22 rodzaje zepsutych odpowiedzi, po każdej działa następna dobra |
| Nowa wersja: demo zapisywało polecenia w planie prawdziwego bota | Demo trzyma wszystko w pamięci |
| Nowa wersja: ta sama wiadomość odebrana trzy razy była wykonana trzy razy | Program pamięta numery ostatnich 1000 wiadomości |
| Nowa wersja: po awarii w złym momencie i ponownym uruchomieniu polecenie było wykonane drugi raz | Numer trafia na dysk przed wykonaniem polecenia, a test zabija program i uruchamia go ponownie |
| Nowa wersja: po Ctrl+C `lampbot run` działał jeszcze nawet pół minuty, dopóki trwało otwarte zapytanie do Telegrama | Każde zapytanie ma własny wątek, na który program przy zamykaniu nie czeka, a test wysyła Ctrl+C |
| Filmy: 30 sekund jako lista klatek zajmowało 3,5 GB pamięci | Klatki trafiają do ffmpeg jedna po drugiej |
| Filmy: przy powolnej zmianie światła stratny WebP zostawiał stare plamy koloru | WebP bez strat |

## Z Telegramem i prawdziwą lampą

1. Napisz na Telegramie do `@BotFather`, utwórz bota i skopiuj token.
2. Zapisz token w pliku i uruchom program:

```bash
( umask 077; cat > token.txt )            # wklej token, potem Enter i Ctrl+D
export LAMPBOT_TOKEN_FILE=token.txt
lampbot check                             # czy Telegram przyjmuje token
lampbot run --lamp desk=wled:http://wled-desk.local --lamp shelf=virtual
```

3. Wyślij do swojego bota wiersz z `/pair`, który pokazał terminal. `lampbot run --pair` pokazuje kod dla kolejnego
   czatu.

`--lamp hall=rest:http://127.0.0.1:9000` steruje lampą z interfejsem pierwszej wersji, a klucz do niej jest w
`LAMPBOT_REST_KEY`. Dockerfile i `compose.yaml` robią to samo w kontenerze, z tokenem w pliku `.env`:
`docker compose up`. Czat usuwa się tam tak: `docker compose run --rm lampbot chats --state /state --remove 123`.

## Struktura

| Ścieżka | Co |
|---|---|
| `src/lampbot/` | pakiet, 12 małych modułów, bez bibliotek poza strefami czasowymi na Windows |
| `src/lampbot/web/` | strona i pokój, dwa obrazy i jeden plik HTML |
| `tests/` | 306 testów z zastępczym serwerem Telegrama |
| `tools/` | pomiary, nagranie, filmy, rysunek pokoju |
| `coursework/` | pierwsza wersja z czerwca 2026 |

Filmy w mp4 są na stronie [wydania](https://github.com/hapole0n/telegram-lamp-bot/releases/latest). Wszystko można
narysować od nowa: `pip install -e ".[assets]"`, potem `python tools/record.py && python tools/make_assets.py`.
Potrzebny jest ffmpeg z obsługą WebP.

## Ograniczenia

- Program nie był jeszcze sprawdzony z prawdziwym sprzętem ani z prawdziwym serwerem Telegrama. Numery efektów WLED
  pochodzą z jego pliku źródłowego `FX.h`, ale żadna taśma nie dostała ich jeszcze od tego programu.
- Po sześciu nieudanych próbach odpowiedź przepada. Jeśli Telegram ją przyjmie, a połączenie zerwie się przed
  potwierdzeniem, może przyjść więcej niż raz.
- Zaplanowane polecenia czekają na dysku. Po ponownym uruchomieniu te spóźnione o ponad godzinę są pomijane, a
  wiadomości starsze niż minuta nie są wykonywane. Polecenie, które program wykonywał w chwili awarii, może przepaść.
- Program pamięta stan lampy i nie pyta o niego lampy, więc nie wie o zmianie zrobionej włącznikiem na ścianie.
- Parser zna dwa języki i stałą listę słów.

## O projekcie

Pierwsza wersja powstała w czerwcu 2026 jako dodatkowy sposób sterowania lampą w waveHome, projekcie inteligentnego
domu kolegi z zespołu na Politechnice Lubelskiej. Lampa i serwer waveHome są jego i nie ma ich w tym repozytorium.
Pierwszą wersję pokazuję tu tylko z jej własną lampą demonstracyjną.

Pliki z folderu `coursework/` trafiły do gita w grudniu 2026, a każdy commit ma datę swojego pliku. Data
`coursework/.env.example` nie jest znana, dlatego ten plik jest w commicie z grudnia. Reszta ma datę dnia, w którym
powstała.

Licencja: [MIT](LICENSE). Czcionki na obrazkach: Liberation i VT323, SIL Open Font License, jej tekst
jest obok nich w `tools/style/fonts/`.

Oleh Kropyva, `mail@kropyva.com`, [hapole0n.github.io](https://hapole0n.github.io)
