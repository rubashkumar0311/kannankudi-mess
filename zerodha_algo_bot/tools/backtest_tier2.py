"""Tier 2 filter study - does each proposed filter actually help?

Baseline = exactly the live bot's Strategy B / Strategy C rules.
Each variant adds ONE filter on top of baseline, so the delta is honest.

Variants
  B (daily breakout)
    vix<20          - skip new entry if previous day's India VIX > 20
    gap<3%          - skip if today's open is >3% above the breakout level
    top5 liquidity  - only trade the 5 most liquid symbols (20d avg volume)
    sector cap 2    - max 2 open positions per sector
    risk 0.75%      - size by 0.75% of current equity instead of fixed Rs.150

  C (1h dip)
    vix<20, top5 liquidity, sector cap 2, risk 0.75%  (gap filter N/A intraday)

Run:
    venv\\Scripts\\python.exe -X utf8 tools\\backtest_tier2.py
"""

from __future__ import annotations

import logging
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import yfinance as yf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import backtest as bt  # noqa: E402
from screener import get_nifty_100_symbols, screen_stocks  # noqa: E402

logging.basicConfig(level=logging.WARNING, format="%(message)s")
for noisy in ("screener", "yfinance", "peewee", "urllib3"):
    logging.getLogger(noisy).setLevel(logging.ERROR)
log = logging.getLogger("tier2")

IST = bt.IST
CAPITAL = bt.CAPITAL
FIXED_RISK = bt.RISK_PER_TRADE
MAX_HOLD_DAYS = bt.MAX_HOLD_DAYS

# ---------------------------------------------------------------------------
# Sector map (keyword first, explicit sets second) - used only by sector cap
# ---------------------------------------------------------------------------
_SECTOR_KEYS = {
    "BANK": "BANK",
    "FIN": "FINANCE",
    "INSUR": "INSURANCE",
    "LIFE": "INSURANCE",
    "INFO": "IT",
    "TECH": "IT",
    "SOFT": "IT",
    "PHARMA": "PHARMA",
    "LAB": "PHARMA",
    "BIO": "PHARMA",
    "MOTOR": "AUTO",
    "AUTO": "AUTO",
    "STEEL": "METAL",
    "ALUM": "METAL",
    "ZINC": "METAL",
    "CEM": "CEMENT",
    "CEMENT": "CEMENT",
    "POWER": "POWER",
    "ENERGY": "POWER",
    "OIL": "OILGAS",
    "GAS": "OILGAS",
    "PETRO": "OILGAS",
    "TELECOM": "TELECOM",
    "COMM": "TELECOM",
    "PROP": "REALTY",
    "REALTY": "REALTY",
}

