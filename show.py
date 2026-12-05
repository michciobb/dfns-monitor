import sqlite3
from pathlib import Path

DB = Path(__file__).with_name("dfns.db")
LIMIT = 15

with sqlite3.connect(DB) as db:
    rows = db.execute(
        "SELECT date, open, high, low, close, volume FROM daily_candles ORDER BY date DESC LIMIT ?",
        (LIMIT,),
    ).fetchall()

print(f"{'data':<12}{'open':>8}{'high':>8}{'low':>8}{'close':>8}{'zmiana':>9}{'wolumen':>10}")
previous = None
for date, o, h, l, c, v in reversed(rows):
    change = "" if previous is None else f"{(c / previous - 1) * 100:+.2f}%"
    print(f"{date:<12}{o:>8.2f}{h:>8.2f}{l:>8.2f}{c:>8.2f}{change:>9}{v:>10}")
    previous = c
