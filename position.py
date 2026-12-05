import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

DB = Path(__file__).with_name("dfns.db")

USAGE = """Użycie:
  python3 position.py buy  CENA ILOŚĆ [RRRR-MM-DD]
  python3 position.py sell CENA ILOŚĆ [RRRR-MM-DD]
  python3 position.py status
Bez daty zapisywana jest dzisiejsza data (UTC)."""


def ensure_schema(db):
    db.execute(
        """CREATE TABLE IF NOT EXISTS trades (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               trade_date TEXT NOT NULL,
               side TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
               price REAL NOT NULL,
               qty REAL NOT NULL,
               recorded_at TEXT NOT NULL
           )"""
    )


def holdings(db):
    row = db.execute(
        """SELECT COALESCE(SUM(CASE side WHEN 'BUY' THEN qty ELSE -qty END), 0)
           FROM trades"""
    ).fetchone()
    return round(row[0], 6)


def to_number(text, name):
    try:
        value = float(text.replace(",", "."))
    except ValueError:
        raise SystemExit(f"{name}: '{text}' nie jest liczbą.")
    if value <= 0:
        raise SystemExit(f"{name} musi być większa od zera.")
    return value


def record(db, side, args):
    if len(args) not in (2, 3):
        raise SystemExit(USAGE)

    price = to_number(args[0], "Cena")
    qty = to_number(args[1], "Ilość")

    if len(args) == 3:
        try:
            datetime.strptime(args[2], "%Y-%m-%d")
        except ValueError:
            raise SystemExit("Data musi mieć format RRRR-MM-DD.")
        trade_date = args[2]
    else:
        trade_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    held = holdings(db)
    if side == "SELL" and qty > held + 1e-9:
        raise SystemExit(
            f"Próba sprzedaży {qty:g}, a zapisany stan to {held:g}. "
            "Jeśli masz ETF kupiony wcześniej, najpierw zapisz go poleceniem buy."
        )

    recorded_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    db.execute(
        "INSERT INTO trades (trade_date, side, price, qty, recorded_at) VALUES (?,?,?,?,?)",
        (trade_date, side, price, qty, recorded_at),
    )
    db.commit()
    print(f"Zapisano: {trade_date} {side} {qty:g} szt. po {price:.2f}")
    print(f"Stan wg zapisu: {holdings(db):g} szt.")


def status(db):
    held = holdings(db)
    state = "LONG" if held > 0 else "CASH"
    print(f"Pozycja wg zapisu: {state} ({held:g} szt.)")

    last = db.execute(
        "SELECT date, signal FROM signals ORDER BY date DESC LIMIT 1"
    ).fetchone()
    if last:
        print(f"Strategia ({last[0]}): {last[1]}")
        if last[1] != state:
            print("Uwaga: pozycja wg zapisu różni się od stanu strategii.")

    trades = db.execute(
        "SELECT trade_date, side, qty, price FROM trades ORDER BY trade_date DESC, id DESC LIMIT 5"
    ).fetchall()
    if trades:
        print("Ostatnie transakcje:")
        for trade_date, side, qty, price in trades:
            print(f"  {trade_date} {side} {qty:g} szt. po {price:.2f}")
    else:
        print("Brak zapisanych transakcji.")


def main():
    if len(sys.argv) < 2:
        raise SystemExit(USAGE)

    command = sys.argv[1].lower()
    with sqlite3.connect(DB) as db:
        ensure_schema(db)
        if command == "buy":
            record(db, "BUY", sys.argv[2:])
        elif command == "sell":
            record(db, "SELL", sys.argv[2:])
        elif command == "status":
            status(db)
        else:
            raise SystemExit(USAGE)


if __name__ == "__main__":
    main()
