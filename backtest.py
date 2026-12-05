import sqlite3
import sys
from pathlib import Path

DB = Path(__file__).with_name("dfns.db")
WINDOW = 200


def max_drawdown(curve):
    peak = curve[0]
    worst = 0.0
    for value in curve:
        peak = max(peak, value)
        worst = min(worst, value / peak - 1)
    return worst


def main():
    with sqlite3.connect(DB) as db:
        rows = db.execute("SELECT date, close FROM daily_candles ORDER BY date").fetchall()

    if len(rows) < WINDOW + 1:
        print(f"Za mało danych: {len(rows)} sesji, potrzeba {WINDOW + 1}.")
        return 1

    dates = [d for d, _ in rows]
    closes = [c for _, c in rows]

    equity, benchmark = 1.0, 1.0
    curve, bench_curve = [1.0], [1.0]
    position, switches, days_in = 0, 0, 0

    for i in range(WINDOW - 1, len(closes) - 1):
        sma = sum(closes[i - WINDOW + 1:i + 1]) / WINDOW
        target = 1 if closes[i] > sma else 0

        ret = closes[i + 1] / closes[i] - 1
        equity *= 1 + position * ret
        benchmark *= 1 + ret
        days_in += position
        if target != position:
            switches += 1
            position = target
        curve.append(equity)
        bench_curve.append(benchmark)

    total = len(curve) - 1
    print(f"Zakres: {dates[WINDOW - 1]} .. {dates[-1]}  ({total} sesji w symulacji)")
    print(f"Strategia:     {equity - 1:+.2%}   maks. obsunięcie {max_drawdown(curve):.2%}")
    print(f"Kup i trzymaj: {benchmark - 1:+.2%}   maks. obsunięcie {max_drawdown(bench_curve):.2%}")
    print(f"Zmian pozycji: {switches}, dni w rynku: {days_in}/{total} ({days_in / total:.0%})")
    print("Bez prowizji i podatku; wynik nie jest gwarancją przyszłych zwrotów.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
