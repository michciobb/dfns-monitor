# AGENTS.md — dfns-monitor

Instrukcje dla agenta pracującego w tym repozytorium. Przeczytaj przed zmianami.

## Co to jest

Zestaw skryptów w Pythonie do monitorowania ETF **DFNS.L** (giełda LSE, waluta USD)
strategią przecięcia ceny z SMA 200. Program pobiera dzienne świece z Yahoo Finance
do bazy SQLite, liczy sygnał LONG/CASH, wysyła powiadomienia na Telegram i prowadzi
ręczny rejestr transakcji. Nie składa zleceń — decyzje wykonuje człowiek.

## Gdzie to leży

    serwer        acerserver (192.168.1.100), użytkownik michciobb
    katalog       ~/apps/dfns-monitor
    repozytorium  git@github-dfns:michciobb/dfns-monitor.git, branch main
    strefa czasu  Etc/UTC na serwerze

Dostęp: `ssh acerserver` (klucz `~/.ssh/id_ed25519_acerserver`, wpis w `~/.ssh/config`).
Push z serwera działa bez zmiennych, bo `~/.ssh/config` na serwerze ma blok
`Host github-dfns` wskazujący deploy key `~/.ssh/id_ed25519_dfns` z prawem zapisu
do tego repozytorium. Klucz `github.com` należy do repo `godzina-1` — nie mieszaj ich.

## Uruchomienie

Skrypty uruchamia się z katalogu projektu, bo ścieżki do bazy i konfiguracji są
liczone względem pliku (`Path(__file__).with_name(...)`).

    cd ~/apps/dfns-monitor
    python3 collect.py      # pobiera świece z Yahoo do dfns.db
    python3 signals.py      # liczy SMA 200, zapisuje sygnał, wysyła powiadomienia
    python3 position.py status
    python3 reminder.py     # przypomnienie o niezapisanej transakcji i alert o rozjeździe
    python3 show.py         # ostatnie 15 sesji w tabeli
    python3 backtest.py     # symulacja strategii od początku danych

Kolejność ma znaczenie: `signals.py` czyta świece zapisane przez `collect.py`,
a `reminder.py` czyta sygnały zapisane przez `signals.py`.

### Co robi każdy skrypt

| Plik | Rola |
|---|---|
| `collect.py` | Pobiera `DFNS.L` z Yahoo (`interval=1d`, `range=5y`), waliduje walutę USD i giełdę LSE, zapisuje `INSERT OR REPLACE` do `daily_candles`. Świecę z trwającej sesji pomija do 17:00 UTC (`SESSION_DONE_UTC_HOUR`). |
| `signals.py` | Wymaga co najmniej 200 sesji. Liczy SMA 200 z ostatnich 200 zamknięć, `LONG` gdy close > SMA, inaczej `CASH`. Zapisuje `INSERT OR IGNORE` do `signals`. Odrzuca dane starsze niż 5 dni kalendarzowych. Wysyła tylko zmiany stanu; powtórzony stan oznacza jako obsłużony bez wiadomości. |
| `position.py` | `buy CENA ILOŚĆ [DATA]`, `sell CENA ILOŚĆ [DATA]`, `confirm [DATA]`, `status`. Zapisuje transakcje w `trades`, pilnuje, żeby sprzedaż nie przekroczyła zapisanego stanu. Opcje `--fee`, `--fee-currency`, `--fx`, `--note` dopisują prowizję, kurs i notatkę. `confirm` zapisuje w `acks` świadomą decyzję „sygnał obsłużony bez transakcji" i nie zmienia liczby sztuk. `status` porównuje pozycję ze stanem strategii i pokazuje ostatnie potwierdzenie. |
| `reminder.py` | Szuka ostatniej zmiany sygnału i przypomina o braku transakcji, gdy minęły 2–4 sesje (`FIRST_REMINDER_AFTER`, `LAST_REMINDER_AFTER`); potwierdzenie w `acks` z datą sygnału lub późniejszą wycisza przypomnienie. Dodatkowo alarmuje o rozjeździe, gdy zapisana pozycja nie zgadza się ze stanem strategii — nie częściej niż co `DIVERGENCE_REMINDER_EVERY` sesji, z datą ostatniego alertu w tabeli `alerts`. |
| `notify.py` | Wysyła tekst na Telegram przez Bot API. Czyta `token` i `chat_id` z `telegram.conf`. |
| `show.py` | Wypisuje ostatnie 15 świec z kolumną zmiany procentowej. |
| `backtest.py` | Symulacja SMA 200 od początku danych: zwrot strategii, kup i trzymaj, maks. obsunięcie, liczba zmian pozycji. Bez prowizji i podatku. |

