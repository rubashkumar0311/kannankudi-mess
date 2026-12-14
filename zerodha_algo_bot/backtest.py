"""
backtest.py
-----------
3-Strategy Tournament: CNC delivery swing strategies on audited rules.

Common rules (all strategies):
  - Universe : screener.py auto-selected stocks (NIFTY 100, price Rs. 50-800,
               liquid, price > 200 EMA on 1h)
  - Data     : last 6 months (180 days)
  - Capital  : Rs. 10,000 per strategy (strict cap across ALL simultaneous positions)
  - Risk     : Rs. 150 per trade (strict)
  - Brokerage: 0.1% per side (delivery charges, ~0.2% round-trip)
  - No lookahead bias: entry at NEXT candle's open after signal closes
  - Same-bar rule: if both SL and Target touched in one candle, STOP-LOSS wins
  - No duplicate open trades on same symbol (max 1 position per symbol)
  - LONG-ONLY: Zerodha CNC delivery does not allow overnight shorting

Strategy A (Trend + Stepped Lock)  |  1h candles
  Signal : EMA20 > EMA50, price > EMA200, RSI pullback (45-60) or breakout
  Stop   : ATR-based (2.0x ATR), below entry
  Target : 1:2.5 R:R (5.0x ATR)
  Trail  : T1(20%)=NO, T2(40%)=entry+0.25%, T3(60%)=T1, T4(80%)=T2, T5(100%)=exit

Strategy B (20-Period Breakout)    |  1d candles
  Signal : Close breaks above 20-day High AND price > 200 EMA
  Stop   : 2.0x ATR SL, trailing on 10-day Low
  Target : None (run until 10-day Low or ATR stop)

Strategy C (Uptrend Dip / Mean Rev)|  1h candles
  Signal : Close > 200 EMA AND RSI(14) < 35 (deep dip)
  Stop   : 2.0x ATR SL
  Target : None (exit when RSI > 65 or ATR stop)
"""

from __future__ import annotations

import logging

import numpy as np
import pandas as pd
import yfinance as yf

from screener import screen_stocks, get_nifty_100_symbols
from bull_agent import analyze_bull
from bear_agent import analyze_bear
from judge_agent import judge
from evaluation_store import record_evaluation

CAPITAL = 10_000.0
RISK_PER_TRADE = 150.0
DELIVERY_PCT = 0.001          # 0.1% per side (delivery charges)
MAX_HOLD_DAYS = 15            # max trading days to hold a position
IST = "Asia/Kolkata"

# 5-Level Stepped Trailing Profit Lock (Strategy A)
TRAIL_BE_PCT = 0.0025         # 0.25% above entry (breakeven + brokerage)
TRAIL_LEVELS = [0.20, 0.40, 0.60, 0.80]  # T1-T4 as fractions of (target - entry)

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-8s | %(message)s")
log = logging.getLogger("tournament")


# ============================================================================
# Data helpers
# ============================================================================

def _compute_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1 / period, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1 / period, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    return 100.0 - (100.0 / (1.0 + rs))


def _compute_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high = df["High"]
    low = df["Low"]
    close = df["Close"]
    prev_close = close.shift(1)
    tr = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1 / period, min_periods=period).mean()


def _normalise(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns=str.title)
    idx = df.index
    if idx.tz is None:
        idx = idx.tz_localize("UTC")
    idx = idx.tz_convert(IST)
    df.index = idx
    df = df.between_time("09:15", "15:30")
    df["date"] = df.index.date
    return df


def fetch_1h(symbol: str, period: str = "180d") -> pd.DataFrame:
    df = yf.Ticker(symbol).history(period=period, interval="1h")
    if df.empty:
        return df
    df = _normalise(df)
    if df.empty:
        return df
    df["ema20"] = df["Close"].ewm(span=20, adjust=False).mean()
    df["ema50"] = df["Close"].ewm(span=50, adjust=False).mean()
    df["ema200"] = df["Close"].ewm(span=200, adjust=False).mean()
    df["rsi"] = _compute_rsi(df["Close"], 14)
    df["atr"] = _compute_atr(df, 14)
    df["high_20"] = df["High"].rolling(20, min_periods=1).max()
    df["high_20_prev"] = df["high_20"].shift(1)
    return df.dropna(subset=["ema20", "ema50", "ema200", "rsi", "atr"])