_SECTOR_EXPLICIT = {
    "ITC": "FMCG", "HINDUNILVR": "FMCG", "NESTLEIND": "FMCG",
    "BRITANNIA": "FMCG", "DABUR": "FMCG", "MARICO": "FMCG",
    "GODREJCP": "FMCG", "COLPAL": "FMCG", "TATACONSUM": "FMCG",
    "VBL": "FMCG", "UBL": "FMCG", "RELIANCE": "OILGAS",
    "GAIL": "OILGAS", "BPCL": "OILGAS", "HINDPETRO": "OILGAS",
    "IOC": "OILGAS", "ONGC": "OILGAS", "OIL": "OILGAS",
    "POWERGRID": "POWER", "NTPC": "POWER", "TATAPOWER": "POWER",
    "NHPC": "POWER", "SJVN": "POWER", "JSWENERGY": "POWER",
    "TORNTPOWER": "POWER", "CESC": "POWER", "ADANIPOWER": "POWER",
    "WIPRO": "IT", "TCS": "IT", "INFY": "IT", "HCLTECH": "IT",
    "TECHM": "IT", "LTIM": "IT", "MPHASIS": "IT", "COFORGE": "IT",
    "PERSISTENT": "IT", "OFSS": "IT", "TATAELXSI": "IT", "LTTS": "IT",
    "TITAN": "CONSUMER", "ASIANPAINT": "CONSUMER", "BERGEPAINT": "CONSUMER",
    "DMART": "CONSUMER", "TRENT": "CONSUMER", "PAGEIND": "CONSUMER",
    "VOLTAS": "CONSUMER", "DIXON": "CONSUMER", "HAVELLS": "CONSUMER",
    "POLYCAB": "CONSUMER", "CROMPTON": "CONSUMER", "BLUESTARCO": "CONSUMER",
    "KALYANKJIL": "CONSUMER", "WHIRLPOOL": "CONSUMER",
    "LT": "INFRA", "ADANIPORTS": "INFRA", "GMRINFRA": "INFRA",
    "ULTRACEMCO": "CEMENT", "SHREECEM": "CEMENT", "AMBUJACEM": "CEMENT",
    "ACC": "CEMENT", "DALBHARAT": "CEMENT", "GRASIM": "CEMENT",
    "SIEMENS": "CAPGOODS", "ABB": "CAPGOODS", "BHEL": "CAPGOODS",
    "CGPOWER": "CAPGOODS", "CUMMINSIND": "CAPGOODS", "THERMAX": "CAPGOODS",
    "HAL": "DEFENCE", "BEL": "DEFENCE", "BDL": "DEFENCE",
    "MAZDOCK": "DEFENCE", "COCHINSHIP": "DEFENCE", "SOLARINDS": "DEFENCE",
    "SUNPHARMA": "PHARMA", "DRREDDY": "PHARMA", "CIPLA": "PHARMA",
    "DIVISLAB": "PHARMA", "LUPIN": "PHARMA", "AUROPHARMA": "PHARMA",
    "ALKEM": "PHARMA", "TORNTPHARM": "PHARMA", "ZYDUSLIFE": "PHARMA",
    "GLENMARK": "PHARMA", "LAURUSLABS": "PHARMA", "MANKIND": "PHARMA",
    "MARUTI": "AUTO", "M&M": "AUTO", "TATAMOTORS": "AUTO",
    "BAJAJ-AUTO": "AUTO", "HEROMOTOCO": "AUTO", "EICHERMOT": "AUTO",
    "TVSMOTOR": "AUTO", "ASHOKLEY": "AUTO", "BHARATFORG": "AUTO",
    "MOTHERSON": "AUTO", "BOSCHLTD": "AUTO", "EXIDEIND": "AUTO",
    "MRF": "AUTO", "BALKRISIND": "AUTO", "APOLLOTYRE": "AUTO",
    "TATASTEEL": "METAL", "JSWSTEEL": "METAL", "HINDALCO": "METAL",
    "VEDL": "METAL", "SAIL": "METAL", "NMDC": "METAL",
    "NATIONALUM": "METAL", "JINDALSTEL": "METAL", "HINDZINC": "METAL",
    "APLAPOLLO": "METAL", "BHARTIARTL": "TELECOM", "IDEA": "TELECOM",
    "TATACOMM": "TELECOM", "INDUSTOWER": "TELECOM",
    "DLF": "REALTY", "GODREJPROP": "REALTY", "OBEROIRLTY": "REALTY",
    "PRESTIGE": "REALTY", "LODHA": "REALTY", "PHOENIXLTD": "REALTY",
    "PIDILITIND": "CHEM", "SRF": "CHEM", "PIIND": "CHEM",
    "UPL": "CHEM", "DEEPAKNTR": "CHEM", "AARTIIND": "CHEM",
    "TATACHEM": "CHEM", "NAVINFLUOR": "CHEM",
    "BAJFINANCE": "FINANCE", "BAJAJFINSV": "FINANCE", "CHOLAFIN": "FINANCE",
    "SHRIRAMFIN": "FINANCE", "MUTHOOTFIN": "FINANCE", "LICHSGFIN": "FINANCE",
    "PFC": "FINANCE", "RECLTD": "FINANCE", "IRFC": "FINANCE",
    "JIOFIN": "FINANCE", "SBICARD": "FINANCE",
    "LICI": "INSURANCE", "HDFCLIFE": "INSURANCE", "SBILIFE": "INSURANCE",
    "ICICIGI": "INSURANCE", "ICICIPRULI": "INSURANCE",
    "INDIGO": "AVIATION", "IRCTC": "TRAVEL", "ZOMATO": "CONSUMER",
    "PAYTM": "FINTECH", "NYKAA": "CONSUMER", "POLICYBZR": "FINTECH",
}


