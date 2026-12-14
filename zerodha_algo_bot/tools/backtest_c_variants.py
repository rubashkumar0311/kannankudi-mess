"""
tools/backtest_c_variants.py
----------------------------
Strategy C (Uptrend Dip RSI<35, 1h) - profit improvement variants.

Baseline C logic (same as live_paper_bot.py / backtest.py):
    Entry : prev bar Close > 200 EMA AND prev RSI < 35  -> buy next bar Open
    Stop  : entry - 2.0 * ATR (never moved)
    Exit  : RSI > 65, stop hit, or 15 trading days
    Risk  : Rs.150 per trade, capital cap Rs.10,000, 0.1% brokerage per side

Variants tested:
    - breakeven stop, chandelier trailing stop, partial profit booking
    - RSI exit level sensitivity

Method notes (important):
    * UNIVERSE is PINNED (see below). Screener selection changes every 15 min,
      so pinning is the only way to compare variants fairly.
    * Even so, one single trade (IDFCFIRSTB +851) decides the result of the
      180-day window -> that fragility is reported, not hidden.
    * Same-bar rule: stop wins over target (conservative).
    * No lookahead: entry at the OPEN of the bar after the signal bar.
    * Today's incomplete bars are dropped (no half-candle marking).
    * Long only (Zerodha CNC delivery).

Run:
    venv\\Scripts\\python.exe -X utf8 tools\\backtest_c_variants.py
    set BT_PERIOD=365d  (longer robustness window)
"""

from __future__ import annotations

import os
import pickle
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backtest import CAPITAL, DELIVERY_PCT, MAX_HOLD_DAYS, RISK_PER_TRADE  # noqa: E402
from backtest import fetch_1h  # noqa: E402

PERIOD = os.getenv("BT_PERIOD", "180d")
CACHE = Path(os.environ.get("TEMP", ".")) / f"zbt_1h_cache_{PERIOD}.pkl"

# Screener selection on 2026-12-14 11:00 (same 15 stocks the live bot scans).
# Pinned so every variant runs on the identical universe.
UNIVERSE = [
    "CANBK.NS", "PNB.NS", "GAIL.NS", "IDFCFIRSTB.NS", "BANKBARODA.NS",
    "KOTAKBANK.NS", "ZEEL.NS", "ITC.NS", "POWERGRID.NS", "WIPRO.NS",
    "RBLBANK.NS", "BIOCON.NS", "BPCL.NS", "HINDPETRO.NS", "HDFCLIFE.NS",
]


# --------------------------------------------------------------------------- #
# Variant definitions
# --------------------------------------------------------------------------- #
@dataclass
class Variant:
    name: str
    be_at_r: float | None = None          # move stop to entry after +X R
    trail_atr: float | None = None        # chandelier: highest high - k*ATR
    trail_from_r: float = 1.0             # start trailing only after +X R
    partials: list[tuple[float, float]] = field(default_factory=list)  # (R, fraction)
    rsi_exit: float = 65.0                # profit-book level
    max_hold: int = MAX_HOLD_DAYS
    max_open: int | None = None
    max_new_per_bar: int | None = None


VARIANTS = [
    Variant("baseline (live ippo irukkiradhu)"),
    # ---- trailing / partial booking ----
    Variant("stop -> breakeven @1R", be_at_r=1.0),
    Variant("chandelier trail 2xATR @1R", trail_atr=2.0, trail_from_r=1.0),
    Variant("chandelier trail 3xATR @1.5R", trail_atr=3.0, trail_from_r=1.5),
    Variant("50% book @1R + breakeven", be_at_r=1.0, partials=[(1.0, 0.5)]),
    Variant("50% book @1R + trail 2xATR", trail_atr=2.0, trail_from_r=1.0, partials=[(1.0, 0.5)]),
    Variant("33%@1R + 33%@2R + trail 2xATR", trail_atr=2.0, trail_from_r=1.0,
            partials=[(1.0, 1 / 3), (2.0, 0.5)]),
    Variant("25% book @2R + trail 3xATR @2R", trail_atr=3.0, trail_from_r=2.0,
            partials=[(2.0, 0.25)]),
    # ---- exit sensitivity (no trailing) ----
    Variant("RSI exit 70 (65 badhil)", rsi_exit=70.0),
    Variant("RSI exit 75 (65 badhil)", rsi_exit=75.0),
    Variant("RSI exit 70 + hold 25d", rsi_exit=70.0, max_hold=25),
    Variant("stop 1.5xATR (tighter)"),
    # ---- live caps sanity check ----
    Variant("baseline + live caps (max5 / max3)", max_open=5, max_new_per_bar=3),
]