def fetch_1d(symbol: str, period: str = "6mo") -> pd.DataFrame:
    df = yf.Ticker(symbol).history(period=period, interval="1d")
    if df.empty:
        return df
    df = df.rename(columns=str.title)
    idx = df.index
    if idx.tz is None:
        idx = idx.tz_localize("UTC")
    idx = idx.tz_convert(IST)
    df.index = idx
    # Daily candles already represent full trading day; no intraday time filter
    df["date"] = df.index.date
    df["ema200"] = df["Close"].ewm(span=200, adjust=False).mean()
    df["rsi"] = _compute_rsi(df["Close"], 14)
    df["atr"] = _compute_atr(df, 14)
    df["high_20"] = df["High"].rolling(20, min_periods=1).max()
    df["high_20_prev"] = df["high_20"].shift(1)
    df["low_10"] = df["Low"].rolling(10, min_periods=1).min()
    return df.dropna(subset=["ema200", "rsi", "atr", "high_20", "low_10"])


# ============================================================================
# Shared backtest engine (capital tracking, drawdown, position mgmt)
# ============================================================================

class Engine:
    """Shared engine: strict capital cap, no-duplicate-per-symbol,
    same-bar stop-first, drawdown tracking."""

    def __init__(self, all_data: dict[str, pd.DataFrame], all_timestamps: list,
                 symbol_index_map: dict[str, dict]):
        self.all_data = all_data
        self.all_timestamps = all_timestamps
        self.symbol_index_map = symbol_index_map

        self.trades: list[dict] = []
        self.positions: list[dict] = []
        self.committed_capital = 0.0
        self.cash = CAPITAL

        self.peak_capital = CAPITAL
        self.max_drawdown_pct = 0.0

    # -- capital helpers ---------------------------------------------------
    def available_capital(self) -> float:
        return self.cash - self.committed_capital

    def update_drawdown(self, current_capital: float) -> None:
        if current_capital > self.peak_capital:
            self.peak_capital = current_capital
        if self.peak_capital > 0:
            dd = (self.peak_capital - current_capital) / self.peak_capital * 100.0
            if dd > self.max_drawdown_pct:
                self.max_drawdown_pct = dd

    def close_trade(self, pos: dict, exit_price: float, exit_time, reason: str) -> None:
        side = pos["side"]
        if side == "LONG":
            gross_pnl = (exit_price - pos["entry"]) * pos["shares"]
        else:
            gross_pnl = (pos["entry"] - exit_price) * pos["shares"]
        brokerage = DELIVERY_PCT * (pos["entry"] + exit_price) * pos["shares"]
        pnl = round(gross_pnl - brokerage, 2)

        self.trades.append({
            "symbol": pos["symbol"],
            "side": side,
            "entry": pos["entry"],
            "exit": exit_price,
            "shares": pos["shares"],
            "entry_time": pos["entry_time"],
            "exit_time": exit_time,
            "hold_days": pos["hold_days"],
            "pnl": pnl,
            "reason": reason,
        })
        self.cash += pnl
        self.committed_capital -= pos["cost"]
        self.positions.remove(pos)
        self.update_drawdown(self.cash)

    def has_position(self, symbol: str) -> bool:
        return any(p["symbol"] == symbol for p in self.positions)


# ============================================================================
# Strategy A: EMA 20/50/200 + Stepped Trailing (1h)
# ============================================================================

