"""
tools/backtest_realistic.py
---------------------------
Strategy B & C - realistic Zerodha delivery cost model.

Why: the old backtests charged 0.1% per side only. Real CNC delivery costs are
higher, and small positions pay a flat DP charge on top. So the honest question
is: "edge survives real costs-a?"

Cost model (Zerodha equity delivery, 2026):
    Brokerage      : Rs.0 (delivery free)
    STT            : 0.1% buy + 0.1% sell
    Exchange txn   : 0.00322% both sides (NSE)
    SEBI fee       : 0.0001% both sides
    GST            : 18% on (brokerage + exchange + SEBI)
    Stamp duty     : 0.015% buy side only
    DP charge      : Rs.15.34 per scrip on sell (flat) - small trades-ku perisu
    Slippage       : 0.05% per side (liquid NIFTY100 assumption, configurable)

Verified: legacy mode (SLIP=0, only 0.1%/side) reproduces backtest.py exactly,
so the realistic numbers are comparable.

Run:
    venv\\Scripts\\python.exe -X utf8 tools\\backtest_realistic.py
    venv\\Scripts\\python.exe -X utf8 tools\\backtest_realistic.py --slip 0.001
"""

from __future__ import annotations

import argparse
import os
import pickle
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import backtest as bt  # noqa: E402
from backtest import CAPITAL, MAX_HOLD_DAYS, RISK_PER_TRADE  # noqa: E402

UNIVERSE = [
    "CANBK.NS", "PNB.NS", "GAIL.NS", "IDFCFIRSTB.NS", "BANKBARODA.NS",
    "KOTAKBANK.NS", "ZEEL.NS", "ITC.NS", "POWERGRID.NS", "WIPRO.NS",
    "RBLBANK.NS", "BIOCON.NS", "BPCL.NS", "HINDPETRO.NS", "HDFCLIFE.NS",
]
CACHE_DIR = Path(os.environ.get("TEMP", "."))


# --------------------------------------------------------------------------- #
# Cost model
# --------------------------------------------------------------------------- #
@dataclass
class Costs:
    name: str = "realistic"
    brokerage_pct: float = 0.0
    stt_buy_pct: float = 0.001
    stt_sell_pct: float = 0.001
    exch_pct: float = 0.0000322
    sebi_pct: float = 0.000001
    gst: float = 0.18
    stamp_buy_pct: float = 0.00015
    dp_flat: float = 15.34
    slip_pct: float = 0.0005

    def buy_fill(self, px: float) -> float:
        return px * (1 + self.slip_pct)

    def sell_fill(self, px: float) -> float:
        return px * (1 - self.slip_pct)

    def buy_charges(self, value: float) -> float:
        brok = value * self.brokerage_pct
        exch = value * self.exch_pct
        sebi = value * self.sebi_pct
        gst = self.gst * (brok + exch + sebi)
        return (brok + value * self.stt_buy_pct + exch + sebi
                + value * self.stamp_buy_pct + gst)

    def sell_charges(self, value: float, dp: bool = True) -> float:
        brok = value * self.brokerage_pct
        exch = value * self.exch_pct
        sebi = value * self.sebi_pct
        gst = self.gst * (brok + exch + sebi)
        return (brok + value * self.stt_sell_pct + exch + sebi + gst
                + (self.dp_flat if dp else 0.0))


LEGACY = Costs(
    name="legacy 0.1%/side", brokerage_pct=0.001,
    stt_buy_pct=0.0, stt_sell_pct=0.0, exch_pct=0.0, sebi_pct=0.0,
    gst=0.0, stamp_buy_pct=0.0, dp_flat=0.0, slip_pct=0.0,
)


