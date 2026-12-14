"""
stocks_intraday_paper_trader.py
--------------------------------
Intraday paper-trading bot for NSE stocks (Zerodha-style).

Strategy: EMA 9 / EMA 20 + VWAP + RSI(14)

LONG  : Close > VWAP  AND  EMA9 > EMA20  AND  RSI > 50
SHORT : Close < VWAP  AND  EMA9 < EMA20  AND  RSI < 50

Data: yfinance (5-minute candles). Orders: simulated paper orders.
Optional Zerodha Kite Connect integration is gated behind environment
variables - no credentials are ever hardcoded.

Risk: Rs. 100 per trade (position size = min(risk-based, capital-based)).
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import pandas as pd
import yfinance as yf

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("zerodha_paper_bot")

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
SYMBOLS = ["SBIN.NS", "TATASTEEL.NS", "ITC.NS", "INFY.NS"]

CAPITAL = 10_000.0              # total paper capital
CAPITAL_PER_SYMBOL = CAPITAL / len(SYMBOLS)
RISK_PER_TRADE = 100.0          # Rs. risk per trade
STOP_LOSS_PCT = 0.005           # 0.5% stop loss
TARGET_PCT = 0.010              # 1.0% target (1:2 risk:reward)
EMA_FAST = 9
EMA_SLOW = 20
RSI_PERIOD = 14
RSI_LONG_THRESHOLD = 50.0
RSI_SHORT_THRESHOLD = 50.0
IST = "Asia/Kolkata"


# --------------------------------------------------------------------------- #
# Data & indicators
# --------------------------------------------------------------------------- #
def fetch_data(symbol: str, period: str = "5d", interval: str = "5m") -> pd.DataFrame:
    """Fetch intraday candles from yfinance and normalise to IST market hours."""
    try:
        df = yf.Ticker(symbol).history(period=period, interval=interval)
    except Exception as exc:  # network / yfinance issues
        log.error("Failed to fetch %s: %s", symbol, exc)
        return pd.DataFrame()

    if df.empty:
        return df

    df = df.rename(columns=str.title)  # Open, High, Low, Close, Volume
    idx = df.index
    if idx.tz is None:
        idx = idx.tz_localize("UTC")
    idx = idx.tz_convert(IST)
    df.index = idx
    df = df.between_time("09:15", "15:30")
    df["date"] = df.index.date
    return df


def compute_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Add EMA 9, EMA 20, daily-reset VWAP and Wilder's RSI(14)."""
    df = df.copy()
    df["ema_fast"] = df["Close"].ewm(span=EMA_FAST, adjust=False).mean()
    df["ema_slow"] = df["Close"].ewm(span=EMA_SLOW, adjust=False).mean()

    typical = (df["High"] + df["Low"] + df["Close"]) / 3.0
    vol = df["Volume"].replace(0, np.nan)
    df["vwap"] = (
        (typical * vol).groupby(df["date"]).cumsum()
        / vol.groupby(df["date"]).cumsum()
    )

    delta = df["Close"].diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    # Wilder's smoothing: EWMA with alpha = 1 / period
    avg_gain = gain.ewm(alpha=1 / RSI_PERIOD, min_periods=RSI_PERIOD).mean()
    avg_loss = loss.ewm(alpha=1 / RSI_PERIOD, min_periods=RSI_PERIOD).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    df["rsi"] = 100.0 - (100.0 / (1.0 + rs))
    return df


def generate_signals(df: pd.DataFrame) -> pd.DataFrame:
    df = compute_indicators(df)
    df["long_signal"] = (
        (df["Close"] > df["vwap"])
        & (df["ema_fast"] > df["ema_slow"])
        & (df["rsi"] > RSI_LONG_THRESHOLD)
    )
    df["short_signal"] = (
        (df["Close"] < df["vwap"])
        & (df["ema_fast"] < df["ema_slow"])
        & (df["rsi"] < RSI_SHORT_THRESHOLD)
    )
    return df


# --------------------------------------------------------------------------- #
# Paper trading engine
# --------------------------------------------------------------------------- #
@dataclass
class PaperTrade:
    symbol: str
    side: str  # "LONG" / "SHORT"
    entry: float
    stop: float
    target: float
    shares: int
    entry_time: object
    exit: Optional[float] = None
    exit_time: Optional[object] = None
    pnl: float = 0.0
    reason: str = ""


@dataclass
class PaperPortfolio:
    capital: float
    risk_per_trade: float = RISK_PER_TRADE
    trades: list[PaperTrade] = field(default_factory=list)
    position: Optional[PaperTrade] = None

    def position_size(self, entry: float, stop: float) -> int:
        """Shares = min(Rs.100 risk / per-share risk, capital / entry)."""
        risk_per_share = abs(entry - stop)
        if risk_per_share <= 0:
            return 0
        by_risk = int(self.risk_per_trade / risk_per_share)
        by_capital = int(self.capital / entry)
        shares = min(by_risk, by_capital)
        return max(shares, 0)

    def open_position(self, trade: PaperTrade) -> None:
        self.position = trade

    def close_position(
        self, trade: PaperTrade, exit_price: float, exit_time: object, reason: str
    ) -> None:
        if trade.side == "LONG":
            trade.pnl = (exit_price - trade.entry) * trade.shares
        else:
            trade.pnl = (trade.entry - exit_price) * trade.shares
        trade.exit = exit_price
        trade.exit_time = exit_time
        trade.reason = reason
        self.capital += trade.pnl
        self.trades.append(trade)
        self.position = None