def run_strategy_a(all_data, all_timestamps, symbol_index_map, selected_symbols):
    eng = Engine(all_data, all_timestamps, symbol_index_map)

    for ts in all_timestamps:
        current = {}
        for symbol in selected_symbols:
            if symbol not in all_data:
                continue
            idx_map = symbol_index_map[symbol]
            if ts in idx_map:
                row_idx = idx_map[ts]
                current[symbol] = (all_data[symbol].iloc[row_idx], row_idx)
        if not current:
            continue

        # 1. Manage open positions
        for pos in list(eng.positions):
            symbol = pos["symbol"]
            if symbol not in current:
                continue
            bar, _ = current[symbol]
            bar_date = bar["date"]
            if pos["last_date"] != bar_date:
                pos["hold_days"] += 1
                pos["last_date"] = bar_date

            levels = pos["trail_levels"]
            current_level = pos["trailing_level"]
            high = float(bar["High"])

            # Stepped trailing: T2->entry+0.25%, T3->T1, T4->T2, T5=target
            if current_level == 0 and high >= levels["t2"]:
                pos["trailing_stop"] = pos["entry"] * (1 + TRAIL_BE_PCT)
                pos["trailing_level"] = 1
                current_level = 1
            elif current_level == 1 and high >= levels["t3"]:
                pos["trailing_stop"] = levels["t1"]
                pos["trailing_level"] = 2
                current_level = 2
            elif current_level == 2 and high >= levels["t4"]:
                pos["trailing_stop"] = levels["t2"]
                pos["trailing_level"] = 3
                current_level = 3

            # Same-bar: STOP first
            low = float(bar["Low"])
            if low <= pos["trailing_stop"]:
                eng.close_trade(pos, pos["trailing_stop"], bar.name, "STOP")
                continue
            if high >= pos["target"]:
                eng.close_trade(pos, pos["target"], bar.name, "TARGET")
                continue

            if pos["hold_days"] >= MAX_HOLD_DAYS:
                eng.close_trade(pos, float(bar["Close"]), bar.name, "MAX_HOLD")
                continue

        # 2. New signals (highest bull_score wins)
        candidates = []
        for symbol in selected_symbols:
            if symbol not in current or eng.has_position(symbol):
                continue
            bar, bar_idx = current[symbol]
            if bar_idx < 1:
                continue
            prev = all_data[symbol].iloc[bar_idx - 1]
            entry = float(bar["Open"])
            if not (pd.notna(entry) and entry > 0):
                continue

            prev_close = float(prev["Close"])
            prev_ema20 = float(prev["ema20"])
            prev_ema50 = float(prev["ema50"])
            prev_ema200 = float(prev["ema200"])
            prev_rsi = float(prev["rsi"])
            prev_high_20_prev = float(prev["high_20_prev"])

            if (prev_ema20 > prev_ema50 and prev_close > prev_ema200
                    and prev_close > prev_ema20):
                rsi_pullback = 45.0 <= prev_rsi <= 60.0
                breakout = prev_close > prev_high_20_prev
                if rsi_pullback or breakout:
                    cap = eng.available_capital()
                    bull = analyze_bull(all_data[symbol], bar_idx,
                                        capital_available=cap)
                    bear = analyze_bear(all_data[symbol], bar_idx,
                                        shares=bull["shares"], entry=entry)
                    verdict = judge(bull, bear, "LONG")
                    record_evaluation(
                        symbol=symbol,
                        signal_side="LONG",
                        bull_score=bull["bull_score"],
                        bear_score=bear["bear_risk_score"],
                        rr=verdict["rr"],
                        decision=verdict["decision"],
                        reasoning=verdict["reasoning"],
                    )
                    if verdict["decision"] == "BUY" and bull["shares"] >= 1:
                        cost = bull["shares"] * entry
                        if cost <= eng.available_capital():
                            candidates.append({
                                "symbol": symbol, "entry": entry,
                                "bull": bull, "bear": bear, "verdict": verdict,
                                "cost": cost,
                            })

        if candidates:
            candidates.sort(key=lambda c: c["bull"]["bull_score"], reverse=True)
            best = candidates[0]
            levels = compute_trail_levels(best["entry"], best["bull"]["target"])
            position = {
                "symbol": best["symbol"], "side": "LONG",
                "entry": best["entry"], "cost": best["cost"],
                "initial_stop": best["bull"]["stop"],
                "trailing_stop": best["bull"]["stop"],
                "trail_stop": best["entry"] * (1 + TRAIL_BE_PCT),
                "trailing_level": 0,
                "trail_levels": levels,
                "target": best["bull"]["target"],
                "shares": best["bull"]["shares"],
                "risk_per_share": best["bull"]["risk_per_share"],
                "entry_time": current[best["symbol"]][0].name,
                "hold_days": 0,
                "last_date": current[best["symbol"]][0]["date"],
            }
            eng.positions.append(position)
            eng.committed_capital += best["cost"]

    # Close remaining
    last_ts = all_timestamps[-1]
    for pos in list(eng.positions):
        symbol = pos["symbol"]
        df = all_data[symbol]
        idx_map = symbol_index_map[symbol]
        exit_bar = df.iloc[idx_map[last_ts]] if last_ts in idx_map else df.iloc[-1]
        eng.close_trade(pos, float(exit_bar["Close"]), exit_bar.name, "END_OF_DATA")

    return eng.trades, eng.cash, eng.max_drawdown_pct