def sector_of(symbol: str) -> str:
    base = symbol.replace(".NS", "").upper()
    if base in _SECTOR_EXPLICIT:
        return _SECTOR_EXPLICIT[base]
    for key, sector in _SECTOR_KEYS.items():
        if key in base:
            return sector
    return f"OTHER_{base}"


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
def fetch_daily(symbol: str) -> pd.DataFrame:
    """1 year daily + indicators (200 EMA needs the warm-up)."""
    df = yf.Ticker(symbol).history(period="1y", interval="1d")
    if df.empty:
        return df
    df = df.rename(columns=str.title)
    idx = df.index
    if idx.tz is None:
        idx = idx.tz_localize("UTC")
    df.index = idx.tz_convert(IST)
    df["date"] = df.index.date
    df["ema200"] = df["Close"].ewm(span=200, adjust=False, min_periods=200).mean()
    df["rsi"] = bt._compute_rsi(df["Close"], 14)
    df["atr"] = bt._compute_atr(df, 14)
    df["high_20"] = df["High"].rolling(20, min_periods=1).max()
    df["high_20_prev"] = df["high_20"].shift(1)
    df["low_10"] = df["Low"].rolling(10, min_periods=1).min()
    df["vol20"] = df["Volume"].rolling(20, min_periods=5).mean()
    return df.dropna(subset=["ema200", "rsi", "atr", "high_20_prev", "low_10", "vol20"])


def fetch_hourly(symbol: str) -> pd.DataFrame:
    return bt.fetch_1h(symbol)


def fetch_vix() -> dict:
    """date -> India VIX close (daily bars)."""
    try:
        df = yf.Ticker("^INDIAVIX").history(period="1y", interval="1d")
    except Exception:  # noqa: BLE001
        return {}
    if df.empty:
        return {}
    df = df.rename(columns=str.title)
    idx = df.index
    if idx.tz is None:
        idx = idx.tz_localize("UTC")
    df.index = idx.tz_convert(IST)
    return {ts.date(): float(v) for ts, v in df["Close"].dropna().items()}


def vix_prev_map(vix: dict) -> dict:
    """day -> last VIX close STRICTLY before that day (no look-ahead)."""
    out = {}
    last = None
    for day in sorted(vix):
        out[day] = last
        last = vix[day]
    return out


def build_panel(fn, symbols):
    data = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for symbol, df in zip(symbols, pool.map(fn, symbols)):
            if df is not None and not df.empty:
                data[symbol] = df
    return data


def top_liquidity_by_day(daily: dict, n: int) -> dict:
    per_symbol = {
        s: dict(zip(df["date"], df["vol20"])) for s, df in daily.items()
    }
    days = sorted({d for mapping in per_symbol.values() for d in mapping})
    last: dict[str, float] = {}
    out: dict = {}
    for day in days:
        for symbol, mapping in per_symbol.items():
            value = mapping.get(day)
            if value is not None and pd.notna(value):
                last[symbol] = float(value)
        ranked = sorted(last.items(), key=lambda kv: kv[1], reverse=True)
        out[day] = {s for s, _ in ranked[:n]}
    return out


# ---------------------------------------------------------------------------
# Sizing / filters
# ---------------------------------------------------------------------------
def position_shares(entry: float, atr: float, eng, cfg: dict) -> int:
    risk_per_share = 2.0 * atr
    if risk_per_share <= 0:
        return 0
    if "risk_pct" in cfg:
        risk_budget = max(50.0, cfg["risk_pct"] * eng.cash)
    else:
        risk_budget = FIXED_RISK
    by_risk = int(risk_budget / risk_per_share)
    by_cap = int(eng.available_capital() / entry) if entry > 0 else 0
    return max(min(by_risk, by_cap), 0)


