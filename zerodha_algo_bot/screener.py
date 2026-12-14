"""
screener.py
-----------
Dynamic stock screener for NIFTY 50 / NIFTY 100 universe.
Auto-selects tradeable stocks matching capital constraints for CNC delivery
swing trading on 1-hour data.

Auto-Screener Rules:
  1. Price between Rs. 50 and Rs. 800       (respects Rs. 200 risk cap)
  2. High average daily volume              (top liquid stocks only)
  3. Trading above 200 EMA on 1h chart      (strong uptrend filter)

Returns a ranked list of symbols passed to the backtest.
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import yfinance as yf

IST = "Asia/Kolkata"
PRICE_MIN = 50.0
PRICE_MAX = 800.0
MAX_SELECTED = 15          # max stocks to pass to backtest
CACHE_TTL = 290.0          # scan-ku ullo same data-ah thirumba download panna vendaam
SELECTION_TTL = 900.0      # screener selection 15 nimisham-ku oru vaati mattum refresh

# symbol -> (fetched_at, dataframe)
_CACHE: dict[str, tuple[float, pd.DataFrame]] = {}

# Last screen result: selection expensive (121 symbols) - 15 min cache
_SELECTION_CACHE: dict = {"ts": 0.0, "symbols": []}

# Universe list - oru naal-ku oru vaati mattum fetch (Wikipedia call slow)
_UNIVERSE_CACHE: dict[str, tuple[float, list[str]]] = {}
UNIVERSE_TTL = 12 * 3600.0

# Delisted tickers removed to prevent recurring yfinance 404 errors in logs
DELISTED = {
    "TATAMOTORS.NS", "CADILAHC.NS", "GMRINFRA.NS", "LTIM.NS", "PEL.NS",
}

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-8s | %(message)s")
log = logging.getLogger("screener")
# yfinance delisted-ticker noise (ERROR lines) log-la varakoodadhu
logging.getLogger("yfinance").setLevel(logging.CRITICAL)
logging.getLogger("peewee").setLevel(logging.CRITICAL)


def get_nifty_50_symbols() -> list[str]:
    """Fetch NIFTY 50 constituents from Wikipedia (12h cache)."""
    cached = _UNIVERSE_CACHE.get("nifty50")
    if cached and time.time() - cached[0] < UNIVERSE_TTL:
        return cached[1]

    try:
        url = "https://en.wikipedia.org/wiki/NIFTY_50"
        tables = pd.read_html(url)
        for table in tables:
            if "Symbol" in table.columns:
                symbols = table["Symbol"].tolist()
                cleaned = []
                for s in symbols:
                    s = str(s).strip()
                    if not s.endswith(".NS"):
                        s = s + ".NS"
                    if s in DELISTED:
                        continue
                    cleaned.append(s)
                if cleaned:
                    log.info(f"Fetched {len(cleaned)} NIFTY 50 symbols from Wikipedia")
                    _UNIVERSE_CACHE["nifty50"] = (time.time(), cleaned)
                    return cleaned
    except Exception as exc:
        log.warning(f"Failed to fetch from Wikipedia: {exc}")

    # Fallback: known NIFTY 50 symbols (delisted tickers excluded)
    fallback = [
        "ADANIENT.NS", "ADANIPORTS.NS", "APOLLOHOSP.NS", "ASIANPAINT.NS",
        "AXISBANK.NS", "BAJAJ-AUTO.NS", "BAJFINANCE.NS", "BAJAJFINSV.NS",
        "BHARTIARTL.NS", "BPCL.NS", "BRITANNIA.NS", "CIPLA.NS",
        "COALINDIA.NS", "DIVISLAB.NS", "DRREDDY.NS", "EICHERMOT.NS",
        "GRASIM.NS", "HCLTECH.NS", "HDFCBANK.NS", "HDFCLIFE.NS",
        "HEROMOTOCO.NS", "HINDALCO.NS", "HINDUNILVR.NS", "ICICIBANK.NS",
        "ITC.NS", "INDUSINDBK.NS", "INFY.NS", "JSWSTEEL.NS",
        "KOTAKBANK.NS", "LT.NS", "M&M.NS", "MARUTI.NS",
        "NESTLEIND.NS", "NTPC.NS", "ONGC.NS", "POWERGRID.NS",
        "RELIANCE.NS", "SBILIFE.NS", "SBIN.NS", "SUNPHARMA.NS",
        "TATACONSUM.NS", "TATASTEEL.NS", "TCS.NS",
        "TECHM.NS", "TITAN.NS", "UPL.NS", "ULTRACEMCO.NS",
        "WIPRO.NS",
    ]
    log.info(f"Using fallback list of {len(fallback)} NIFTY 50 symbols")
    _UNIVERSE_CACHE["nifty50"] = (time.time(), fallback)
    return fallback


def get_nifty_100_symbols() -> list[str]:
    """Fetch NIFTY 100 constituents (NIFTY 50 + NIFTY Next 50)."""
    nifty50 = get_nifty_50_symbols()
    next50_fallback = [
        "ABB.NS", "ACC.NS", "ADANIGREEN.NS", "ADANIPOWER.NS", "ALKEM.NS",
        "AMBUJACEM.NS", "APOLLOTYRE.NS", "AUROPHARMA.NS", "BAJAJHLDNG.NS",
        "BANKBARODA.NS", "BERGEPAINT.NS", "BIOCON.NS", "BOSCHLTD.NS",
        "CANBK.NS", "CHOLAFIN.NS", "COLPAL.NS",
        "CONCOR.NS", "CUMMINSIND.NS", "DABUR.NS", "DEEPAKNTR.NS",
        "FEDERALBNK.NS", "GAIL.NS", "GLENMARK.NS",
        "GODREJCP.NS", "GODREJPROP.NS", "GRANULES.NS", "HAVELLS.NS",
        "HINDPETRO.NS", "ICICIPRULI.NS", "IDFCFIRSTB.NS", "IGL.NS",
        "INDIGO.NS", "INDUSTOWER.NS", "INDHOTEL.NS", "INDIAMART.NS",
        "JINDALSTEL.NS", "JUBLFOOD.NS", "LICHSGFIN.NS",
        "MARICO.NS", "MFSL.NS", "MGL.NS", "MUTHOOTFIN.NS",
        "NAUKRI.NS", "PAGEIND.NS", "PERSISTENT.NS",
        "PETRONET.NS", "PIDILITIND.NS", "PIIND.NS", "PNB.NS",
        "POLICYBZR.NS", "PVRINOX.NS", "RAMCOCEM.NS", "RBLBANK.NS",
        "RECLTD.NS", "SAIL.NS", "SHREECEM.NS", "SIEMENS.NS",
        "SRF.NS", "SUNTV.NS", "TATACOMM.NS", "TATAPOWER.NS",
        "TORNTPHARM.NS", "TVSMOTOR.NS", "UBL.NS", "UNIONBANK.NS",
        "VEDL.NS", "VOLTAS.NS", "ZEEL.NS",
    ]
    combined = list(dict.fromkeys(nifty50 + [s for s in next50_fallback if s not in nifty50]))
    log.info(f"Using {len(combined)} NIFTY 100 symbols")
    return combined


def fetch_1h_data(symbol: str, max_age: float | None = None) -> pd.DataFrame:
    """
    Last 6 months of 1h data with indicators (causal, no lookahead).
    max_age: cache freshness limi (default CACHE_TTL). Strategy C fresh data-ku
    max_age=60 use pannum.
    """
    ttl = CACHE_TTL if max_age is None else max_age
    cached = _CACHE.get(symbol)
    if cached and time.time() - cached[0] < ttl:
        return cached[1]

    df = yf.Ticker(symbol).history(period="6mo", interval="1h")
    if df.empty:
        _CACHE[symbol] = (time.time(), pd.DataFrame())
        return pd.DataFrame()
    df = df.rename(columns=str.title)
    idx = df.index
    if idx.tz is None:
        idx = idx.tz_localize("UTC")
    idx = idx.tz_convert(IST)
    df.index = idx
    df = df.between_time("09:15", "15:30")
    if df.empty:
        _CACHE[symbol] = (time.time(), pd.DataFrame())
        return pd.DataFrame()
    df["ema200"] = df["Close"].ewm(span=200, adjust=False).mean()
    df["rsi"] = _compute_rsi(df["Close"], 14)
    df["atr"] = _compute_atr(df, 14)
    df["date"] = df.index.date
    df = df.dropna(subset=["ema200", "rsi", "atr"])
    _CACHE[symbol] = (time.time(), df)
    return df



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


def _screen_one(symbol: str) -> dict | None:
    """Single symbol screen (thread-safe - cache-la mattum write aagum)."""
    try:
        df = fetch_1h_data(symbol)
        if df.empty:
            return None

        latest = df.iloc[-1]
        price = float(latest["Close"])
        volume = float(latest["Volume"])
        ema200 = float(latest["ema200"])

        # Filter 1: Price between 50 and 800
        if price < PRICE_MIN or price > PRICE_MAX:
            return None

        # Filter 3: Price above 200 EMA
        if price <= ema200:
            return None

        # Filter 2: Volume (captured for ranking)
        avg_vol = float(df["Volume"].rolling(20, min_periods=1).mean().iloc[-1])

        return {
            "symbol": symbol,
            "price": price,
            "volume": volume,
            "avg_vol": avg_vol,
            "ema200": ema200,
        }
    except Exception as exc:  # noqa: BLE001
        log.warning(f"{symbol}: screening error - {exc}")
        return None


def screen_stocks(symbols: list[str], max_selected: int = MAX_SELECTED) -> list[str]:
    """
    Screen stocks for CNC delivery swing trading.

    Filters:
      1. Price between Rs. 50 and Rs. 800
      2. High average daily volume (top liquid stocks)
      3. Trading above 200 EMA on 1h chart

    Returns list of selected symbols sorted by liquidity (volume).
    """
    started = time.time()

    # 15 nimisham-ku ullo previous selection-ah reuse (121 download avoid)
    if (
        _SELECTION_CACHE["symbols"]
        and time.time() - _SELECTION_CACHE["ts"] < SELECTION_TTL
    ):
        log.info(
            f"=== SCREENER: cached selection ({len(_SELECTION_CACHE['symbols'])} stocks) ==="
        )
        return list(_SELECTION_CACHE["symbols"])

    selected: list[dict] = []

    # Parallel download - market open la 5-10 nimisham lag aagakoodadhu
    with ThreadPoolExecutor(max_workers=8) as pool:
        for row in pool.map(_screen_one, symbols):
            if row:
                selected.append(row)

    # Sort by average volume (most liquid first), take top N
    selected.sort(key=lambda x: x["avg_vol"], reverse=True)
    top = selected[:max_selected]

    log.info(
        f"\n=== SCREENER: {len(top)} stocks selected from {len(symbols)} "
        f"({time.time() - started:.1f}s) ==="
    )
    for s in top:
        log.info(
            f"  {s['symbol']:12s} price={s['price']:8.2f} "
            f"avg_vol={s['avg_vol']:>10,.0f} above_200EMA"
        )

    result = [s["symbol"] for s in top]
    _SELECTION_CACHE["ts"] = time.time()
    _SELECTION_CACHE["symbols"] = result
    return result


def main() -> None:
    symbols = get_nifty_100_symbols()
    selected = screen_stocks(symbols)
    print(f"\nAuto-selected {len(selected)} stocks: {', '.join(selected)}")


if __name__ == "__main__":
    main()
