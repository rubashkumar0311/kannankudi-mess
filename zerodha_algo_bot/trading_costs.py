"""
trading_costs.py
----------------
Zerodha equity **CNC delivery** real cost model - single source of truth.

Old paper bot only charged 0.1% per side. Real costs are higher and include a
flat DP charge, so paper P&L was optimistic. Idhu correct-a calculate pannum.

Charges (Zerodha equity delivery):
    Brokerage    : Rs.0 (delivery is free)
    STT          : 0.1% buy + 0.1% sell
    Exchange txn : 0.00322% both sides (NSE)
    SEBI fee     : 0.0001% both sides
    GST          : 18% on (brokerage + exchange + SEBI)
    Stamp duty   : 0.015% on buy only
    DP charge    : Rs.15.34 per scrip on sell (flat)
    Slippage     : default 0.05% per side (env: PAPER_SLIPPAGE_PCT)

Typical round trip on a Rs.5,000 position: ~Rs.25-30 (0.5-0.6%).
Ithu vida kammi edge irundha strategy real-la loss - so paper-um ithu pola
calculate pannanum.
"""

from __future__ import annotations

import os

BROKERAGE_PCT = 0.0
STT_BUY_PCT = 0.001
STT_SELL_PCT = 0.001
EXCH_PCT = 0.0000322
SEBI_PCT = 0.000001
GST_RATE = 0.18
STAMP_BUY_PCT = 0.00015
DP_FLAT = 15.34


def slippage_pct() -> float:
    try:
        return max(0.0, float(os.getenv("PAPER_SLIPPAGE_PCT", "0.0005")))
    except ValueError:
        return 0.0005


def buy_charges(value: float) -> float:
    """Buy side charges for a trade value in rupees."""
    brok = value * BROKERAGE_PCT
    exch = value * EXCH_PCT
    sebi = value * SEBI_PCT
    gst = GST_RATE * (brok + exch + sebi)
    return brok + value * STT_BUY_PCT + exch + sebi + value * STAMP_BUY_PCT + gst


def sell_charges(value: float, dp: bool = True) -> float:
    """Sell side charges. dp=True -> Rs.15.34 DP charge (one per scrip per day)."""
    brok = value * BROKERAGE_PCT
    exch = value * EXCH_PCT
    sebi = value * SEBI_PCT
    gst = GST_RATE * (brok + exch + sebi)
    return brok + value * STT_SELL_PCT + exch + sebi + gst + (DP_FLAT if dp else 0.0)


def slippage_cost(entry: float, exit_price: float, shares: int) -> float:
    """Fill-price worse aagum amount (buy higher, sell lower)."""
    return slippage_pct() * (entry + exit_price) * shares


def net_pnl(entry: float, exit_price: float, shares: int, dp: bool = True) -> float:
    """Realistic net P&L (rupees) for one closed LONG delivery trade."""
    if shares <= 0:
        return 0.0
    gross = (exit_price - entry) * shares
    costs = (buy_charges(entry * shares)
             + sell_charges(exit_price * shares, dp=dp)
             + slippage_cost(entry, exit_price, shares))
    return round(gross - costs, 2)


def round_trip_cost(entry: float, exit_price: float, shares: int) -> float:
    """Total cost (charges + slippage) in rupees - diagnostics-ku."""
    if shares <= 0:
        return 0.0
    return round(buy_charges(entry * shares)
                 + sell_charges(exit_price * shares)
                 + slippage_cost(entry, exit_price, shares), 2)