def filters_ok(symbol: str, day, eng, cfg: dict, ctx: dict) -> tuple[bool, str]:
    if "vix_max" in cfg:
        vix = ctx["vix_prev"].get(day)
        if vix is None or vix > cfg["vix_max"]:
            return False, "vix"
    if "top_n" in cfg:
        allowed = ctx["top_by_day"].get(day)
        if allowed is not None and symbol not in allowed:
            return False, "liquidity"
    if "sector_cap" in cfg:
        sector = ctx["sector"][symbol]
        open_count = sum(1 for p in eng.positions if p.get("sector") == sector)
        if open_count >= cfg["sector_cap"]:
            return False, "sector"
    return True, ""


def _make_position(symbol, entry, atr, shares, bar, stop, sector) -> dict:
    return {
        "symbol": symbol, "side": "LONG",
        "entry": entry, "cost": shares * entry,
        "initial_stop": stop, "trailing_stop": stop,
        "shares": shares, "risk_per_share": 2.0 * atr,
        "entry_time": bar.name, "hold_days": 0,
        "last_date": bar["date"], "sector": sector,
    }


# ---------------------------------------------------------------------------
# Strategy B with optional filters (baseline logic copied from backtest.py)
# ---------------------------------------------------------------------------
def run_b(daily, days, ts_map, symbols, cfg, ctx):
    eng = bt.Engine(daily, days, ts_map)
    blocked = {"vix": 0, "liquidity": 0, "sector": 0, "gap": 0}

    for ts in days:
        current = {}
        for symbol in symbols:
            im = ts_map[symbol]
            if ts in im:
                current[symbol] = (daily[symbol].iloc[im[ts]], im[ts])
        if not current:
            continue

        for pos in list(eng.positions):
            if pos["symbol"] not in current:
                continue
            bar, _ = current[pos["symbol"]]
            if pos["last_date"] != bar["date"]:
                pos["hold_days"] += 1
                pos["last_date"] = bar["date"]
            trail = max(pos["initial_stop"], float(bar["low_10"]))
            pos["trailing_stop"] = trail
            if float(bar["Low"]) <= trail:
                eng.close_trade(pos, trail, bar.name, "STOP")

        for symbol in symbols:
            if symbol not in current or eng.has_position(symbol):
                continue
            bar, bar_idx = current[symbol]
            if bar_idx < 1:
                continue
            prev = daily[symbol].iloc[bar_idx - 1]
            entry = float(bar["Open"])
            if not (pd.notna(entry) and entry > 0):
                continue
            prev_close = float(prev["Close"])
            breakout = float(prev["high_20_prev"])
            if not (prev_close > breakout and prev_close > float(prev["ema200"])):
                continue

            day = bar["date"]
            ok, why = filters_ok(symbol, day, eng, cfg, ctx)
            if not ok:
                blocked[why] += 1
                continue
            if cfg.get("gap_max") and entry > breakout * (1 + cfg["gap_max"]):
                blocked["gap"] += 1
                continue

            shares = position_shares(entry, float(prev["atr"]), eng, cfg)
            if shares < 1:
                continue
            stop = entry - 2.0 * float(prev["atr"])
            eng.positions.append(_make_position(
                symbol, entry, float(prev["atr"]), shares, bar, stop,
                ctx["sector"][symbol]))
            eng.committed_capital += shares * entry

    last_ts = days[-1]
    for pos in list(eng.positions):
        df, im = daily[pos["symbol"]], ts_map[pos["symbol"]]
        exit_bar = df.iloc[im[last_ts]] if last_ts in im else df.iloc[-1]
        eng.close_trade(pos, float(exit_bar["Close"]), exit_bar.name, "END_OF_DATA")
    return eng.trades, eng.cash, eng.max_drawdown_pct, blocked