# --------------------------------------------------------------------------- #
# Shared simulator (B and C)
# --------------------------------------------------------------------------- #
def simulate(strategy: str, data, stamps, sym_idx, symbols, costs: Costs,
             rsi_exit: float = 65.0, max_hold: int | None = MAX_HOLD_DAYS,
             volume_filter: bool = False, rsi_filter: bool = False):
    equity = CAPITAL
    committed = 0.0
    peak = CAPITAL
    max_dd = 0.0
    positions: list[dict] = []
    trades: list[dict] = []

    def book(pos, raw_price, shares, reason, ts):
        nonlocal equity, committed, peak, max_dd
        fill = costs.sell_fill(raw_price)
        value = fill * shares
        entry_charges = pos["entry_charges"] * (shares / pos["shares_total"])
        charges = costs.sell_charges(value, dp=(shares == pos["shares_left"]))
        gross = (fill - pos["entry_fill"]) * shares
        pnl = round(gross - charges - entry_charges, 2)
        equity += pnl
        committed -= pos["entry_fill"] * shares
        trades.append({
            "symbol": pos["symbol"], "entry": pos["entry_fill"], "exit": fill,
            "shares": shares, "pnl": pnl, "reason": reason,
            "entry_time": pos["entry_time"], "exit_time": ts,
            "hold_days": pos["hold_days"],
        })
        pos["shares_left"] -= shares
        if equity > peak:
            peak = equity
        if peak > 0:
            max_dd = max(max_dd, (peak - equity) / peak * 100.0)
        if pos["shares_left"] <= 0:
            positions.remove(pos)

    for ts in stamps:
        current = {}
        for symbol in symbols:
            idx = sym_idx[symbol].get(ts)
            if idx is not None:
                current[symbol] = (data[symbol].iloc[idx], idx)
        if not current:
            continue

        # ---- manage open positions ----
        for pos in list(positions):
            if pos["symbol"] not in current:
                continue
            bar, _ = current[pos["symbol"]]
            if pos["last_date"] != bar["date"]:
                pos["hold_days"] += 1
                pos["last_date"] = bar["date"]
            low = float(bar["Low"])
            close = float(bar["Close"])

            if strategy == "B":
                stop = max(pos["initial_stop"], float(bar["low_10"]))
            else:
                stop = pos["stop"]

            if low <= stop:
                book(pos, stop, pos["shares_left"], "STOP", bar.name)
                continue

            if strategy == "C" and float(bar["rsi"]) > rsi_exit:
                book(pos, close, pos["shares_left"], "RSI_EXIT", bar.name)
                continue

            if max_hold is not None and pos["hold_days"] >= max_hold:
                book(pos, close, pos["shares_left"], "MAX_HOLD", bar.name)
                continue
        # ---- new signals ----
        for symbol in symbols:
            if symbol not in current:
                continue
            if any(p["symbol"] == symbol for p in positions):
                continue
            bar, idx = current[symbol]
            if idx < 1:
                continue
            prev = data[symbol].iloc[idx - 1]
            raw_open = float(bar["Open"])
            if not (pd.notna(raw_open) and raw_open > 0):
                continue

            prev_close = float(prev["Close"])
            prev_ema200 = float(prev["ema200"])
            prev_rsi = float(prev["rsi"])
            prev_atr = float(prev["atr"])

            if strategy == "B":
                signal = (prev_close > float(prev["high_20_prev"])
                          and prev_close > prev_ema200)
                if signal and volume_filter:
                    avg_vol = float(prev.get("vol_ma20", 0) or 0)
                    cur_vol = float(prev["Volume"])
                    if avg_vol > 0 and cur_vol < 1.2 * avg_vol:
                        signal = False
                if signal and rsi_filter and prev_rsi > 75.0:
                    signal = False
            else:
                signal = prev_close > prev_ema200 and prev_rsi < 35.0

            if not signal:
                continue
            if prev_atr <= 0:
                continue

            risk_ps = 2.0 * prev_atr
            shares = int(RISK_PER_TRADE / risk_ps)
            shares = min(shares, int((equity - committed) / raw_open))
            if shares < 1:
                continue

            entry_fill = costs.buy_fill(raw_open)
            value = entry_fill * shares
            positions.append({
                "symbol": symbol, "entry_fill": entry_fill,
                "entry_charges": costs.buy_charges(value),
                "shares_total": shares, "shares_left": shares,
                "initial_stop": entry_fill - risk_ps,
                "stop": entry_fill - risk_ps,
                "entry_time": bar.name, "last_date": bar["date"],
                "hold_days": 0,
            })
            committed += value

    # close leftovers
    last_ts = stamps[-1]
    for pos in list(positions):
        df = data[pos["symbol"]]
        i = sym_idx[pos["symbol"]].get(last_ts)
        px = float(df.iloc[i]["Close"]) if i is not None else float(df.iloc[-1]["Close"])
        book(pos, px, pos["shares_left"], "END_OF_DATA", last_ts)

    return trades, equity, max_dd


def stats(trades, equity, dd):
    wins = [t["pnl"] for t in trades if t["pnl"] > 0]
    losses = [t["pnl"] for t in trades if t["pnl"] <= 0]
    return {
        "trades": len(trades),
        "pnl": equity - CAPITAL,
        "win": len(wins) / len(trades) * 100 if trades else 0.0,
        "dd": dd,
        "avg_win": sum(wins) / len(wins) if wins else 0.0,
        "avg_loss": sum(losses) / len(losses) if losses else 0.0,
    }


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
def load_daily(period: str) -> dict[str, pd.DataFrame]:
    cache = CACHE_DIR / f"zbt_1d_cache_{period}.pkl"
    data = pickle.loads(cache.read_bytes()) if cache.exists() else {}
    missing = [s for s in UNIVERSE if s not in data]
    if missing:
        print(f"Daily data download ({period}): {len(missing)} symbols")
        for sym in missing:
            df = bt.fetch_1d(sym, period=period)
            if not df.empty:
                df = df.copy()
                df["vol_ma20"] = df["Volume"].rolling(20, min_periods=1).mean()
                data[sym] = df
        cache.write_bytes(pickle.dumps(data))
    today = date.today()
    return {s: df[df["date"] < today] for s, df in data.items() if not df.empty}


