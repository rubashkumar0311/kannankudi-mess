"""
tools/backtest_breadth_b.py
---------------------------
Strategy B (20-day breakout, daily) - breadth test on the WHOLE NIFTY 100.

Why: 15 pinned stocks give only ~38 trades/year -> statistics romba weak.
116 stocks-la test panna "edge irukka illaya" nu theriyum.

Rules (same as backtest.py / live bot):
    Entry : prev Close > 20-day high AND Close > 200 EMA
    Stop  : 2.0x ATR initial, trailing = max(initial, 10-day low)
    Exit  : stop / 15-day hold (live) / end of data
    Risk  : Rs.150 per trade, Rs.10,000 capital cap

Run:
    venv\\Scripts\\python.exe -X utf8 tools\\backtest_breadth_b.py

Note: survivorship bias irukku (ippo NIFTY100-la irukura stocks mattum).
Adhanaala numbers optimistic-a irukkum. Direction-ku mattum use pannunga.
"""

from __future__ import annotations

import os
import pickle
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import backtest as bt  # noqa: E402
from backtest import CAPITAL, RISK_PER_TRADE  # noqa: E402
from screener import get_nifty_100_symbols  # noqa: E402
import pandas as pd  # noqa: E402

CACHE = Path(os.environ.get("TEMP", ".")) / "zbt_1d_nifty100_1y.pkl"
MIN_PRICE, MAX_PRICE = 50.0, 800.0
MIN_AVG_VOL = 300_000


def load_all() -> dict[str, pd.DataFrame]:
    data = pickle.loads(CACHE.read_bytes()) if CACHE.exists() else {}
    universe = get_nifty_100_symbols()
    missing = [s for s in universe if s not in data]
    if missing:
        print(f"Download: {len(missing)} symbols (1y daily)...")
        for i, sym in enumerate(missing, 1):
            try:
                df = bt.fetch_1d(sym, period="1y")
            except Exception:  # noqa: BLE001
                continue
            if not df.empty:
                df = df.copy()
                df["vol_ma20"] = df["Volume"].rolling(20, min_periods=1).mean()
                data[sym] = df
            if i % 25 == 0:
                print(f"  {i}/{len(missing)}")
        CACHE.write_bytes(pickle.dumps(data))
    today = date.today()
    return {s: df[df["date"] < today] for s, df in data.items() if not df.empty}


def liquid(df: pd.DataFrame) -> bool:
    price = float(df["Close"].iloc[-1])
    vol = float(df["vol_ma20"].iloc[-1])
    return MIN_PRICE <= price <= MAX_PRICE and vol >= MIN_AVG_VOL


