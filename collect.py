import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

SYMBOL = "DFNS.L"
DB_PATH = Path(__file__).with_name("dfns.db")
URL = f"https://query1.finance.yahoo.com/v8/finance/chart/{SYMBOL}?interval=1d&range=5y"
# Świeca z dzisiejszą datą jest zapisywana dopiero po tej godzinie UTC (sesja na pewno zakończona).
SESSION_DONE_UTC_HOUR = 17


def fetch():
    request = Request(URL, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def main():
    now = datetime.now(timezone.utc)
    try:
        data = fetch()
    except (HTTPError, URLError, TimeoutError, ValueError) as error:
        print(f"{now:%Y-%m-%d %H:%M} UTC BŁĄD pobierania: {error}")
        return 1

    chart = data.get("chart", {})
    if chart.get("error") or not chart.get("result"):
        print(f"{now:%Y-%m-%d %H:%M} UTC BŁĄD Yahoo: {chart.get('error')}")
        return 1

    result = chart["result"][0]
    meta = result["meta"]
    if meta.get("currency") != "USD" or meta.get("exchangeName") != "LSE":
        print(f"BŁĄD: nieoczekiwana waluta/giełda: {meta.get('currency')} {meta.get('exchangeName')}")
        return 1

    quote = result["indicators"]["quote"][0]
    rows = []
    for i, ts in enumerate(result.get("timestamp") or []):
        o, h, l, c, v = (quote[k][i] for k in ("open", "high", "low", "close", "volume"))
        if None in (o, h, l, c):
            continue
        day = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
        if day == f"{now:%Y-%m-%d}" and now.hour < SESSION_DONE_UTC_HOUR:
            continue  # świeca z trwającej sesji
        rows.append((day, o, h, l, c, v or 0))

    with sqlite3.connect(DB_PATH) as db:
        db.execute(
            """CREATE TABLE IF NOT EXISTS daily_candles (
                   date TEXT PRIMARY KEY,
                   open REAL, high REAL, low REAL, close REAL, volume INTEGER)"""
        )
        before = db.execute("SELECT COUNT(*) FROM daily_candles").fetchone()[0]
        db.executemany(
            "INSERT OR REPLACE INTO daily_candles VALUES (?,?,?,?,?,?)", rows
        )
        after, last = db.execute("SELECT COUNT(*), MAX(date) FROM daily_candles").fetchone()

    print(f"{now:%Y-%m-%d %H:%M} UTC OK: nowych świec {after - before}, razem {after}, ostatnia sesja {last}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