# ---------------------------------------------------------------------------
# Strategy C with optional filters
# ---------------------------------------------------------------------------
def run_c(hourly, timestamps, ts_map, symbols, cfg, ctx):
    eng = bt.Engine(hourly, timestamps, ts_map)
    blocked = {"vix": 0, "liquidity": 0, "sector": 0, "gap": 0}

    for ts in timestamps:
        current = {}
        for symbol in symbols:
            im = ts_map[symbol]
            if ts in im:
                current[symbol] = (hourly[symbol].iloc[im[ts]], im[ts])
        if not current:
            continue

        for pos in list(eng.positions):
            if pos["symbol"] not in current:
                continue
            bar, _ = current[pos["symbol"]]
            if pos["last_date"] != bar["date"]:
                pos["hold_days"] += 1
                pos["last_date"] = bar["date"]
            if float(bar["Low"]) <= pos["trailing_stop"]:
                eng.close_trade(pos, pos["trailing_stop"], bar.name, "STOP")
                continue
            if float(bar["rsi"]) > 65.0:
                eng.close_trade(pos, float(bar["Close"]), bar.name, "RSI_EXIT")
                continue
            if pos["hold_days"] >= MAX_HOLD_DAYS:
                eng.close_trade(pos, float(bar["Close"]), bar.name, "MAX_HOLD")

        for symbol in symbols:
            if symbol not in current or eng.has_position(symbol):
                continue
            bar, bar_idx = current[symbol]
            if bar_idx < 1:
                continue
            prev = hourly[symbol].iloc[bar_idx - 1]
            entry = float(bar["Open"])
            if not (pd.notna(entry) and entry > 0):
                continue
            if not (float(prev["Close"]) > float(prev["ema200"]) and float(prev["rsi"]) < 35.0):
                continue

            ok, why = filters_ok(symbol, bar["date"], eng, cfg, ctx)
            if not ok:
                blocked[why] += 1
                continue

            shares = position_shares(entry, float(prev["atr"]), eng, cfg)
            if shares < 1:
                continue
            stop = entry - 2.0 * float(prev["atr"])
            eng.positions.append(_make_position(
                symbol, entry, float(prev["atr"]), shares, bar, stop,
                ctx["sector"][symbol]))
            eng.committed_capital += shares * entry

    last_ts = timestamps[-1]
    for pos in list(eng.positions):
        df, im = hourly[pos["symbol"]], ts_map[pos["symbol"]]
        exit_bar = df.iloc[im[last_ts]] if last_ts in im else df.iloc[-1]
        eng.close_trade(pos, float(exit_bar["Close"]), exit_bar.name, "END_OF_DATA")
    return eng.trades, eng.cash, eng.max_drawdown_pct, blocked


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
def metrics(name, trades, cash, dd, blocked):
    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] < 0]
    total_pnl = cash - CAPITAL
    return {
        "name": name,
        "trades": len(trades),
        "win_rate": 100.0 * len(wins) / len(trades) if trades else 0.0,
        "pnl": total_pnl,
        "dd": dd,
        "avg_win": sum(t["pnl"] for t in wins) / len(wins) if wins else 0.0,
        "avg_loss": sum(t["pnl"] for t in losses) / len(losses) if losses else 0.0,
        "blocked": sum(blocked.values()),
        "blocked_detail": dict(blocked),
    }


def print_table(title, rows, baseline):
    print("\n" + "=" * 92)
    print(title)
    print("=" * 92)
    print(f"{'Variant':<20s} {'Trades':>7s} {'Win%':>7s} {'Net P&L':>13s} "
          f"{'vs base':>11s} {'MaxDD':>8s} {'Blocked':>8s}")
    print("-" * 92)
    for r in rows:
        delta = r["pnl"] - baseline["pnl"]
        print(f"{r['name']:<20s} {r['trades']:>7d} {r['win_rate']:>6.2f}% "
              f"{r['pnl']:>+12,.2f} {delta:>+10,.2f} {r['dd']:>7.2f}% "
              f"{r['blocked']:>8d}")
    print("-" * 92)
    print(f"{'':<20s} avg win / avg loss:")
    for r in rows:
        print(f"  {r['name']:<20s} +{r['avg_win']:,.0f} / {r['avg_loss']:,.0f}"
              f"   blocked={r['blocked_detail']}")
    print("=" * 92)