def simulate_b(data, stamps, sym_idx, symbols, max_hold=None, volume_filter=False,
               rsi_filter=False, costs_pct=0.001):
    equity = CAPITAL
    committed = 0.0
    peak = CAPITAL
    max_dd = 0.0
    positions = []
    trades = []

    def book(pos, px, reason, ts):
        nonlocal equity, committed, peak, max_dd
        pnl = (px - pos["entry"]) * pos["shares"]
        pnl -= costs_pct * (pos["entry"] + px) * pos["shares"]
        equity += pnl
        committed -= pos["entry"] * pos["shares"]
        trades.append({"symbol": pos["symbol"], "pnl": pnl, "reason": reason,
                       "hold": pos["hold_days"]})
        positions.remove(pos)
        peak = max(peak, equity)
        max_dd = max(max_dd, (peak - equity) / peak * 100.0)

    for ts in stamps:
        cur = {}
        for s in symbols:
            i = sym_idx[s].get(ts)
            if i is not None:
                cur[s] = (data[s].iloc[i], i)
        if not cur:
            continue

        for pos in list(positions):
            if pos["symbol"] not in cur:
                continue
            bar, _ = cur[pos["symbol"]]
            if pos["last_date"] != bar["date"]:
                pos["hold_days"] += 1
                pos["last_date"] = bar["date"]
            stop = max(pos["initial_stop"], float(bar["low_10"]))
            if float(bar["Low"]) <= stop:
                book(pos, stop, "STOP", bar.name)
                continue
            if max_hold is not None and pos["hold_days"] >= max_hold:
                book(pos, float(bar["Close"]), "MAX_HOLD", bar.name)

        for s in symbols:
            if s not in cur or any(p["symbol"] == s for p in positions):
                continue
            bar, i = cur[s]
            if i < 1:
                continue
            prev = data[s].iloc[i - 1]
            entry = float(bar["Open"])
            if not (pd.notna(entry) and entry > 0):
                continue
            if not (float(prev["Close"]) > float(prev["high_20_prev"])
                    and float(prev["Close"]) > float(prev["ema200"])):
                continue
            if volume_filter:
                av = float(prev.get("vol_ma20", 0) or 0)
                if av > 0 and float(prev["Volume"]) < 1.2 * av:
                    continue
            if rsi_filter and float(prev["rsi"]) > 75.0:
                continue
            risk_ps = 2.0 * float(prev["atr"])
            if risk_ps <= 0:
                continue
            shares = min(int(RISK_PER_TRADE / risk_ps), int((equity - committed) / entry))
            if shares < 1:
                continue
            positions.append({
                "symbol": s, "entry": entry, "shares": shares,
                "initial_stop": entry - risk_ps, "entry_time": bar.name,
                "last_date": bar["date"], "hold_days": 0,
            })
            committed += entry * shares

    last = stamps[-1]
    for pos in list(positions):
        df = data[pos["symbol"]]
        i = sym_idx[pos["symbol"]].get(last)
        px = float(df.iloc[i]["Close"]) if i is not None else float(df.iloc[-1]["Close"])
        book(pos, px, "END_OF_DATA", last)

    return trades, equity, max_dd


def show(label, trades, equity, dd):
    wins = [t["pnl"] for t in trades if t["pnl"] > 0]
    losses = [t["pnl"] for t in trades if t["pnl"] <= 0]
    edge = (equity - CAPITAL) / len(trades) if trades else 0
    print(f"{label:<30s} {len(trades):>5d} {len(wins)/len(trades)*100 if trades else 0:>6.1f}% "
          f"{equity - CAPITAL:>+9,.0f} {dd:>6.1f}% "
          f"{sum(wins)/len(wins) if wins else 0:>+7,.0f} {sum(losses)/len(losses) if losses else 0:>+7,.0f} "
          f"{edge:>+7.0f}")


def main() -> None:
    data = load_all()
    tradable = {s: df for s, df in data.items() if liquid(df)}
    symbols = sorted(tradable)
    stamps = sorted(set().union(*[df.index for df in tradable.values()]))
    idx = {s: {ts: i for i, ts in enumerate(df.index)} for s, df in tradable.items()}
    print(f"\nUniverse: NIFTY100 {len(data)} fetched -> {len(symbols)} liquid/priced OK")
    print(f"Bars: {len(stamps)} | {str(stamps[0])[:10]} -> {str(stamps[-1])[:10]}")

    print("\n" + "=" * 92)
    print("STRATEGY B BREADTH TEST | 1 year | Rs.10,000 | Rs.150 risk | 0.1%/side costs")
    print("=" * 92)
    print(f"{'Variant':<30s} {'Trades':>5s} {'Win%':>7s} {'Net P&L':>9s} {'MaxDD':>6s} "
          f"{'AvgWin':>7s} {'AvgLoss':>7s} {'Edge/trade':>10s}")
    print("-" * 92)
    for label, kw in [
        ("backtest rules (no hold cap)", {"max_hold": None}),
        ("live rules (vol+RSI, 15d cap)", {"max_hold": 15, "volume_filter": True, "rsi_filter": True}),
        ("vol+RSI, 30d cap", {"max_hold": 30, "volume_filter": True, "rsi_filter": True}),
    ]:
        tr, eq, dd = simulate_b(tradable, stamps, idx, symbols, **kw)
        show(label, tr, eq, dd)
    print("=" * 92)
    print("Edge/trade = total P&L per trade. Costs ~Rs.25/trade, so edge > 25 illainaa real-la loss.")
    print("Survivorship bias irukku - direction-ku mattum.")


if __name__ == "__main__":
    main()