# ============================================================================
# Strategy B: 20-Period Breakout (1d)
# ============================================================================

def run_strategy_b(all_data, all_timestamps, symbol_index_map, selected_symbols):
    eng = Engine(all_data, all_timestamps, symbol_index_map)

    for ts in all_timestamps:
        current = {}
        for symbol in selected_symbols:
            if symbol not in all_data:
                continue
            idx_map = symbol_index_map[symbol]
            if ts in idx_map:
                row_idx = idx_map[ts]
                current[symbol] = (all_data[symbol].iloc[row_idx], row_idx)
        if not current:
            continue

        # 1. Manage open positions (trailing stop = max(initial_stop, 10-day low))
        for pos in list(eng.positions):
            symbol = pos["symbol"]
            if symbol not in current:
                continue
            bar, _ = current[symbol]
            bar_date = bar["date"]
            if pos["last_date"] != bar_date:
                pos["hold_days"] += 1
                pos["last_date"] = bar_date

            low = float(bar["Low"])
            close = float(bar["Close"])

            # Trailing stop: max of initial ATR stop and 10-day low
            trail_stop = max(pos["initial_stop"], float(bar["low_10"]))
            pos["trailing_stop"] = trail_stop

            # Same-bar: STOP first
            if low <= trail_stop:
                eng.close_trade(pos, trail_stop, bar.name, "STOP")
                continue

        # 2. New signals (one per symbol max)
        for symbol in selected_symbols:
            if symbol not in current or eng.has_position(symbol):
                continue
            bar, bar_idx = current[symbol]
            if bar_idx < 1:
                continue
            prev = all_data[symbol].iloc[bar_idx - 1]
            entry = float(bar["Open"])
            if not (pd.notna(entry) and entry > 0):
                continue

            prev_close = float(prev["Close"])
            prev_high_20_prev = float(prev["high_20_prev"])
            prev_ema200 = float(prev["ema200"])
            prev_atr = float(prev["atr"])

            # Breakout: Close above 20-day high AND above 200 EMA
            if prev_close > prev_high_20_prev and prev_close > prev_ema200:
                cap = eng.available_capital()
                risk_per_share = 2.0 * prev_atr
                shares_by_risk = int(RISK_PER_TRADE / risk_per_share) if risk_per_share > 0 else 0
                shares_by_capital = int(cap / entry) if entry > 0 else 0
                shares = max(min(shares_by_risk, shares_by_capital), 0)
                if shares < 1:
                    continue
                cost = shares * entry
                if cost > eng.available_capital():
                    continue

                stop = entry - risk_per_share
                bar_date = bar["date"]
                position = {
                    "symbol": symbol, "side": "LONG",
                    "entry": entry, "cost": cost,
                    "initial_stop": stop,
                    "trailing_stop": stop,
                    "trail_stop": entry * (1 + TRAIL_BE_PCT),
                    "trailing_level": 0,
                    "trail_levels": {},
                    "target": entry + risk_per_share * 2.5,  # not used
                    "shares": shares,
                    "risk_per_share": risk_per_share,
                    "entry_time": bar.name,
                    "hold_days": 0,
                    "last_date": bar_date,
                }
                eng.positions.append(position)
                eng.committed_capital += cost

    last_ts = all_timestamps[-1]
    for pos in list(eng.positions):
        symbol = pos["symbol"]
        df = all_data[symbol]
        idx_map = symbol_index_map[symbol]
        exit_bar = df.iloc[idx_map[last_ts]] if last_ts in idx_map else df.iloc[-1]
        eng.close_trade(pos, float(exit_bar["Close"]), exit_bar.name, "END_OF_DATA")

    return eng.trades, eng.cash, eng.max_drawdown_pct


