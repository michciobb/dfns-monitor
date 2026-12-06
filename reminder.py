import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import notify
from position import ensure_schema, holdings

DB = Path(__file__).with_name("dfns.db")

FIRST_REMINDER_AFTER = 2   # sesji od zmiany sygnału
LAST_REMINDER_AFTER = 4    # po tylu sesjach przestajemy przypominać
DIVERGENCE_REMINDER_EVERY = 5   # sesji między alertami o rozjeździe pozycji
DIVERGENCE_ALERT = "divergence"


def ensure_alert_schema(db):
    db.execute(
        """CREATE TABLE IF NOT EXISTS alerts (
               name TEXT PRIMARY KEY,
               last_sent_date TEXT NOT NULL,
               last_sent_at TEXT NOT NULL
           )"""
    )


def sessions_since(db, date):
    return db.execute(
        "SELECT COUNT(*) FROM signals WHERE date > ?", (date,)
    ).fetchone()[0]


def send(db, name, date, text):
    """Wysyła wiadomość i zapisuje datę alertu; False przy błędzie wysyłki."""
    try:
        notify.send(text)
    except Exception as error:
        print(f"Błąd wysyłki Telegram: {error}")
        return False
    sent_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    db.execute(
        """INSERT OR REPLACE INTO alerts (name, last_sent_date, last_sent_at)
           VALUES (?, ?, ?)""",
        (name, date, sent_at),
    )
    db.commit()
    return True


def pending_reminder(db):
    """Przypomnienie o braku transakcji po zmianie sygnału.

    True — wysłano, False — nie było czego wysyłać, None — błąd wysyłki.
    """
    rows = db.execute(
        "SELECT date, signal FROM signals ORDER BY date"
    ).fetchall()

    change = None
    for i in range(1, len(rows)):
        if rows[i][1] != rows[i - 1][1]:
            change = rows[i]

    # Pierwszy wpis to stan początkowy, a nie sygnał do wykonania.
    if change is None:
        print("Brak zmian sygnału do potwierdzenia.")
        return False

    change_date, state = change
    sessions = sessions_since(db, change_date)

    if not FIRST_REMINDER_AFTER <= sessions <= LAST_REMINDER_AFTER:
        print("Brak zaległych przypomnień.")
        return False

    side = "BUY" if state == "LONG" else "SELL"
    done = db.execute(
        "SELECT 1 FROM trades WHERE side = ? AND trade_date >= ? LIMIT 1",
        (side, change_date),
    ).fetchone()

    if done:
        print("Transakcja po sygnale jest zapisana.")
        return False

    ack = db.execute(
        "SELECT date FROM acks WHERE date >= ? ORDER BY date LIMIT 1",
        (change_date,),
    ).fetchone()

    if ack:
        print(f"Sygnał potwierdzony bez transakcji ({ack[0]}).")
        return False

    action = "kupno" if side == "BUY" else "sprzedaż"
    command = "buy" if side == "BUY" else "sell"
    text = (
        f"PRZYPOMNIENIE: brak zapisu transakcji po sygnale z {change_date}\n"
        f"Stan strategii: {state}, oczekiwane: {action}.\n"
        f"Od sygnału minęło sesji: {sessions}.\n"
        f"Po wykonaniu zapisz na serwerze: python3 position.py {command} CENA ILOŚĆ\n"
        f"Jeśli świadomie nie wykonujesz sygnału (np. trzymasz pozycję), zapisz: "
        f"python3 position.py confirm {change_date}\n"
        f"Przypomnienia kończą się po {LAST_REMINDER_AFTER} sesjach."
    )

    if not send(db, "signal", change_date, text):
        return None
    print("Przypomnienie wysłane.")
    return True


def run_start(rows):
    """Data początku bieżącego, nieprzerwanego stanu strategii."""
    start = rows[0][0]
    for i in range(1, len(rows)):
        if rows[i][1] != rows[i - 1][1]:
            start = rows[i][0]
    return start


def check_divergence(db, skip=False):
    """Alert, gdy zapisana pozycja nie zgadza się ze stanem strategii."""
    rows = db.execute(
        "SELECT date, signal FROM signals ORDER BY date"
    ).fetchall()

    if not rows:
        print("Brak sygnałów do porównania z pozycją.")
        return 0

    if skip:
        print("Alert o rozjeździe pominięty: wysłano przypomnienie o sygnale.")
        return 0

    date, signal = rows[-1]
    held = holdings(db)
    state = "LONG" if held > 0 else "CASH"

    if state == signal:
        print("Pozycja zgodna ze strategią.")
        return 0

    last = db.execute(
        "SELECT last_sent_date FROM alerts WHERE name = ?",
        (DIVERGENCE_ALERT,),
    ).fetchone()

    if last:
        since = sessions_since(db, last[0])
        if since < DIVERGENCE_REMINDER_EVERY:
            left = DIVERGENCE_REMINDER_EVERY - since
            print(f"Rozjazd trwa; następny alert po {left} sesjach.")
            return 0

    start = run_start(rows)
    in_state = db.execute(
        "SELECT COUNT(*) FROM signals WHERE date >= ?", (start,)
    ).fetchone()[0]
    close, sma = db.execute(
        "SELECT close, sma200 FROM signals WHERE date = ?", (date,)
    ).fetchone()

    lines = [
        "ROZJAZD: pozycja nie zgadza się ze strategią",
        f"Pozycja wg zapisu: {state} ({held:g} szt.)",
        f"Strategia ({date}): {signal}",
    ]

    if close is not None and sma:
        lines.append(
            f"Zamknięcie: {close:.2f} USD, SMA 200: {sma:.2f} USD "
            f"({(close / sma - 1) * 100:+.2f}%)"
        )

    if start == rows[0][0]:
        lines.append(
            f"Stan strategii trwa co najmniej {in_state} sesji "
            f"(od {start}, początku zapisanych sygnałów)."
        )
    else:
        lines.append(f"Stan strategii trwa {in_state} sesji (od {start}).")

    if state == "LONG":
        lines.append(
            f"Do zgodności brakuje sprzedaży: "
            f"python3 position.py sell CENA {held:g}"
        )
    else:
        lines.append(
            "Do zgodności brakuje kupna: python3 position.py buy CENA ILOŚĆ"
        )

    lines.append(
        f"Alert powtarza się co {DIVERGENCE_REMINDER_EVERY} sesji, "
        "dopóki pozycja i strategia się nie zgadzają."
    )
    lines.append("Decyzję podejmujesz ręcznie; wiadomość nie jest zleceniem.")

    if not send(db, DIVERGENCE_ALERT, date, "\n".join(lines)):
        return 1
    print("Alert o rozjeździe wysłany.")
    return 0


def main():
    with sqlite3.connect(DB) as db:
        ensure_schema(db)
        ensure_alert_schema(db)

        sent = pending_reminder(db)
        if sent is None:
            return 1

        return check_divergence(db, skip=sent)


if __name__ == "__main__":
    sys.exit(main())
