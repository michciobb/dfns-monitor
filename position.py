import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

DB = Path(__file__).with_name("dfns.db")

USAGE = """Użycie:
  python3 position.py buy  CENA ILOŚĆ [RRRR-MM-DD] [opcje]
  python3 position.py sell CENA ILOŚĆ [RRRR-MM-DD] [opcje]
  python3 position.py confirm [RRRR-MM-DD] [--note TEKST]
  python3 position.py status

Cena jest w USD (waluta notowań DFNS.L), jak w tabeli daily_candles.
Opcje (wszystkie nieobowiązkowe):
  --fee KWOTA          prowizja pobrana przez brokera
  --fee-currency XXX   waluta prowizji, domyślnie PLN
  --fx KURS            kurs USD/PLN z chwili zlecenia
  --note TEKST         dowolna notatka, np. numer zlecenia
Bez daty zapisywana jest dzisiejsza data (UTC).

confirm zapisuje świadomą decyzję „sygnał obsłużony bez transakcji" — nie zmienia
liczby sztuk i wycisza przypomnienie o transakcji po sygnale z tej daty."""

# Kolumny dopisywane do istniejącej tabeli trades; starsza baza nie wymaga migracji ręcznej.
EXTRA_COLUMNS = (
    ("fee", "REAL"),
    ("fee_currency", "TEXT"),
    ("fx_rate", "REAL"),
    ("note", "TEXT"),
)


def ensure_schema(db):
    db.execute(
        """CREATE TABLE IF NOT EXISTS trades (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               trade_date TEXT NOT NULL,
               side TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
               price REAL NOT NULL,
               qty REAL NOT NULL,
               recorded_at TEXT NOT NULL,
               fee REAL,
               fee_currency TEXT,
               fx_rate REAL,
               note TEXT
           )"""
    )
    existing = {row[1] for row in db.execute("PRAGMA table_info(trades)")}
    for name, kind in EXTRA_COLUMNS:
        if name not in existing:
            db.execute(f"ALTER TABLE trades ADD COLUMN {name} {kind}")

    db.execute(
        """CREATE TABLE IF NOT EXISTS acks (
               date TEXT PRIMARY KEY,
               note TEXT,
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


def to_fee(text):
    try:
        value = float(text.replace(",", "."))
    except ValueError:
        raise SystemExit(f"Prowizja: '{text}' nie jest liczbą.")
    if value < 0:
        raise SystemExit("Prowizja nie może być ujemna.")
    return value


def split_options(args):
    """Rozdziela argumenty pozycyjne od opcji --nazwa wartość."""
    positional, options = [], {}
    allowed = ("fee", "fee-currency", "fx", "note")
    i = 0
    while i < len(args):
        arg = args[i]
        if not arg.startswith("--"):
            positional.append(arg)
            i += 1
            continue
        name = arg[2:]
        if name not in allowed:
            raise SystemExit(f"Nieznana opcja: {arg}\n\n{USAGE}")
        if i + 1 >= len(args):
            raise SystemExit(f"Opcja {arg} wymaga wartości.")
        options[name] = args[i + 1]
        i += 2
    return positional, options


def record(db, side, args):
    positional, options = split_options(args)
    if len(positional) not in (2, 3):
        raise SystemExit(USAGE)

    price = to_number(positional[0], "Cena")
    qty = to_number(positional[1], "Ilość")

    if len(positional) == 3:
        try:
            datetime.strptime(positional[2], "%Y-%m-%d")
        except ValueError:
            raise SystemExit("Data musi mieć format RRRR-MM-DD.")
        trade_date = positional[2]
    else:
        trade_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    fee = to_fee(options["fee"]) if "fee" in options else None
    fee_currency = options.get("fee-currency", "PLN").upper() if fee is not None else None
    fx_rate = to_number(options["fx"], "Kurs") if "fx" in options else None
    note = options.get("note")

    held = holdings(db)
    if side == "SELL" and qty > held + 1e-9:
        raise SystemExit(
            f"Próba sprzedaży {qty:g}, a zapisany stan to {held:g}. "
            "Jeśli masz ETF kupiony wcześniej, najpierw zapisz go poleceniem buy."
        )

    recorded_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    db.execute(
        """INSERT INTO trades
               (trade_date, side, price, qty, recorded_at, fee, fee_currency, fx_rate, note)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (trade_date, side, price, qty, recorded_at, fee, fee_currency, fx_rate, note),
    )
    db.commit()
    print(f"Zapisano: {trade_date} {side} {qty:g} szt. po {price:.2f} USD")
    if fee is not None:
        print(f"  prowizja {fee:.2f} {fee_currency}")
    if fx_rate is not None:
        print(f"  kurs {fx_rate:.6f} USD/{fee_currency or 'PLN'}")
    if note:
        print(f"  notatka: {note}")
    print(f"Stan wg zapisu: {holdings(db):g} szt.")


def confirm(db, args):
    """Zapisuje decyzję „sygnał obsłużony bez transakcji" dla danej daty."""
    positional, options = split_options(args)
    if len(positional) > 1:
        raise SystemExit(USAGE)

    if positional:
        try:
            datetime.strptime(positional[0], "%Y-%m-%d")
        except ValueError:
            raise SystemExit("Data musi mieć format RRRR-MM-DD.")
        date = positional[0]
    else:
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    note = options.get("note")
    recorded_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    db.execute(
        """INSERT OR REPLACE INTO acks (date, note, recorded_at)
           VALUES (?, ?, ?)""",
        (date, note, recorded_at),
    )
    db.commit()
    print(f"Potwierdzono bez transakcji: {date}")
    if note:
        print(f"  notatka: {note}")
    print(f"Stan wg zapisu bez zmian: {holdings(db):g} szt.")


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

    ack = db.execute(
        "SELECT date, note FROM acks ORDER BY date DESC LIMIT 1"
    ).fetchone()
    if ack:
        print(f"Potwierdzenie bez transakcji: {ack[0]}", end="")
        print(f" ({ack[1]})" if ack[1] else "")

    trades = db.execute(
        """SELECT trade_date, side, qty, price, fee, fee_currency, fx_rate, note
           FROM trades ORDER BY trade_date DESC, id DESC LIMIT 5"""
    ).fetchall()
    if trades:
        print("Ostatnie transakcje:")
        for trade_date, side, qty, price, fee, fee_currency, fx_rate, note in trades:
            print(f"  {trade_date} {side} {qty:g} szt. po {price:.2f} USD", end="")
            if fee is not None:
                print(f", prowizja {fee:.2f} {fee_currency or 'PLN'}", end="")
            if fx_rate is not None:
                print(f", kurs {fx_rate:.6f}", end="")
            print()
            if note:
                print(f"    {note}")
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
        elif command == "confirm":
            confirm(db, sys.argv[2:])
        elif command == "status":
            status(db)
        else:
            raise SystemExit(USAGE)


if __name__ == "__main__":
    main()