# --------------------------------------------------------------------------- #
# Zerodha Kite Connect integration (credentials from env only)
# --------------------------------------------------------------------------- #
def zerodha_place_order(
    symbol: str,
    side: str,
    qty: int,
    price: Optional[float] = None,
    order_type: str = "MARKET",
):
    """Placeholder for Zerodha Kite Connect order placement.

    Only attempts a live call when ZERODHA_API_KEY is set in the environment.
    Otherwise it logs a dry-run so the script is safe to run without keys.
    """
    api_key = os.environ.get("ZERODHA_API_KEY")
    if not api_key:
        log.info(
            "[DRY-RUN] Zerodha order skipped (no ZERODHA_API_KEY): %s %s x%s @%s",
            side,
            symbol,
            qty,
            price,
        )
        return None
    # from kiteconnect import KiteConnect
    # kite = KiteConnect(api_key=api_key)
    # kite.set_access_token(os.environ["ZERODHA_ACCESS_TOKEN"])
    # return kite.place_order(
    #     tradingsymbol=symbol.replace(".NS", ""),
    #     exchange="NSE",
    #     transaction_type=kite.TRANSACTION_TYPE_BUY if side == "LONG" else kite.TRANSACTION_TYPE_SELL,
    #     quantity=qty,
    #     order_type=order_type,
    #     product=kite.PRODUCT_MIS,
    #     price=price,
    # )
    log.info("[LIVE] Zerodha order: %s %s x%s @%s", side, symbol, qty, price)
    return None


# --------------------------------------------------------------------------- #
# Quick test scan
# --------------------------------------------------------------------------- #
def quick_scan(symbols: list[str] | None = None) -> None:
    symbols = symbols or SYMBOLS
    print("\n" + "=" * 78)
    print("INTRADAY PAPER TRADER - QUICK TEST SCAN  (EMA 9/20 + VWAP + RSI)")
    print("=" * 78)
    for symbol in symbols:
        df = fetch_data(symbol, period="5d", interval="5m")
        if df.empty:
            log.warning("%s: no data returned", symbol)
            continue
        df = generate_signals(df)
        valid = df.dropna(subset=["ema_fast", "ema_slow", "vwap", "rsi"])
        if len(valid) < 2:
            log.warning("%s: not enough valid bars", symbol)
            continue

        last = valid.iloc[-1]
        prev = valid.iloc[-2]
        close = float(last["Close"])

        # Signal is decided on the previous *closed* candle; entry would be
        # at the current candle's open (no look-ahead bias).
        action = "NEUTRAL"
        if bool(prev["long_signal"]):
            action = "LONG"
        elif bool(prev["short_signal"]):
            action = "SHORT"

        entry = close
        stop = target = 0.0
        shares = 0
        if action == "LONG":
            stop = entry * (1 - STOP_LOSS_PCT)
            target = entry * (1 + TARGET_PCT)
            shares = min(int(RISK_PER_TRADE / (entry - stop)), int(CAPITAL_PER_SYMBOL / entry))
        elif action == "SHORT":
            stop = entry * (1 + STOP_LOSS_PCT)
            target = entry * (1 - TARGET_PCT)
            shares = min(int(RISK_PER_TRADE / (stop - entry)), int(CAPITAL_PER_SYMBOL / entry))

        print(f"\n{symbol}")
        print(
            f"  Close   : {close:>8.2f}  |  VWAP : {float(last['vwap']):>8.2f}  |  "
            f"EMA9 : {float(last['ema_fast']):>7.2f}  EMA20 : {float(last['ema_slow']):>7.2f}  |  RSI : {float(last['rsi']):>6.1f}"
        )
        print(f"  Signal  : {action}  (decided on previous closed 5-min candle)")
        if action != "NEUTRAL":
            print(
                f"  Setup   : Entry {entry:.2f}  |  Stop {stop:.2f}  |  Target {target:.2f}  |  "
                f"Qty (@Rs.{RISK_PER_TRADE:.0f} risk): {shares}  |  Capital check: Rs. {shares*entry:.2f}"
            )
    print("\n" + "=" * 78)


def main() -> None:
    quick_scan()

    # Demonstrate a paper (dry-run) order for the first actionable signal.
    for symbol in SYMBOLS:
        df = fetch_data(symbol, period="5d", interval="5m")
        if df.empty:
            continue
        df = generate_signals(df)
        valid = df.dropna(subset=["ema_fast", "ema_slow", "vwap", "rsi"])
        if len(valid) < 2:
            continue
        prev = valid.iloc[-2]
        last = valid.iloc[-1]
        entry = float(last["Close"])
        if bool(prev["long_signal"]):
            stop = entry * (1 - STOP_LOSS_PCT)
            shares = min(int(RISK_PER_TRADE / (entry - stop)), int(CAPITAL_PER_SYMBOL / entry))
            if shares >= 1:
                log.info(
                    "PAPER ORDER (dry-run): BUY %s x%d @ %.2f | SL %.2f | Target %.2f",
                    symbol,
                    shares,
                    entry,
                    stop,
                    entry * (1 + TARGET_PCT),
                )
                zerodha_place_order(symbol, "LONG", shares, price=entry)
            break
        if bool(prev["short_signal"]):
            stop = entry * (1 + STOP_LOSS_PCT)
            shares = min(int(RISK_PER_TRADE / (stop - entry)), int(CAPITAL_PER_SYMBOL / entry))
            if shares >= 1:
                log.info(
                    "PAPER ORDER (dry-run): SELL %s x%d @ %.2f | SL %.2f | Target %.2f",
                    symbol,
                    shares,
                    entry,
                    stop,
                    entry * (1 - TARGET_PCT),
                )
                zerodha_place_order(symbol, "SHORT", shares, price=entry)
            break


if __name__ == "__main__":
    main()
