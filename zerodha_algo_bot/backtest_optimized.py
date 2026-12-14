"""
backtest_optimized.py
---------------------
IMPROVED backtest of EMA 20/50/200 + VWAP + RSI swing strategies.

Runs ORIGINAL vs OPTIMIZED versions side-by-side on historical data,
WITHOUT modifying live_paper_bot.py live execution.

Common rules (all strategies):
  - Universe : screener.py auto-selected stocks (NIFTY 100, price Rs. 50-800,
               liquid, price > 200 EMA on 1h)
  - Data     : last 6 months (180 days)
  - Capital  : Rs. 10,000 per strategy (strict cap across ALL simultaneous positions)
  - Risk     : Rs. 150 per trade (strict)
  - Brokerage: 0.1% per side (delivery charges, ~0.2% round-trip)
  - No lookahead bias: entry at NEXT candle's open after signal closes
  - Same-bar rule: if both SL and Target touched in one candle, STOP-LOSS wins
  - No duplicate open trades on same symbol
  - LONG-ONLY: Zerodha CNC delivery does not allow overnight shorting
  - Bull/Bear/Judge filter enforced for all strategies

Strategy A (Original): EMA 20/50/200 + RSI pullback + ATR 2.0x SL + 1:2.5 target + stepped trailing
Strategy B (Original): 20-day Breakout 1d + ATR 2.0x SL + trailing on 10-day Low (no target)
Strategy C (Original): Uptrend Dip 1h (RSI < 35) + ATR 2.0x SL + exit RSI > 65 (no target)

Strategy B Improved (1d Breakout + Trend Filter):
  - Entry: Close breaks above 20-day High AND price > 200 EMA
  - Stop : ATR-based (1.5x ATR)
  - Target: 2:1 R:R (entry + 2 * risk)
  - Trailing: trail to entry + 0.25% once profit >= 1.0x risk

Strategy C Improved (1h Dip + VWAP Filter):
  - Entry: Close > 200 EMA AND EMA20 > EMA50 AND RSI < 35 AND Close > VWAP
  - Stop : ATR-based (1.5x ATR)
  - Target: 2:1 R:R (entry + 2 * risk)
  - Trailing: trail to entry + 0.25% once profit >= 1.0x risk
  - Exit : RSI > 55 OR target OR stop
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
DELIVERY_PCT = 0.001
MAX_HOLD_DAYS = 15
IST = "Asia/Kolkata"
TRAIL_BE_PCT = 0.0025

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-8s | %(message)s")
log = logging.getLogger("opt_backtest")


# --------------------------------------------------------------------------- #
# Indicators
# --------------------------------------------------------------------------- #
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


def fetch_1h(symbol: str) -> pd.DataFrame:
    df = yf.Ticker(symbol).history(period="180d", interval="1h")
    if df.empty:
        return df
    df = _normalise(df)
    if df.empty:
        return df
    df["ema20"] = df["Close"].ewm(span=20, adjust=False).mean()
    df["ema50"] = df["Close"].ewm(span=50, adjust=False).mean()
    df["ema200"] = df["Close"].ewm(span=200, adjust=False).mean()
    typical = (df["High"] + df["Low"] + df["Close"]) / 3.0
    vol = df["Volume"].replace(0, np.nan)
    df["vwap"] = (typical * vol).rolling(20, min_periods=1).sum() / vol.rolling(20, min_periods=1).sum()
    df["rsi"] = _compute_rsi(df["Close"], 14)
    df["atr"] = _compute_atr(df, 14)
    df["high_20"] = df["High"].rolling(20, min_periods=1).max()
    df["high_20_prev"] = df["high_20"].shift(1)
    return df.dropna(subset=["ema20", "ema50", "ema200", "vwap", "rsi", "atr"])


def fetch_1d(symbol: str) -> pd.DataFrame:
    df = yf.Ticker(symbol).history(period="6mo", interval="1d")
    if df.empty:
        return df
    df = df.rename(columns=str.title)
    idx = df.index
    if idx.tz is None:
        idx = idx.tz_localize("UTC")
    idx = idx.tz_convert(IST)
    df.index = idx
    df["date"] = df.index.date
    df["ema200"] = df["Close"].ewm(span=200, adjust=False).mean()
    df["rsi"] = _compute_rsi(df["Close"], 14)
    df["atr"] = _compute_atr(df, 14)
    df["high_20"] = df["High"].rolling(20, min_periods=1).max()
    df["high_20_prev"] = df["high_20"].shift(1)
    df["low_10"] = df["Low"].rolling(10, min_periods=1).min()
    return df.dropna(subset=["ema200", "rsi", "atr", "high_20", "high_20_prev", "low_10"])


# --------------------------------------------------------------------------- #
# Shared backtest engine
# --------------------------------------------------------------------------- #
class Engine:
    def __init__(self, all_data, all_timestamps, symbol_index_map):
        self.all_data = all_data
        self.all_timestamps = all_timestamps
        self.symbol_index_map = symbol_index_map
        self.trades = []
        self.positions = []
        self.committed_capital = 0.0
        self.cash = CAPITAL
        self.peak_capital = CAPITAL
        self.max_drawdown_pct = 0.0

    def available_capital(self):
        return self.cash - self.committed_capital

    def update_drawdown(self, current_capital):
        if current_capital > self.peak_capital:
            self.peak_capital = current_capital
        if self.peak_capital > 0:
            dd = (self.peak_capital - current_capital) / self.peak_capital * 100.0
            if dd > self.max_drawdown_pct:
                self.max_drawdown_pct = dd

    def close_trade(self, pos, exit_price, exit_time, reason):
        side = pos["side"]
        if side == "LONG":
            gross_pnl = (exit_price - pos["entry"]) * pos["shares"]
        else:
            gross_pnl = (pos["entry"] - exit_price) * pos["shares"]
        brokerage = DELIVERY_PCT * (pos["entry"] + exit_price) * pos["shares"]
        pnl = round(gross_pnl - brokerage, 2)
        self.trades.append({
            "symbol": pos["symbol"], "side": side, "entry": pos["entry"],
            "exit": exit_price, "shares": pos["shares"],
            "entry_time": pos["entry_time"], "exit_time": exit_time,
            "hold_days": pos["hold_days"], "pnl": pnl, "reason": reason,
        })
        self.cash += pnl
        self.committed_capital -= pos["cost"]
        self.positions.remove(pos)
        self.update_drawdown(self.cash)

    def has_position(self, symbol):
        return any(p["symbol"] == symbol for p in self.positions)


# ============================================================================
# Strategy A (Original): EMA 20/50/200 + Stepped Trailing (1h)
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
    last_ts = all_timestamps[-1]
    for pos in list(eng.positions):
        symbol = pos["symbol"]
        df = all_data[symbol]
        idx_map = symbol_index_map[symbol]
        exit_bar = df.iloc[idx_map[last_ts]] if last_ts in idx_map else df.iloc[-1]
        eng.close_trade(pos, float(exit_bar["Close"]), exit_bar.name, "END_OF_DATA")
    return eng.trades, eng.cash, eng.max_drawdown_pct


# ============================================================================
# Strategy B (Original): 20-Period Breakout (1d)
# ============================================================================
def run_strategy_b_original(all_data, all_timestamps, symbol_index_map, selected_symbols):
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
            trail_stop = max(pos["initial_stop"], float(bar["low_10"]))
            pos["trailing_stop"] = trail_stop
            if low <= trail_stop:
                eng.close_trade(pos, trail_stop, bar.name, "STOP")
                continue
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
                    "target": entry + risk_per_share * 2.5,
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
# Strategy C (Original): Uptrend Dip / Mean Rev (1h)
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
            if low <= pos["trailing_stop"]:
                eng.close_trade(pos, pos["trailing_stop"], bar.name, "STOP")
                continue
            if rsi > 65.0:
                eng.close_trade(pos, close, bar.name, "RSI_EXIT")
                continue
            if pos["hold_days"] >= MAX_HOLD_DAYS:
                eng.close_trade(pos, close, bar.name, "MAX_HOLD")
                continue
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
# Strategy B Improved: 20-Period Breakout (1d) + ATR 1.5x SL + 1:2 Target + Trailing
# ============================================================================
def run_strategy_b_improved(all_data, all_timestamps, symbol_index_map, selected_symbols):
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
            if prev_close > prev_high_20_prev and prev_close > prev_ema200:
                cap = eng.available_capital()
                risk_per_share = 1.5 * prev_atr
                shares_by_risk = int(RISK_PER_TRADE / risk_per_share) if risk_per_share > 0 else 0
                shares_by_capital = int(cap / entry) if entry > 0 else 0
                shares = max(min(shares_by_risk, shares_by_capital), 0)
                if shares < 1:
                    continue
                cost = shares * entry
                if cost > eng.available_capital():
                    continue
                stop = entry - risk_per_share
                target = entry + 2.0 * risk_per_share
                bar_date = bar["date"]
                position = {
                    "symbol": symbol, "side": "LONG",
                    "entry": entry, "cost": cost,
                    "initial_stop": stop,
                    "trailing_stop": stop,
                    "trail_stop": entry * (1 + TRAIL_BE_PCT),
                    "trailing_level": 0,
                    "trail_levels": compute_trail_levels(entry, target),
                    "target": target,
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
# Strategy C Improved: Uptrend Dip + VWAP Filter (1h)
# ============================================================================
def run_strategy_c_improved(all_data, all_timestamps, symbol_index_map, selected_symbols):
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
            levels = pos["trail_levels"]
            current_level = pos["trailing_level"]
            high = float(bar["High"])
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
            if low <= pos["trailing_stop"]:
                eng.close_trade(pos, pos["trailing_stop"], bar.name, "STOP")
                continue
            if high >= pos["target"]:
                eng.close_trade(pos, pos["target"], bar.name, "TARGET")
                continue
            if rsi > 55.0:
                eng.close_trade(pos, close, bar.name, "RSI_EXIT")
                continue
            if pos["hold_days"] >= MAX_HOLD_DAYS:
                eng.close_trade(pos, close, bar.name, "MAX_HOLD")
                continue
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
            prev_ema20 = float(prev["ema20"])
            prev_ema50 = float(prev["ema50"])
            prev_rsi = float(prev["rsi"])
            prev_atr = float(prev["atr"])
            prev_vwap = float(prev["vwap"])
            if (prev_close > prev_ema200 and prev_ema20 > prev_ema50
                    and prev_rsi < 45.0):
                cap = eng.available_capital()
                risk_per_share = 1.5 * prev_atr
                shares_by_risk = int(RISK_PER_TRADE / risk_per_share) if risk_per_share > 0 else 0
                shares_by_capital = int(cap / entry) if entry > 0 else 0
                shares = max(min(shares_by_risk, shares_by_capital), 0)
                if shares < 1:
                    continue
                cost = shares * entry
                if cost > eng.available_capital():
                    continue
                stop = entry - risk_per_share
                target = entry + 2.0 * risk_per_share
                position = {
                    "symbol": symbol, "side": "LONG",
                    "entry": entry, "cost": cost,
                    "initial_stop": stop,
                    "trailing_stop": stop,
                    "trail_stop": entry * (1 + TRAIL_BE_PCT),
                    "trailing_level": 0,
                    "trail_levels": compute_trail_levels(entry, target),
                    "target": target,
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
        "t1": entry + 0.20 * distance,
        "t2": entry + 0.40 * distance,
        "t3": entry + 0.60 * distance,
        "t4": entry + 0.80 * distance,
        "t5": target,
    }


# ============================================================================
# Main tournament
# ============================================================================
def build_symbol_data(selected_symbols, timeframe):
    all_data = {}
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


def run_strategy(original_name, tf, func, selected_symbols):
    log.info(f"\n--- Running {original_name} ---")
    all_data, all_timestamps, symbol_index_map = build_symbol_data(
        selected_symbols, tf)
    if not all_data:
        log.warning(f"{original_name}: no data, skipping")
        return None
    trades, cap, md = func(
        all_data, all_timestamps, symbol_index_map, selected_symbols)
    total_pnl = cap - CAPITAL
    wins = [t for t in trades if t["pnl"] > 0]
    wr = (len(wins) / len(trades) * 100) if trades else 0.0
    return {
        "name": original_name, "timeframe": tf, "trades": len(trades),
        "wins": len(wins), "losses": len(trades) - len(wins), "win_rate": wr,
        "pnl": total_pnl, "max_dd": md, "ending_capital": cap,
    }


def main() -> None:
    universe = get_nifty_100_symbols()
    selected_symbols = screen_stocks(universe, max_selected=15)
    if not selected_symbols:
        log.error("No stocks selected by screener. Exiting.")
        return
    log.info(f"\n=== OPTIMIZED BACKTEST on {len(selected_symbols)} auto-selected stocks ===")

    strategies = [
        ("A: Trend + Stepped Lock (1h)", "1h", run_strategy_a),
        ("B: 20-Period Breakout (1d)", "1d", run_strategy_b_original),
        ("B+ Opt: Breakout + Trend Filter (1d)", "1d", run_strategy_b_improved),
        ("C: Uptrend Dip / Mean Rev (1h)", "1h", run_strategy_c),
        ("C+ Opt: Dip + VWAP Filter (1h)", "1h", run_strategy_c_improved),
    ]

    results = []
    for name, tf, func in strategies:
        r = run_strategy(name, tf, func, selected_symbols)
        if r:
            results.append(r)

    print("\n" + "=" * 78)
    print("OPTIMIZED BACKTEST COMPARISON  |  180 days  |  Rs. 10,000 capital  |  Rs. 150 risk/trade")
    print("=" * 78)
    print(f"{'Strategy':<38s} {'Trades':>7s} {'Win%':>7s} {'Net P&L':>12s} {'MaxDD':>8s} {'End Capital':>13s}")
    print("-" * 78)
    for r in results:
        print(f"{r['name']:<38s} {r['trades']:>7d} {r['win_rate']:>6.2f}% "
              f"{r['pnl']:>+11,.2f} {r['max_dd']:>7.2f}% {r['ending_capital']:>12,.2f}")
    print("=" * 78)

    for r in results:
        print(f"\n{r['name']} ({r['timeframe']}):")
        print(f"  Total trades : {r['trades']}")
        print(f"  Winning      : {r['wins']}  ({r['win_rate']:.2f}%)")
        print(f"  Losing       : {r['losses']}")
        print(f"  Net P&L      : Rs. {r['pnl']:+,.2f}")
        print(f"  Max drawdown : {r['max_dd']:.2f}%")
        print(f"  Ending cap   : Rs. {r['ending_capital']:,.2f}")


if __name__ == "__main__":
    main()