def main() -> None:
    started = time.time()
    universe = get_nifty_100_symbols()
    symbols = screen_stocks(universe, max_selected=15)
    if not symbols:
        print("No symbols selected - abort.")
        return
    print(f"Universe: {len(universe)} symbols -> {len(symbols)} selected")
    print(f"Symbols: {', '.join(symbols)}")

    print("\nFetching daily (1y)...")
    daily_raw = build_panel(fetch_daily, symbols)
    print(f"  {len(daily_raw)} symbols ok")
    print("Fetching hourly (180d)...")
    hourly_raw = build_panel(fetch_hourly, symbols)
    print(f"  {len(hourly_raw)} symbols ok")
    vix = fetch_vix()
    print(f"India VIX data: {len(vix)} days" if vix else "India VIX data: N/A (variant skipped)")

    ctx = {
        "sector": {s: sector_of(s) for s in symbols},
        "vix_prev": vix_prev_map(vix) if vix else {},
        "top_by_day": top_liquidity_by_day(daily_raw, 5),
    }

    # --- Strategy B --------------------------------------------------------
    daily = daily_raw
    b_days = sorted(set().union(*[set(df.index) for df in daily.values()]))
    b_map = {s: {ts: i for i, ts in enumerate(df.index)} for s, df in daily.items()}

    b_configs = [("baseline", {})]
    if vix:
        b_configs.append(("vix<20", {"vix_max": 20.0}))
    b_configs += [
        ("gap<3%", {"gap_max": 0.03}),
        ("top5 liquidity", {"top_n": 5}),
        ("sector cap 2", {"sector_cap": 2}),
        ("risk 0.75%", {"risk_pct": 0.0075}),
        ("vix+gap+sector", {"vix_max": 20.0, "gap_max": 0.03, "sector_cap": 2}),
    ]

    b_rows = []
    for name, cfg in b_configs:
        trades, cash, dd, blocked = run_b(daily, b_days, b_map, list(daily), cfg, ctx)
        b_rows.append(metrics(name, trades, cash, dd, blocked))
        print(f"  B {name:<16s} done ({len(trades)} trades)")

    print_table(f"STRATEGY B - 20-Day Breakout | 1y daily | Rs.{CAPITAL:,.0f} | "
                f"Rs.{FIXED_RISK:.0f} risk", b_rows, b_rows[0])

    # --- Strategy C --------------------------------------------------------
    hourly = hourly_raw
    c_ts = sorted(set().union(*[set(df.index) for df in hourly.values()]))
    c_map = {s: {ts: i for i, ts in enumerate(df.index)} for s, df in hourly.items()}

    c_configs = [("baseline", {})]
    if vix:
        c_configs.append(("vix<20", {"vix_max": 20.0}))
    c_configs += [
        ("top5 liquidity", {"top_n": 5}),
        ("sector cap 2", {"sector_cap": 2}),
        ("risk 0.75%", {"risk_pct": 0.0075}),
        ("vix+sector", {"vix_max": 20.0, "sector_cap": 2}),
    ]

    c_rows = []
    for name, cfg in c_configs:
        trades, cash, dd, blocked = run_c(hourly, c_ts, c_map, list(hourly), cfg, ctx)
        c_rows.append(metrics(name, trades, cash, dd, blocked))
        print(f"  C {name:<16s} done ({len(trades)} trades)")

    print_table(f"STRATEGY C - Uptrend Dip | 180d hourly | Rs.{CAPITAL:,.0f} | "
                f"Rs.{FIXED_RISK:.0f} risk", c_rows, c_rows[0])

    print(f"\nTotal runtime: {time.time() - started:.1f}s")
    print("NOTE: backtest on past data. Filters must be re-validated on paper "
          "before any real money.")


if __name__ == "__main__":
    main()