# --------------------------------------------------------------------------- #
# Simulation
# --------------------------------------------------------------------------- #
def simulate(all_data, all_timestamps, sym_idx, symbols, v: Variant, atr_mult: float = 2.0):
    cash = CAPITAL
    committed = 0.0
    peak = CAPITAL
    max_dd = 0.0
    positions: list[dict] = []
    legs: list[dict] = []

    def book(pos, price, shares, reason, ts):
        nonlocal cash, committed, peak, max_dd
        gross = (price - pos["entry"]) * shares
        brokerage = DELIVERY_PCT * (pos["entry"] + price) * shares
        pnl = round(gross - brokerage, 2)
        cash += pnl
        committed -= pos["entry"] * shares
        legs.append({
            "symbol": pos["symbol"], "entry": pos["entry"], "exit": price,
            "shares": shares, "pnl": pnl, "reason": reason,
            "entry_time": pos["entry_time"], "exit_time": ts,
            "hold_days": pos["hold_days"],
        })
        pos["shares_left"] -= shares
        pos["realized"] += pnl
        if cash > peak:
            peak = cash
        if peak > 0:
            dd = (peak - cash) / peak * 100.0
            max_dd = max(max_dd, dd)
        if pos["shares_left"] <= 0:
            positions.remove(pos)

    for ts in all_timestamps:
        current = {}
        for symbol in symbols:
            if symbol not in all_data:
                continue
            idx = sym_idx[symbol].get(ts)
            if idx is not None:
                current[symbol] = (all_data[symbol].iloc[idx], idx)
        if not current:
            continue

        # ---------------- 1. manage open positions ----------------
        for pos in list(positions):
            if pos["symbol"] not in current:
                continue
            bar, _ = current[pos["symbol"]]
            if pos["last_date"] != bar["date"]:
                pos["hold_days"] += 1
                pos["last_date"] = bar["date"]

            low = float(bar["Low"])
            high = float(bar["High"])
            close = float(bar["Close"])
            rsi = float(bar["rsi"])

            # stop-first inside one candle (conservative)
            if low <= pos["stop"]:
                book(pos, pos["stop"], pos["shares_left"], "STOP", bar.name)
                continue

            # partial booking levels
            for level_r, frac in v.partials:
                key = (level_r, frac)
                if key in pos["done"]:
                    continue
                target = pos["entry"] + level_r * pos["risk_per_share"]
                if high >= target:
                    qty = min(max(int(round(pos["shares_total"] * frac)), 1), pos["shares_left"])
                    if qty >= 1:
                        book(pos, target, qty, f"BOOK_{level_r}R", bar.name)
                    pos["done"].add(key)
                    if pos["shares_left"] <= 0:
                        break
            if pos["shares_left"] <= 0:
                continue

            if rsi > v.rsi_exit:
                book(pos, close, pos["shares_left"], "RSI_EXIT", bar.name)
                continue
            if pos["hold_days"] >= v.max_hold:
                book(pos, close, pos["shares_left"], "MAX_HOLD", bar.name)
                continue

            # trailing / breakeven updates apply from the NEXT bar
            pos["high_water"] = max(pos["high_water"], high)
            gain_r = (pos["high_water"] - pos["entry"]) / pos["risk_per_share"]
            if v.be_at_r is not None and gain_r >= v.be_at_r:
                pos["stop"] = max(pos["stop"], pos["entry"] * 1.0025)
            if v.trail_atr is not None and gain_r >= v.trail_from_r:
                pos["stop"] = max(pos["stop"], pos["high_water"] - v.trail_atr * pos["atr0"])

        # ---------------- 2. new signals ----------------
        new_now = 0
        for symbol in symbols:
            if symbol not in current:
                continue
            if any(p["symbol"] == symbol for p in positions):
                continue
            if v.max_open is not None and len(positions) >= v.max_open:
                break
            if v.max_new_per_bar is not None and new_now >= v.max_new_per_bar:
                break

            bar, idx = current[symbol]
            if idx < 1:
                continue
            prev = all_data[symbol].iloc[idx - 1]
            entry = float(bar["Open"])
            if not (pd.notna(entry) and entry > 0):
                continue
            if not (float(prev["Close"]) > float(prev["ema200"]) and float(prev["rsi"]) < 35.0):
                continue

            risk_ps = atr_mult * float(prev["atr"])
            if risk_ps <= 0:
                continue
            shares = int(RISK_PER_TRADE / risk_ps)
            shares = min(shares, int((cash - committed) / entry))
            if shares < 1:
                continue

            positions.append({
                "symbol": symbol, "entry": entry, "shares_total": shares,
                "shares_left": shares, "risk_per_share": risk_ps, "atr0": risk_ps / atr_mult,
                "stop": entry - risk_ps, "initial_stop": entry - risk_ps,
                "high_water": entry, "entry_time": bar.name,
                "last_date": bar["date"], "hold_days": 0,
                "realized": 0.0, "done": set(),
            })
            committed += shares * entry
            new_now += 1

    # close leftovers at last close
    last_ts = all_timestamps[-1]
    for pos in list(positions):
        df = all_data[pos["symbol"]]
        idx = sym_idx[pos["symbol"]].get(last_ts)
        px = float(df.iloc[idx]["Close"]) if idx is not None else float(df.iloc[-1]["Close"])
        book(pos, px, pos["shares_left"], "END_OF_DATA", last_ts)

    # position-level aggregation (partial legs combined into one trade)
    trades = {}
    for leg in legs:
        key = (leg["symbol"], leg["entry_time"])
        t = trades.setdefault(key, {
            "symbol": leg["symbol"], "entry_time": leg["entry_time"],
            "exit_time": leg["exit_time"], "pnl": 0.0, "hold_days": leg["hold_days"],
            "reasons": [],
        })
        t["pnl"] += leg["pnl"]
        t["exit_time"] = leg["exit_time"]
        t["hold_days"] = max(t["hold_days"], leg["hold_days"])
        t["reasons"].append(leg["reason"])
    return list(trades.values()), cash, max_dd, len(legs)