# ============================================================================
# Strategy C: Uptrend Dip / Mean Reversion (1h)
# ============================================================================

def run_strategy_c(all_data, all_timestamps, symbol_index_map, selected_symbols):
    eng = Engine(all_data, all_timestamps, symbol_index_map)

    for ts in all_timestamps:
        current = {}
        for symbol in selected_symbols:
            if symbol not in all_data:
                continue
            idx_map = symbol_index_map[symbol]
            if ts in idx_map:
                row_idx = idx_map[ts]
                current[symbol] = (all_data[symbol].iloc[row_idx], row_idx)
        if not current:
            continue

        # 1. Manage open positions (exit on RSI > 65 or ATR stop)
        for pos in list(eng.positions):
            symbol = pos["symbol"]
            if symbol not in current:
                continue
            bar, _ = current[symbol]
            bar_date = bar["date"]
            if pos["last_date"] != bar_date:
                pos["hold_days"] += 1
                pos["last_date"] = bar_date

            low = float(bar["Low"])
            close = float(bar["Close"])
            rsi = float(bar["rsi"])

            # Same-bar: STOP first
            if low <= pos["trailing_stop"]:
                eng.close_trade(pos, pos["trailing_stop"], bar.name, "STOP")
                continue
            if rsi > 65.0:
                eng.close_trade(pos, close, bar.name, "RSI_EXIT")
                continue

            if pos["hold_days"] >= MAX_HOLD_DAYS:
                eng.close_trade(pos, close, bar.name, "MAX_HOLD")
                continue

        # 2. New signals (one per symbol max)
        for symbol in selected_symbols:
            if symbol not in current or eng.has_position(symbol):
                continue
            bar, bar_idx = current[symbol]
            if bar_idx < 1:
                continue
            prev = all_data[symbol].iloc[bar_idx - 1]
            entry = float(bar["Open"])
            if not (pd.notna(entry) and entry > 0):
                continue

            prev_close = float(prev["Close"])
            prev_ema200 = float(prev["ema200"])
            prev_rsi = float(prev["rsi"])
            prev_atr = float(prev["atr"])

            # Deep dip in uptrend: Close > 200 EMA AND RSI < 35
            if prev_close > prev_ema200 and prev_rsi < 35.0:
                cap = eng.available_capital()
                risk_per_share = 2.0 * prev_atr
                shares_by_risk = int(RISK_PER_TRADE / risk_per_share) if risk_per_share > 0 else 0
                shares_by_capital = int(cap / entry) if entry > 0 else 0
                shares = max(min(shares_by_risk, shares_by_capital), 0)
                if shares < 1:
                    continue
                cost = shares * entry
                if cost > eng.available_capital():
                    continue

                stop = entry - risk_per_share
                position = {
                    "symbol": symbol, "side": "LONG",
                    "entry": entry, "cost": cost,
                    "initial_stop": stop,
                    "trailing_stop": stop,
                    "trail_stop": entry * (1 + TRAIL_BE_PCT),
                    "trailing_level": 0,
                    "trail_levels": {},
                    "target": entry + risk_per_share * 2.5,
                    "shares": shares,
                    "risk_per_share": risk_per_share,
                    "entry_time": bar.name,
                    "hold_days": 0,
                    "last_date": bar["date"],
                }
                eng.positions.append(position)
                eng.committed_capital += cost

    last_ts = all_timestamps[-1]
    for pos in list(eng.positions):
        symbol = pos["symbol"]
        df = all_data[symbol]
        idx_map = symbol_index_map[symbol]
        exit_bar = df.iloc[idx_map[last_ts]] if last_ts in idx_map else df.iloc[-1]
        eng.close_trade(pos, float(exit_bar["Close"]), exit_bar.name, "END_OF_DATA")

    return eng.trades, eng.cash, eng.max_drawdown_pct


