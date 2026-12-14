"""
bull_agent.py
-------------
Bull Agent: analyzes upside signals for CNC delivery swing LONG entries on 1-hour data.

Evaluates five components (each 0-10):
  1. EMA 20 > EMA 50 trend     -> uptrend intact
  2. Price > EMA 200           -> strong uptrend filter (CNC delivery)
  3. RSI pullback (45-60)      -> healthy dip in uptrend, not overbought
  4. Volume surge              -> current volume vs 20-bar average
  5. Target potential          -> R:R of the ATR-based 1:2.5 setup

Stop loss: ATR-based (2.0x ATR), below entry
Target:    entry + 2.5 * risk_per_share (1:2.5 R:R), above entry

LONG-ONLY: Zerodha CNC delivery does not allow overnight shorting.

The 5-Level Stepped Trailing Profit Lock levels (T1-T5) are computed in
backtest.py from the entry and target returned here.
"""

from __future__ import annotations

import pandas as pd
import numpy as np

RISK_PER_TRADE = 200.0        # Rs. risk per trade
ATR_MULTIPLIER = 2.0          # Stop loss = 2.0 * ATR
RR_TARGET = 2.5               # Target = entry + 2.5 * risk_per_share (1:2.5)
VOLUME_WINDOW = 20            # Volume average window


def _compute_atr(df: pd.DataFrame, idx: int, period: int = 14) -> float:
    """Wilder's ATR at bar index `idx`."""
    if idx < 1:
        return max(float(df["High"].iloc[idx] - df["Low"].iloc[idx]), 0.01)
    high = df["High"]
    low = df["Low"]
    close = df["Close"]
    prev_close = close.shift(1)
    tr = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    atr = tr.ewm(alpha=1 / period, min_periods=period).mean()
    val = float(atr.iloc[idx]) if pd.notna(atr.iloc[idx]) else 0.0
    return max(val, 0.01)


def analyze_bull(df: pd.DataFrame, idx: int,
                 capital_available: float = 10_000.0) -> dict:
    """
    Analyze upside potential for a LONG entry at bar index `idx` (1-hour data).

    Parameters
    ----------
    df : pd.DataFrame
        1-hour OHLCV with columns: Close, ema20, ema50, ema200, rsi,
        Volume, High, Low
    idx : int
        Position in df to evaluate (the signal candle).
    capital_available : float
        Cash available to deploy (used to cap shares).

    Returns
    -------
    dict with keys: bull_score, expected_profit, shares, stop, target,
                    close, atr, risk_per_share, and components.
    """
    bar = df.iloc[idx]
    close = float(bar["Close"])
    ema20 = float(bar["ema20"])
    ema50 = float(bar["ema50"])
    ema200 = float(bar["ema200"])
    rsi = float(bar["rsi"])
    volume = float(bar["Volume"])

    atr = _compute_atr(df, idx)
    risk_per_share = ATR_MULTIPLIER * atr
    stop = close - risk_per_share
    target = close + RR_TARGET * risk_per_share

    # --- Component 1: EMA 20 > EMA 50 trend ------------------------------
    ema_trend = 10.0 if ema20 > ema50 else 0.0

    # --- Component 2: Price > EMA 200 (strong uptrend filter) ------------
    price_above_200ema = 10.0 if close > ema200 else 0.0

    # --- Component 3: RSI pullback (45-60) in uptrend --------------------
    if 45.0 <= rsi <= 60.0:
        rsi_score = 10.0
    elif 40.0 <= rsi < 45.0:
        rsi_score = 6.0
    elif 60.0 < rsi <= 65.0:
        rsi_score = 6.0
    elif rsi < 40.0:
        rsi_score = 3.0  # oversold, deeper pullback
    else:
        rsi_score = 1.0  # overbought > 65

    # --- Component 4: Volume surge (vs 20-bar average) -------------------
    avg_vol_series = df["Volume"].rolling(VOLUME_WINDOW, min_periods=1).mean()
    avg_vol = float(avg_vol_series.iloc[idx])
    vol_ratio = volume / avg_vol if avg_vol > 0 else 1.0
    volume_surge = min(10.0, max(0.0, (vol_ratio - 1.0) * 10.0))

    # --- Component 5: Target potential (fixed 1:2.5 R:R) -----------------
    target_potential = min(10.0, max(0.0, RR_TARGET * 4.0))  # 1:2.5 -> 10

    # --- Weighted bull score (0-10) --------------------------------------
    bull_score = round(
        0.25 * ema_trend
        + 0.25 * price_above_200ema
        + 0.20 * rsi_score
        + 0.15 * volume_surge
        + 0.15 * target_potential,
        1,
    )

    # --- Expected profit (Rs) at Rs. 200 risk ----------------------------
    shares_by_risk = int(RISK_PER_TRADE / risk_per_share) if risk_per_share > 0 else 0
    shares_by_capital = int(capital_available / close) if close > 0 else 0
    shares = max(min(shares_by_risk, shares_by_capital), 0)
    expected_profit = round((target - close) * shares, 2)

    return {
        "bull_score": bull_score,
        "expected_profit": expected_profit,
        "shares": shares,
        "stop": round(stop, 2),
        "target": round(target, 2),
        "close": round(close, 2),
        "atr": round(atr, 2),
        "risk_per_share": round(risk_per_share, 2),
        "ema20": round(ema20, 2),
        "ema50": round(ema50, 2),
        "ema200": round(ema200, 2),
        "rsi": round(rsi, 1),
        "ema_trend": ema_trend,
        "price_above_200ema": price_above_200ema,
        "rsi_score": rsi_score,
        "volume_surge": round(volume_surge, 1),
        "target_potential": round(target_potential, 1),
        "rr": round(RR_TARGET, 2),
    }
