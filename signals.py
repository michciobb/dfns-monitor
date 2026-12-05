import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import notify

DB = Path(__file__).with_name("dfns.db")
WINDOW = 200


def ensure_schema(db):
    db.execute(
        """CREATE TABLE IF NOT EXISTS signals (
               date TEXT PRIMARY KEY,
               close REAL,
               sma200 REAL,
               signal TEXT
           )"""
    )

    columns = {
        row[1]
        for row in db.execute("PRAGMA table_info(signals)")
    }

    if "notified" not in columns:
        db.execute(
            "ALTER TABLE signals "
            "ADD COLUMN notified INTEGER NOT NULL DEFAULT 0"
        )

    if "notified_at" not in columns:
        db.execute(
            "ALTER TABLE signals ADD COLUMN notified_at TEXT"
        )


def format_message(date, close, sma, signal, previous_state):
    if previous_state is None:
        header = "STAN POCZĄTKOWY — nie jest nowym sygnałem"
    elif signal == "LONG":
        header = "SYGNAŁ: WEJŚCIE W ETF (CASH → LONG)"
    else:
        header = "SYGNAŁ: WYJŚCIE DO GOTÓWKI (LONG → CASH)"

    lines = [
        header,
        "Instrument: DFNS.L, LSE, USD",
        f"Sesja: {date}",
        f"Zamknięcie: {close:.2f} USD",
        f"SMA 200: {sma:.2f} USD",
        f"Stan strategii: {signal}",
    ]

    if previous_state is not None:
        lines.append(f"Poprzedni stan: {previous_state}")

    lines.append(
        "Transakcję wykonujesz ręcznie. "
        "Wiadomość nie jest zleceniem kupna ani sprzedaży."
    )

    return "\n".join(lines)


def deliver_pending(db):
    pending = db.execute(
        """
        SELECT date, close, sma200, signal
        FROM signals
        WHERE notified = 0
        ORDER BY date
        """
    ).fetchall()

    for date, close, sma, signal in pending:
        previous = db.execute(
            """
            SELECT signal
            FROM signals
            WHERE date < ?
            ORDER BY date DESC
            LIMIT 1
            """,
            (date,),
        ).fetchone()

        previous_state = previous[0] if previous else None

        # Stan taki sam jak poprzednio: oznacz jako obsłużony,
        # ale nie wysyłaj kolejnej, powtarzającej się wiadomości.
        if previous_state == signal:
            notified_at = datetime.now(timezone.utc).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
            db.execute(
                """
                UPDATE signals
                SET notified = 1, notified_at = ?
                WHERE date = ?
                """,
                (notified_at, date),
            )
            db.commit()
            print(f"{date}: stan bez zmiany ({signal}), bez wiadomości")
            continue

        message = format_message(
            date=date,
            close=close,
            sma=sma,
            signal=signal,
            previous_state=previous_state,
        )

        try:
            notify.send(message)
        except Exception as error:
            print(f"{date}: błąd wysyłki Telegram: {error}")
            # Pozostawiamy notified=0, żeby ponowić próbę przy kolejnym uruchomieniu.
            return False

        notified_at = datetime.now(timezone.utc).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        db.execute(
            """
            UPDATE signals
            SET notified = 1, notified_at = ?
            WHERE date = ?
            """,
            (notified_at, date),
        )
        db.commit()
        print(f"{date}: powiadomienie wysłane ({signal})")

    return True


def main():
    if not DB.exists():
        print(f"Nie znaleziono bazy danych: {DB}")
        return 1

    with sqlite3.connect(DB) as db:
        ensure_schema(db)

        rows = db.execute(
            """
            SELECT date, close
            FROM daily_candles
            ORDER BY date
            """
        ).fetchall()

        if len(rows) < WINDOW:
            print(
                f"Za mało danych: {len(rows)} sesji; "
                f"do obliczenia SMA 200 potrzeba co najmniej {WINDOW}."
            )
            return 1

        date, close = rows[-1]

        latest_date = datetime.strptime(date, "%Y-%m-%d").date()
        today_utc = datetime.now(timezone.utc).date()

        # Nie wysyłamy sygnału, jeśli baza nie zawiera najnowszej sesji
        # kalendarzowej. W weekendy i święta akceptujemy ostatnią sesję,
        # jeśli nie jest starsza niż 5 dni kalendarzowych.
        if (today_utc - latest_date).days > 5:
            print(
                f"Nieaktualne dane: ostatnia sesja {date}. "
                "Sygnał nie zostanie obliczony ani wysłany."
            )
            return 1

        recent_closes = [row[1] for row in rows[-WINDOW:]]
        sma = sum(recent_closes) / WINDOW
        signal = "LONG" if close > sma else "CASH"

        cursor = db.execute(
            """
            INSERT OR IGNORE INTO signals (date, close, sma200, signal)
            VALUES (?, ?, ?, ?)
            """,
            (date, close, sma, signal),
        )
        db.commit()

        if cursor.rowcount == 0:
            print(f"{date}: decyzja już zapisana, bez zmian.")
        else:
            print(
                f"{date}: close {close:.2f}, "
                f"SMA200 {sma:.2f} → {signal}"
            )

        if not deliver_pending(db):
            return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