# ============================================================================
# Helper
# ============================================================================

def compute_trail_levels(entry: float, target: float) -> dict:
    distance = target - entry
    return {
        "t1": entry + TRAIL_LEVELS[0] * distance,
        "t2": entry + TRAIL_LEVELS[1] * distance,
        "t3": entry + TRAIL_LEVELS[2] * distance,
        "t4": entry + TRAIL_LEVELS[3] * distance,
        "t5": target,
    }


# ============================================================================
# Main tournament
# ============================================================================

def build_symbol_data(selected_symbols, timeframe):
    """Fetch data for all symbols at given timeframe, build unified timeline."""
    all_data: dict[str, pd.DataFrame] = {}
    for symbol in selected_symbols:
        if timeframe == "1h":
            df = fetch_1h(symbol)
        else:
            df = fetch_1d(symbol)
        if not df.empty:
            all_data[symbol] = df

    if not all_data:
        return {}, [], {}

    all_timestamps = sorted(set().union(*[df.index for df in all_data.values()]))
    symbol_index_map = {}
    for symbol, df in all_data.items():
        symbol_index_map[symbol] = {ts: i for i, ts in enumerate(df.index)}

    return all_data, all_timestamps, symbol_index_map


def main() -> None:
    # --- Step 1: Auto-select stocks via screener ---------------------------
    universe = get_nifty_100_symbols()
    selected_symbols = screen_stocks(universe, max_selected=15)
    if not selected_symbols:
        log.error("No stocks selected by screener. Exiting.")
        return

    log.info(f"\n=== Tournament on {len(selected_symbols)} auto-selected stocks ===")

    strategies = [
        ("A: Trend + Stepped Lock (1h)", "1h", run_strategy_a),
        ("B: 20-Period Breakout (1d)", "1d", run_strategy_b),
        ("C: Uptrend Dip / Mean Rev (1h)", "1h", run_strategy_c),
    ]

    results = []

    for name, tf, func in strategies:
        log.info(f"\n--- Running {name} ---")
        all_data, all_timestamps, symbol_index_map = build_symbol_data(
            selected_symbols, tf)
        if not all_data:
            log.warning(f"{name}: no data, skipping")
            continue

        trades, ending_capital, max_dd = func(
            all_data, all_timestamps, symbol_index_map, selected_symbols)

        total_pnl = ending_capital - CAPITAL
        wins = [t for t in trades if t["pnl"] > 0]
        losses = [t for t in trades if t["pnl"] < 0]
        win_rate = (len(wins) / len(trades) * 100) if trades else 0.0

        results.append({
            "name": name,
            "trades": len(trades),
            "wins": len(wins),
            "losses": len(losses),
            "win_rate": win_rate,
            "pnl": total_pnl,
            "max_dd": max_dd,
            "ending_capital": ending_capital,
        })

    # --- Print comparison table -------------------------------------------
    print("\n" + "=" * 78)
    print("3-STRATEGY TOURNAMENT  |  180 days  |  Rs. 10,000 capital  |  Rs. 150 risk/trade")
    print("=" * 78)
    print(f"{'Strategy':<32s} {'Trades':>7s} {'Win%':>7s} {'Net P&L':>12s} {'MaxDD':>8s} {'End Capital':>13s}")
    print("-" * 78)
    for r in results:
        print(f"{r['name']:<32s} {r['trades']:>7d} {r['win_rate']:>6.2f}% "
              f"{r['pnl']:>+11,.2f} {r['max_dd']:>7.2f}% {r['ending_capital']:>12,.2f}")
    print("=" * 78)

    for r in results:
        print(f"\n{r['name']}:")
        print(f"  Total trades : {r['trades']}")
        print(f"  Winning      : {r['wins']}  ({r['win_rate']:.2f}%)")
        print(f"  Losing       : {r['losses']}")
        print(f"  Net P&L      : Rs. {r['pnl']:+,.2f}")
        print(f"  Max drawdown : {r['max_dd']:.2f}%")
        print(f"  Ending cap   : Rs. {r['ending_capital']:,.2f}")


if __name__ == "__main__":
    main()