def load_hourly(period: str) -> dict[str, pd.DataFrame]:
    cache = CACHE_DIR / f"zbt_1h_cache_{period}.pkl"
    data = pickle.loads(cache.read_bytes())
    today = date.today()
    return {s: df[df["date"] < today] for s, df in data.items() if not df.empty}


def frames(data):
    symbols = [s for s in UNIVERSE if s in data]
    stamps = sorted(set().union(*[df.index for df in data.values()]))
    idx = {s: {ts: i for i, ts in enumerate(df.index)} for s, df in data.items()}
    return symbols, stamps, idx


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--slip", type=float, default=0.0005, help="slippage per side (0.0005 = 0.05%%)")
    args = ap.parse_args()

    real = Costs(slip_pct=args.slip)

    hourly = load_hourly("365d")
    daily = load_daily("1y")
    h_sym, h_stamps, h_idx = frames(hourly)
    d_sym, d_stamps, d_idx = frames(daily)
    print(f"Universe: {len(h_sym)} pinned stocks")
    print(f"H1 bars: {len(h_stamps)} | daily bars: {len(d_stamps)}")
    print(f"Cost model: STT 0.1%/side + stamp + GST + DP Rs.15.34 + slippage {args.slip*100:.2f}%/side\n")

    # --- parity proof: legacy costs must equal backtest.py -----------------
    bt_trades, bt_cash, bt_dd = bt.run_strategy_c(hourly, h_stamps, h_idx, h_sym)
    my_trades, my_cash, my_dd = simulate("C", hourly, h_stamps, h_idx, h_sym, LEGACY)
    same = (len(bt_trades) == len(my_trades)) and abs(bt_cash - my_cash) < 0.01
    print(f"[parity] legacy C: backtest.py {len(bt_trades)} trades {bt_cash - CAPITAL:+,.2f} | "
          f"my sim {len(my_trades)} trades {my_cash - CAPITAL:+,.2f} -> {'MATCH' if same else 'MISMATCH'}")

    bt_b, bt_b_cash, _ = bt.run_strategy_b(daily, d_stamps, d_idx, d_sym)
    my_b, my_b_cash, _ = simulate("B", daily, d_stamps, d_idx, d_sym, LEGACY, max_hold=None)
    same_b = (len(bt_b) == len(my_b)) and abs(bt_b_cash - my_b_cash) < 0.01
    print(f"[parity] legacy B: backtest.py {len(bt_b)} trades {bt_b_cash - CAPITAL:+,.2f} | "
          f"my sim {len(my_b)} trades {my_b_cash - CAPITAL:+,.2f} -> {'MATCH' if same_b else 'MISMATCH'}\n")

    rows = []
    runs = [
        ("B  (backtest rules)", "B", daily, d_stamps, d_idx, d_sym, {"max_hold": None}),
        ("B  (live filters: vol+RSI)", "B", daily, d_stamps, d_idx, d_sym,
         {"volume_filter": True, "rsi_filter": True, "max_hold": 15}),
        ("C  (live rules, RSI 65)", "C", hourly, h_stamps, h_idx, h_sym, {}),
        ("C  (RSI exit 70 + hold 25d)", "C", hourly, h_stamps, h_idx, h_sym,
         {"rsi_exit": 70.0, "max_hold": 25}),
    ]

    for label, strat, data, stamps, idx, symbols, kw in runs:
        for cost_model in (LEGACY, real):
            tr, cash, dd = simulate(strat, data, stamps, idx, symbols, cost_model, **kw)
            s = stats(tr, cash, dd)
            s["label"] = label
            s["cost"] = cost_model.name
            rows.append(s)

    print("=" * 96)
    print(f"365 days | Rs.10,000 | Rs.150 risk | slippage {args.slip*100:.2f}%/side")
    print("=" * 96)
    print(f"{'Strategy':<32s} {'Cost model':<20s} {'Trades':>7s} {'Win%':>7s} "
          f"{'Net P&L':>10s} {'MaxDD':>7s} {'AvgWin':>8s} {'AvgLoss':>8s}")
    print("-" * 96)
    for r in rows:
        print(f"{r['label']:<32s} {r['cost']:<20s} {r['trades']:>7d} {r['win']:>6.2f}% "
              f"{r['pnl']:>+10,.0f} {r['dd']:>6.2f}% {r['avg_win']:>+8,.0f} {r['avg_loss']:>+8,.0f}")
    print("=" * 96)

    # breakeven cost per trade
    for r in rows:
        if r["cost"].startswith("realistic") and r["trades"]:
            print(f"{r['label']:<32s} cost per trade approx: "
                  f"{abs(r['pnl'] - next(x['pnl'] for x in rows if x['label'] == r['label'] and x['cost'].startswith('legacy'))) / r['trades']:,.0f} Rs")


if __name__ == "__main__":
    main()