def load_data() -> dict[str, pd.DataFrame]:
    if CACHE.exists():
        data = pickle.loads(CACHE.read_bytes())
        print(f"Cache use panren: {CACHE.name}")
    else:
        data = {}
    missing = [s for s in UNIVERSE if s not in data]
    if missing:
        print(f"Download panren ({PERIOD}): {', '.join(missing)}")
        for sym in missing:
            df = fetch_1h(sym, period=PERIOD)
            if not df.empty:
                data[sym] = df
        CACHE.write_bytes(pickle.dumps(data))
    # drop today's incomplete bars
    today = date.today()
    data = {s: df[df["date"] < today] for s, df in data.items()}
    return {s: df for s, df in data.items() if not df.empty}


def main() -> None:
    all_data = load_data()
    symbols = [s for s in UNIVERSE if s in all_data]
    stamps = sorted(set().union(*[df.index for df in all_data.values()]))
    sym_idx = {s: {ts: i for i, ts in enumerate(df.index)} for s, df in all_data.items()}
    print(f"{len(symbols)} stocks | {len(stamps)} hourly bars | {str(stamps[0])[:10]} -> {str(stamps[-1])[:10]}")

    rows = []
    for v in VARIANTS:
        atr_mult = 1.5 if "1.5xATR" in v.name else 2.0
        trades, cash, dd, legs = simulate(all_data, stamps, sym_idx, symbols, v, atr_mult=atr_mult)
        wins = [t for t in trades if t["pnl"] > 0]
        losses = [t for t in trades if t["pnl"] <= 0]
        gross_win = sum(t["pnl"] for t in wins)
        gross_loss = -sum(t["pnl"] for t in losses)
        rows.append({
            "name": v.name, "trades": len(trades), "legs": legs,
            "win": len(wins) / len(trades) * 100 if trades else 0.0,
            "pnl": cash - CAPITAL, "dd": dd,
            "avg_win": gross_win / len(wins) if wins else 0.0,
            "avg_loss": -gross_loss / len(losses) if losses else 0.0,
            "pf": gross_win / gross_loss if gross_loss > 0 else float("inf"),
            "hold": sum(t["hold_days"] for t in trades) / len(trades) if trades else 0.0,
            "best": max((t["pnl"] for t in trades), default=0.0),
        })

    base = rows[0]
    print("\n" + "=" * 108)
    print(f"STRATEGY C VARIANTS | {PERIOD} | Rs.10,000 | Rs.150 risk/trade | 0.1% brokerage/side | universe pinned (15)")
    print("=" * 108)
    print(f"{'Variant':<38s} {'Trades':>7s} {'Win%':>7s} {'Net P&L':>10s} {'vs base':>10s} "
          f"{'MaxDD':>7s} {'PF':>5s} {'AvgWin':>8s} {'AvgLoss':>8s} {'Best':>7s}")
    print("-" * 108)
    for r in rows:
        print(f"{r['name']:<38s} {r['trades']:>7d} {r['win']:>6.2f}% {r['pnl']:>+10,.0f} "
              f"{r['pnl'] - base['pnl']:>+10,.0f} {r['dd']:>6.2f}% {r['pf']:>5.2f} "
              f"{r['avg_win']:>+8,.0f} {r['avg_loss']:>+8,.0f} {r['best']:>+7,.0f}")
    print("=" * 108)

    # concentration check - how much of profit comes from one trade?
    trades, cash, _, _ = simulate(all_data, stamps, sym_idx, symbols, VARIANTS[0])
    pnls = sorted((t["pnl"] for t in trades), reverse=True)
    print(f"\nBaseline concentration: top trade {pnls[0]:+,.0f} | "
          f"top 3 {sum(pnls[:3]):+,.0f} | total {sum(pnls):+,.0f} | "
          f"without top trade {sum(pnls) - pnls[0]:+,.0f}")
    print("Net P&L after brokerage. Same-bar stop-first. No lookahead. Past data - future guarantee illa.")


if __name__ == "__main__":
    main()
