import sqlite3
import sys
from pathlib import Path

import notify
from position import ensure_schema

DB = Path(__file__).with_name("dfns.db")

FIRST_REMINDER_AFTER = 2   # sesji od zmiany sygnału
LAST_REMINDER_AFTER = 4    # po tylu sesjach przestajemy przypominać


def main():
    with sqlite3.connect(DB) as db:
        ensure_schema(db)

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
            return 0

        change_date, state = change
        sessions_since = db.execute(
            "SELECT COUNT(*) FROM signals WHERE date > ?", (change_date,)
        ).fetchone()[0]

        if not FIRST_REMINDER_AFTER <= sessions_since <= LAST_REMINDER_AFTER:
            print("Brak zaległych przypomnień.")
            return 0

        side = "BUY" if state == "LONG" else "SELL"
        done = db.execute(
            "SELECT 1 FROM trades WHERE side = ? AND trade_date >= ? LIMIT 1",
            (side, change_date),
        ).fetchone()

        if done:
            print("Transakcja po sygnale jest zapisana.")
            return 0

        action = "kupno" if side == "BUY" else "sprzedaż"
        command = "buy" if side == "BUY" else "sell"
        text = (
            f"PRZYPOMNIENIE: brak zapisu transakcji po sygnale z {change_date}\n"
            f"Stan strategii: {state}, oczekiwane: {action}.\n"
            f"Od sygnału minęło sesji: {sessions_since}.\n"
            f"Po wykonaniu zapisz na serwerze: python3 position.py {command} CENA ILOŚĆ\n"
            "Jeśli świadomie nie wykonujesz sygnału, zignoruj wiadomość. "
            f"Przypomnienia kończą się po {LAST_REMINDER_AFTER} sesjach."
        )

        try:
            notify.send(text)
        except Exception as error:
            print(f"Błąd wysyłki Telegram: {error}")
            return 1
        print("Przypomnienie wysłane.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