Kody wyjścia: `0` sukces, `1` błąd danych, sieci lub wysyłki. Skrypty nie rzucają
wyjątkiem na przewidywalne błędy — wypisują komunikat i zwracają `1`.

## Baza danych

`dfns.db` leży obok skryptów i jest poza gitem. Tabele:

    daily_candles  date (PK), open, high, low, close, volume
    signals        date (PK), close, sma200, signal, notified, notified_at
    trades         id (PK), trade_date, side, price, qty, recorded_at,
                   fee, fee_currency, fx_rate, note
    alerts         name (PK), last_sent_date, last_sent_at
    acks           date (PK), note, recorded_at

`price` w `trades` jest w USD, tak jak `close` w `daily_candles`. Prowizja leży
w `fee` razem z walutą w `fee_currency` (domyślnie PLN), a `fx_rate` to kurs
USD/PLN z chwili zlecenia — dzięki temu kwoty z wyciągu brokera da się odtworzyć.

`signals.py` sam dokłada brakujące kolumny `notified` i `notified_at` przez
`ALTER TABLE`, więc starsza baza nie wymaga migracji ręcznej. Tak samo
`position.py` dokłada `fee`, `fee_currency`, `fx_rate` i `note` do `trades`
oraz tworzy tabelę `acks`, a `reminder.py` tworzy tabelę `alerts`
(`CREATE TABLE IF NOT EXISTS`), w której trzyma datę ostatniego alertu
o rozjeździe, żeby nie powtarzać go co sesję.

## Sekrety

`telegram.conf` (uprawnienia 600) zawiera `token=` i `chat_id=`. Jest w `.gitignore`
i **nigdy** nie może trafić do repozytorium. W plikach `.py` nie ma zaszytych sekretów
— `notify.py` czyta je z tego pliku. Wzór do dokumentacji opisuj jako
`token=<TOKEN>` / `chat_id=<CHAT_ID>`, bez wartości.

## Konwencje

- Python 3, tylko biblioteka standardowa — nie dodawaj zależności bez potrzeby.
- Komunikaty i komentarze po polsku; kody wyjścia i nazwy tabel po angielsku.
- Wszystkie daty i znaczniki czasu w UTC (`datetime.now(timezone.utc)`).
- Zapis do bazy ma być idempotentny: `INSERT OR REPLACE` dla świec,
  `INSERT OR IGNORE` dla sygnałów. Ponowne uruchomienie nie może dublować wierszy.
- Nowe parametry strategii trzymaj jako stałe modułu na górze pliku
  (`WINDOW`, `SESSION_DONE_UTC_HOUR`, `FIRST_REMINDER_AFTER`), nie rozsiane w kodzie.
- Nie zmieniaj schematu `trades` bez potrzeby — `position.py` i `reminder.py` opierają
  się na kolumnach `side`, `trade_date`, `qty`.

## Kontrola przed commitem

    cd ~/apps/dfns-monitor
    python3 -m py_compile *.py && rm -rf __pycache__
    python3 show.py | head -3
    git status --short          # telegram.conf, dfns.db, *.log nie mogą się pojawić

## Commit i push

    cd ~/apps/dfns-monitor
    git add -A
    git commit -m "krotki opis zmiany"
    git push

Tożsamość git jest ustawiona lokalnie w repo (michciobb / michciobb@gmail.com);
na serwerze nie ma `git config --global`.

## Czego nie robić

- Nie commituj `telegram.conf`, `dfns.db`, `*.log`, `__pycache__/` — pilnuje tego `.gitignore`.
- Nie usuwaj `dfns.db` ani `collect.log` bez pytania użytkownika; baza to jedyny zapis historii.
- Nie przenoś projektu poza `~/apps`.
- Nie dodawaj automatycznego składania zleceń — program ma tylko powiadamiać.
- Nie zmieniaj `SESSION_DONE_UTC_HOUR` bez powodu; chroni przed zapisem niedomkniętej świecy.
- Nie dodawaj `.venv` ani Dockera do istniejącego projektu; to decyzja użytkownika.
