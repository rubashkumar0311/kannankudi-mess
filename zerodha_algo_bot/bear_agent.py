"""
bear_agent.py
-------------
Bear Agent: analyzes downside risks before entering a CNC delivery LONG trade
on 1-hour data.

Evaluates four risk components (each 0-10, higher = more risky):
  1. RSI extreme          -> overbought (>70) is risky for longs
  2. Volatility / ATR     -> ATR as % of price
  3. Stop distance        -> distance to recent swing low
  4. Worst-case Rs loss   -> shares * (entry - stop) using ATR-based stop

Stop loss: ATR-based (2.0x ATR), below entry (LONG-only)

Returns:
    bear_risk_score (0-10)   -> higher = riskier trade
    max_loss (Rs)            -> worst-case loss on the position
"""

from __future__ import annotations

import pandas as pd
import numpy as np

ATR_MULTIPLIER = 2.0         # Stop loss = 2.0 * ATR (matches Bull Agent)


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


def analyze_bear(df: pd.DataFrame, idx: int,
                 shares: int = 0, entry: float = 0.0) -> dict:
    """
    Analyze downside risk at bar index `idx` (1-hour data, LONG-only).

    Parameters
    ----------
    df : pd.DataFrame
        1-hour OHLCV with columns: Close, High, Low, rsi
    idx : int
        Position in df to evaluate.
    shares : int
        Position size (from Bull agent).
    entry : float
        Planned entry price.

    Returns
    -------
    dict with keys: bear_risk_score, max_loss, rsi_risk, volatility_risk,
                    stop_distance_risk, atr, stop, entry
    """
    bar = df.iloc[idx]
    close = float(bar["Close"])
    high = float(bar["High"])
    low = float(bar["Low"])
    rsi = float(bar["rsi"])

    atr = _compute_atr(df, idx)
    risk_per_share = ATR_MULTIPLIER * atr
    stop = entry - risk_per_share if entry > 0 else close - risk_per_share

    # --- Component 1: RSI extreme risk -----------------------------------
    if rsi > 70:
        rsi_risk = 10.0
    elif rsi > 60:
        rsi_risk = 6.0
    elif rsi < 30:
        rsi_risk = 2.0
    else:
        rsi_risk = 3.0

    # --- Component 2: Volatility / ATR risk ------------------------------
    atr_pct = (atr / close * 100.0) if close > 0 else 0.0
    volatility_risk = min(10.0, max(0.0, atr_pct * 40.0))

    # --- Component 3: Stop distance vs recent swing low ------------------
    lookback = df["Low"].iloc[max(0, idx - 20): idx + 1]
    recent_low = float(lookback.min())
    stop_dist_pct = (close - recent_low) / close * 100.0 if close > 0 else 0.0
    stop_distance_risk = min(10.0, max(0.0, stop_dist_pct * 25.0))

    # --- Component 4: Worst-case Rs loss (ATR-based stop) ----------------
    max_loss = round(shares * risk_per_share, 2) if shares > 0 and entry > 0 else 0.0

    # --- Weighted bear risk score (0-10, higher = riskier) ---------------
    loss_penalty = 10.0 if max_loss > 300 else 0.0
    bear_risk_score = round(
        0.30 * rsi_risk
        + 0.25 * volatility_risk
        + 0.25 * stop_distance_risk
        + 0.20 * loss_penalty,
        1,
    )

    return {
        "bear_risk_score": bear_risk_score,
        "max_loss": max_loss,
        "rsi_risk": rsi_risk,
        "volatility_risk": round(volatility_risk, 1),
        "stop_distance_risk": round(stop_distance_risk, 1),
        "atr": round(atr, 2),
        "stop": round(stop, 2),
        "entry": round(entry, 2),
        "risk_per_share": round(risk_per_share, 2),
    }
