"""
live_paper_bot.py
-----------------
Live Paper Trading System for Zerodha Algo Bot (CNC Delivery - LONG Only).

Dual Paper Portfolios:
    Strategy B (20-Day Breakout, 1d candles)  - Rs. 10,000 virtual capital
    Strategy C (Uptrend Dip RSI < 35, 1h)      - Rs. 10,000 virtual capital

Risk: Rs. 150 per trade (strict), max Rs. 10,000 capital per strategy.
Universe: Auto-selected by screener.py (price Rs. 50-800, liquid, > 200 EMA).

State files:
    paper_positions.json   - current open virtual positions per strategy
    paper_trades_log.csv   - all completed paper trades
    bot.pid                - single-instance PID lock

Modes:
    --once   Single scan (test mode)
    --loop   Automatic scan during NSE market hours (09:15-15:30 IST, Mon-Fri)

Telegram alerts via .env (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID).
Console fallback if .env not configured.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import yfinance as yf

from screener import screen_stocks, get_nifty_100_symbols, fetch_1h_data
from telegram_notifier import TelegramNotifier
from trading_costs import net_pnl
import risk_guard

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
CAPITAL = 10_000.0          # per strategy
RISK_PER_TRADE = 150.0      # per trade
DELIVERY_PCT = 0.001        # legacy reference (ippo trading_costs.py use aagudhu)
MAX_HOLD_DAYS = 15
MAX_OPEN_PER_STRATEGY = 5   # diversification / capital safety
MAX_NEW_PER_SCAN = 3        # avoid dumping all capital in one scan
COOLDOWN_DAYS = 3           # re-entry ban after a stop-out
IST = "Asia/Kolkata"
TZ = ZoneInfo(IST)

# NSE trading holidays (YYYY-MM-DD). Freshness check already blocks trading on
# stale data, this list just stops pointless scans on known market holidays.
# Single source of truth: market_calendar.py (CEO agent-um ithaye use pannum).
from market_calendar import HOLIDAYS as NSE_HOLIDAYS  # noqa: E402

POSITIONS_FILE = "paper_positions.json"
TRADES_FILE = "paper_trades_log.csv"
PID_FILE = "bot.pid"


TRAIL_BE_PCT = 0.0025       # 0.25% breakeven trail (Strategy A style, not used in B/C)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("live_paper_bot")

# Daily rotating file log (console.log = current process output, bot.log = history)
LOG_DIR = Path(__file__).resolve().parent / "logs"
LOG_DIR.mkdir(exist_ok=True)
_file_handler = TimedRotatingFileHandler(
    LOG_DIR / "bot.log", when="midnight", backupCount=14, encoding="utf-8"
)
_file_handler.setFormatter(
    logging.Formatter("%(asctime)s | %(levelname)-8s | %(message)s", "%H:%M:%S")
)
if os.environ.get("BOT_NO_FILE_LOG") != "1":
    logging.getLogger().addHandler(_file_handler)

# --------------------------------------------------------------------------- #
# Single-instance lock (OS-level file lock - crash aanaalum automatic release)
# --------------------------------------------------------------------------- #
_lock_handle = None


def acquire_pid_lock() -> bool:
    """Ensure only one instance of the bot runs at a time.

    PID file matrum OS file lock rendum use panrom. Bot crash/force-kill
    aanaalum OS lock automatic-a release aagum - so stale PID file problem illa.
    """
    global _lock_handle
    try:
        _lock_handle = open(PID_FILE, "a+", encoding="utf-8")
        _lock_handle.seek(0)
        _lock_handle.write(f"{os.getpid():<10}")
        _lock_handle.flush()
        _lock_handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(_lock_handle.fileno(), msvcrt.LK_NBLCK, 10)
        else:
            import fcntl
            fcntl.flock(_lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log.error("Another instance is already running (lock busy). Exiting.")
        try:
            _lock_handle.close()
        except Exception:  # noqa: BLE001
            pass
        _lock_handle = None
        return False

    import atexit
    atexit.register(release_pid_lock)
    return True


def release_pid_lock() -> None:
    """Release lock and remove PID file on exit."""
    global _lock_handle
    try:
        if _lock_handle is not None:
            if os.name == "nt":
                import msvcrt
                try:
                    msvcrt.locking(_lock_handle.fileno(), msvcrt.LK_UNLCK, 10)
                except OSError:
                    pass
            _lock_handle.close()
            _lock_handle = None
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
    except OSError:
        pass


# --------------------------------------------------------------------------- #
# Indicator helpers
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


def _normalise_1h(df: pd.DataFrame) -> pd.DataFrame:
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
    """1h data - screener-la already download aana data-ah reuse pannum (cache)."""
    return fetch_1h_data(symbol)


def fetch_1d(symbol: str) -> pd.DataFrame:
    # 2 years - 200 EMA proper-a warm up aaga (1y-la early rows bias irukkum)
    df = yf.Ticker(symbol).history(period="2y", interval="1d")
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
    df["vol_ma20"] = df["Volume"].rolling(20, min_periods=1).mean()
    df["high_20"] = df["High"].rolling(20, min_periods=1).max()
    df["high_20_prev"] = df["high_20"].shift(1)
    df["low_10"] = df["Low"].rolling(10, min_periods=1).min()
    return df.dropna(subset=["ema200", "rsi", "atr", "high_20", "high_20_prev", "low_10"])


# --------------------------------------------------------------------------- #
# State persistence
# --------------------------------------------------------------------------- #
def load_positions() -> dict:
    """Load paper_positions.json (corrupt file-ah safe-a handle pannum)."""
    default = {
        "Strategy B": {"capital": CAPITAL, "positions": []},
        "Strategy C": {"capital": CAPITAL, "positions": []},
        "cooldown": {},
    }
    path = Path(POSITIONS_FILE)
    if not path.exists():
        return default

    try:
        with open(path, "r", encoding="utf-8") as f:
            state = json.load(f)
    except (json.JSONDecodeError, OSError) as exc:
        log.error(f"positions file corrupt ({exc}) - fresh state use panren")
        try:
            path.rename(path.with_suffix(".corrupt.json"))
        except OSError:
            pass
        return default

    for name in ("Strategy B", "Strategy C"):
        bucket = state.setdefault(name, {"capital": CAPITAL, "positions": []})
        bucket.setdefault("capital", CAPITAL)
        bucket.setdefault("positions", [])
        # last_date JSON-la string-a save aagum - compare pannum podhu str-a vainganum
        for pos in bucket["positions"]:
            pos["last_date"] = str(pos.get("last_date", ""))
            pos["hold_days"] = int(pos.get("hold_days", 0))

    state.setdefault("cooldown", {})
    return state


def save_positions(state: dict) -> None:
    """Atomic save - crash aanaalum file half-write aagaadhu."""
    tmp = Path(POSITIONS_FILE + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, default=str)
    os.replace(tmp, POSITIONS_FILE)



def log_trade(symbol: str, strategy: str, side: str, entry: float,
              exit_price: float, shares: int, entry_time, exit_time,
              hold_days: int, pnl: float, reason: str) -> None:
    """Append a completed trade to paper_trades_log.csv."""
    file_exists = Path(TRADES_FILE).exists()
    with open(TRADES_FILE, "a", newline="") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow([
                "symbol", "strategy", "side", "entry", "exit", "shares",
                "entry_time", "exit_time", "hold_days", "pnl", "reason",
            ])
        writer.writerow([
            symbol, strategy, side, entry, exit_price, shares,
            str(entry_time), str(exit_time), hold_days, pnl, reason,
        ])


# --------------------------------------------------------------------------- #
# Market hours check
# --------------------------------------------------------------------------- #
def now_ist() -> datetime:
    """Current time in IST (PC timezone settings-ah nambaathe)."""
    return datetime.now(TZ)


def _is_trading_day(day) -> bool:
    return day.weekday() < 5 and day.strftime("%Y-%m-%d") not in NSE_HOLIDAYS


def is_market_hours() -> bool:
    """True if now is within NSE market hours (09:15-15:30 IST, Mon-Fri)."""
    now = now_ist()
    if not _is_trading_day(now.date()):
        return False
    return (now.hour, now.minute) >= (9, 15) and (now.hour, now.minute) <= (15, 30)


def next_market_open() -> datetime:
    """Next valid market open (weekend/holiday skip)."""
    now = now_ist()
    for offset in range(0, 15):
        day = (now + timedelta(days=offset)).date()
        if not _is_trading_day(day):
            continue
        open_dt = datetime(day.year, day.month, day.day, 9, 15, tzinfo=TZ)
        if open_dt > now:
            return open_dt
    return now + timedelta(days=1)


_WARMUP_STATE: dict[str, str] = {"date": ""}


def _preopen_warmup() -> None:
    """09:05-09:15-la data cache + NIFTY regime pre-load.

    Market open-la first scan instant-a mudiyum (cold download lag illa).
    Trading decision edhuvum edukaadhu - data mattum warm pannum.
    """
    now = now_ist()
    today = now.date().isoformat()
    if _WARMUP_STATE["date"] == today or not _is_trading_day(now.date()):
        return
    if not ((9, 5) <= (now.hour, now.minute) < (9, 15)):
        return

    _WARMUP_STATE["date"] = today
    log.info("Pre-open warm-up start (screener cache + NIFTY regime)...")
    try:
        universe = get_nifty_100_symbols()
        selected = screen_stocks(universe, max_selected=15)
        market_regime_ok()
        log.info(f"Pre-open warm-up done ({len(selected)} stocks cached)")
    except Exception as exc:  # noqa: BLE001
        log.warning(f"Pre-open warm-up failed ({exc}) - market open-la retry aagum")


def wait_until_market_open() -> None:
    """Market open varum varaikkum wait (clock change/sleep-um handle aagum)."""
    target = next_market_open()
    log.info(f"Market closed. Waiting until {target:%Y-%m-%d %H:%M} IST")
    while not is_market_hours():
        _preopen_warmup()
        remaining = (target - now_ist()).total_seconds()
        if remaining <= 0:
            # Target time vandhuduchu - inimey is_market_hours paathukkalam
            target = next_market_open()
            if (target - now_ist()).total_seconds() > 0:
                continue
            break
        time.sleep(min(remaining, 60.0))


_regime_cache: dict[str, tuple[float, bool, float]] = {}


def market_regime_ok() -> bool:
    """
    NIFTY 50 200-day EMA ku mela irundha mattum LONG entry allow.
    Downtrend-la breakout/dip buys false signal aagum - adha thadukkum.
    """
    cached = _regime_cache.get("nifty")
    if cached and time.time() - cached[0] < cached[2]:
        return cached[1]

    ok = False
    ttl = 60.0
    try:
        df = yf.Ticker("^NSEI").history(period="2y", interval="1d")
        if not df.empty:
            close = df["Close"].dropna()
            if len(close) >= 50:
                ema200 = close.ewm(span=200, adjust=False).mean()
                ok = float(close.iloc[-1]) > float(ema200.iloc[-1])
                ttl = 600.0
                log.info(
                    f"NIFTY regime: close={float(close.iloc[-1]):.0f} "
                    f"ema200={float(ema200.iloc[-1]):.0f} -> "
                    f"{'LONGS ON' if ok else 'LONGS OFF'}"
                )
    except Exception as exc:  # noqa: BLE001
        log.warning(f"Regime check failed ({exc}) - new entries skip panren")
        ok = False

    # Success 10 nimisham cache; failure 1 nimisham mattum (open-la quick retry)
    _regime_cache["nifty"] = (time.time(), ok, ttl)
    return ok


def _last_bar_date(df: pd.DataFrame):
    if df is None or df.empty:
        return None
    idx = df.index[-1]
    return idx.date() if hasattr(idx, "date") else None


def _daily_fresh(df: pd.DataFrame) -> bool:
    """Today-oda daily candle irukkanum (stale data-la entry koodadhu)."""
    return _last_bar_date(df) == now_ist().date()


def _hourly_fresh(df: pd.DataFrame) -> bool:
    """Latest 1h candle ippo 2 manikku mela old-a irukkakoodadhu."""
    if df is None or df.empty:
        return False
    idx = df.index[-1]
    if not hasattr(idx, "date") or idx.date() != now_ist().date():
        return False
    try:
        age = (now_ist() - idx).total_seconds()
    except TypeError:
        return False
    return 0 <= age <= 2 * 3600



def _in_cooldown(state: dict, strategy: str, symbol: str) -> bool:
    raw = state.get("cooldown", {}).get(f"{strategy}:{symbol}")
    if not raw:
        return False
    try:
        exit_day = datetime.fromisoformat(str(raw)).date()
    except ValueError:
        return False
    return (now_ist().date() - exit_day).days < COOLDOWN_DAYS


def _set_cooldown(state: dict, strategy: str, symbol: str) -> None:
    state.setdefault("cooldown", {})[f"{strategy}:{symbol}"] = now_ist().date().isoformat()


# --------------------------------------------------------------------------- #
# Strategy B: 20-Day Breakout (1d)
# --------------------------------------------------------------------------- #
def run_strategy_b(state: dict, notifier: TelegramNotifier,
                   selected_symbols: list[str], dry_run: bool = False) -> dict:
    """Scan daily breakout signals and manage positions for Strategy B."""
    strategy_name = "Strategy B"
    strat_state = state[strategy_name]
    positions = strat_state["positions"]


    # Fetch data for all selected symbols (parallel - market open la lag aagaadhu)
    all_data = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(fetch_1d, symbol): symbol for symbol in selected_symbols}
        for future in futures:
            symbol = futures[future]
            try:
                df = future.result()
            except Exception as exc:  # noqa: BLE001
                log.warning(f"{symbol} daily data fail: {exc}")
                continue
            if df is not None and not df.empty:
                all_data[symbol] = df

    if not all_data:
        return state

    # --- 1. Manage open positions ---------------------------------------
    for pos in list(positions):
        symbol = pos["symbol"]
        if symbol not in all_data:
            continue
        df = all_data[symbol]
        bar = df.iloc[-1]
        low = float(bar["Low"])
        close = float(bar["Close"])

        # Trailing stop: max(initial_stop, 10-day low)
        trail_stop = max(pos["initial_stop"], float(bar["low_10"]))
        pos["trailing_stop"] = trail_stop

        # Same-bar: STOP first
        if low <= trail_stop:
            pnl = net_pnl(pos["entry"], trail_stop, pos["shares"])
            strat_state["capital"] += pnl
            positions.remove(pos)
            if not dry_run:
                _set_cooldown(state, strategy_name, symbol)
                log_trade(
                    symbol, strategy_name, "LONG", pos["entry"], trail_stop,
                    pos["shares"], pos["entry_time"], bar.name, pos["hold_days"],
                    pnl, "STOP",
                )
                notifier.send_trade_alert(
                    symbol, strategy_name, "LONG", pos["entry"], trail_stop,
                    pos["shares"], pnl, "STOP LOSS", pos["hold_days"],
                )
            log.info(f"{strategy_name} | {symbol} STOP @ {trail_stop:.2f} P&L={pnl:+.2f}")
            continue

        # Max hold days
        bar_date = str(bar["date"])
        if str(pos["last_date"]) != bar_date:
            pos["hold_days"] += 1
            pos["last_date"] = bar_date

        if pos["hold_days"] >= MAX_HOLD_DAYS:
            pnl = net_pnl(pos["entry"], close, pos["shares"])
            strat_state["capital"] += pnl
            positions.remove(pos)
            if not dry_run:
                _set_cooldown(state, strategy_name, symbol)
                log_trade(
                    symbol, strategy_name, "LONG", pos["entry"], close,
                    pos["shares"], pos["entry_time"], bar.name, pos["hold_days"],
                    pnl, "MAX_HOLD",
                )
                notifier.send_trade_alert(
                    symbol, strategy_name, "LONG", pos["entry"], close,
                    pos["shares"], pnl, "MAX HOLD", pos["hold_days"],
                )
            log.info(f"{strategy_name} | {symbol} MAX_HOLD @ {close:.2f} P&L={pnl:+.2f}")

    # --- 2. Check for new entry signals ---------------------------------
    committed = sum(p["cost"] for p in positions)
    available = strat_state["capital"] - committed

    if not market_regime_ok():
        log.info(f"{strategy_name}: NIFTY downtrend - new entries skip")
        available = 0.0

    block = risk_guard.entry_block_reason(
        strategy_name, len(positions), TRADES_FILE,
        strategy_capital=float(strat_state["capital"]),
    )
    if block:
        log.warning(f"{strategy_name}: entry BLOCKED - {block}")
        risk_guard.log_decision("bot", "ENTRY_BLOCKED", block,
                                {"strategy": strategy_name, "open": len(positions)})
        available = 0.0

    entries = 0
    for symbol in selected_symbols:
        if entries >= MAX_NEW_PER_SCAN or len(positions) >= MAX_OPEN_PER_STRATEGY:
            break
        if symbol not in all_data:
            continue
        if any(p["symbol"] == symbol for p in positions):
            continue
        if _in_cooldown(state, strategy_name, symbol):
            continue

        df = all_data[symbol]
        if len(df) < 25:
            continue
        if not _daily_fresh(df):
            log.info(f"{strategy_name} | {symbol}: daily candle stale - skip")
            continue

        prev = df.iloc[-2]   # signal candle (previous closed)
        bar = df.iloc[-1]    # today's candle (entry = current price)
        entry = float(bar["Close"])
        if not (pd.notna(entry) and entry > 0):
            continue

        prev_close = float(prev["Close"])
        prev_high_20_prev = float(prev["high_20_prev"])
        prev_ema200 = float(prev["ema200"])
        prev_rsi = float(prev["rsi"])

        # Breakout: Close above 20-day high AND above 200 EMA
        if not (prev_close > prev_high_20_prev and prev_close > prev_ema200):
            continue

        # Profit filters: volume confirmation + not overbought
        avg_vol20 = float(prev.get("vol_ma20", prev["Volume"]))
        if avg_vol20 > 0 and float(prev["Volume"]) < 1.2 * avg_vol20:
            continue
        if prev_rsi > 75.0:
            continue

        # --- Risk-based position sizing (matches backtest.py) -----------
        risk_per_share = 2.0 * float(prev["atr"])
        shares_by_risk = int(RISK_PER_TRADE / risk_per_share) if risk_per_share > 0 else 0
        shares_by_capital = int(available / entry) if entry > 0 else 0
        shares = max(min(shares_by_risk, shares_by_capital), 0)
        if shares < 1:
            continue

        cost = shares * entry
        if cost > available:
            continue

        stop = entry - risk_per_share
        position = {
            "symbol": symbol,
            "side": "LONG",
            "entry": entry,
            "cost": cost,
            "initial_stop": stop,
            "trailing_stop": stop,
            "target": None,
            "shares": shares,
            "risk_per_share": risk_per_share,
            "entry_time": str(bar.name),
            "hold_days": 0,
            "last_date": str(bar["date"]),
        }
        if not dry_run:
            positions.append(position)
        committed += cost
        available -= cost
        entries += 1

        log.info(
            f"{strategy_name} | {symbol} BREAKOUT BUY @ {entry:.2f} qty={shares}"
        )
        if not dry_run:
            notifier.send_trade_alert(
                symbol, strategy_name, "LONG", entry, None,
                shares, None, "20-day breakout above 200 EMA",
            )

    state[strategy_name] = strat_state
    return state



# --------------------------------------------------------------------------- #
# Strategy C: Uptrend Dip / Mean Reversion (1h)
# --------------------------------------------------------------------------- #
def run_strategy_c(state: dict, notifier: TelegramNotifier,
                   selected_symbols: list[str], dry_run: bool = False) -> dict:
    """Scan RSI dip signals and manage positions for Strategy C."""
    strategy_name = "Strategy C"
    strat_state = state[strategy_name]
    positions = strat_state["positions"]

    # Fetch data for all selected symbols (parallel - market open la lag aagaadhu)
    all_data = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(fetch_1h, symbol): symbol for symbol in selected_symbols}
        for future in futures:
            symbol = futures[future]
            try:
                df = future.result()
            except Exception as exc:  # noqa: BLE001
                log.warning(f"{symbol} 1h data fail: {exc}")
                continue
            if df is not None and not df.empty:
                all_data[symbol] = df

    if not all_data:
        return state

    # --- 1. Manage open positions ---------------------------------------
    for pos in list(positions):
        symbol = pos["symbol"]
        if symbol not in all_data:
            continue
        df = all_data[symbol]
        bar = df.iloc[-1]
        low = float(bar["Low"])
        close = float(bar["Close"])
        rsi = float(bar["rsi"])

        # Same-bar: STOP first
        if low <= pos["trailing_stop"]:
            pnl = net_pnl(pos["entry"], pos["trailing_stop"], pos["shares"])
            strat_state["capital"] += pnl
            positions.remove(pos)
            if not dry_run:
                _set_cooldown(state, strategy_name, symbol)
                log_trade(
                    symbol, strategy_name, "LONG", pos["entry"], pos["trailing_stop"],
                    pos["shares"], pos["entry_time"], bar.name, pos["hold_days"],
                    pnl, "STOP",
                )
                notifier.send_trade_alert(
                    symbol, strategy_name, "LONG", pos["entry"], pos["trailing_stop"],
                    pos["shares"], pnl, "STOP LOSS", pos["hold_days"],
                )
            log.info(f"{strategy_name} | {symbol} STOP @ {pos['trailing_stop']:.2f} P&L={pnl:+.2f}")
            continue

        # RSI exit (> 65)
        if rsi > 65.0:
            pnl = net_pnl(pos["entry"], close, pos["shares"])
            strat_state["capital"] += pnl
            positions.remove(pos)
            if not dry_run:
                log_trade(
                    symbol, strategy_name, "LONG", pos["entry"], close,
                    pos["shares"], pos["entry_time"], bar.name, pos["hold_days"],
                    pnl, "RSI_EXIT",
                )
                notifier.send_trade_alert(
                    symbol, strategy_name, "LONG", pos["entry"], close,
                    pos["shares"], pnl, "RSI > 65 EXIT", pos["hold_days"],
                )
            log.info(f"{strategy_name} | {symbol} RSI_EXIT @ {close:.2f} P&L={pnl:+.2f}")
            continue

        # Max hold days
        bar_date = str(bar["date"])
        if str(pos["last_date"]) != bar_date:
            pos["hold_days"] += 1
            pos["last_date"] = bar_date

        if pos["hold_days"] >= MAX_HOLD_DAYS:
            pnl = net_pnl(pos["entry"], close, pos["shares"])
            strat_state["capital"] += pnl
            positions.remove(pos)
            if not dry_run:
                log_trade(
                    symbol, strategy_name, "LONG", pos["entry"], close,
                    pos["shares"], pos["entry_time"], bar.name, pos["hold_days"],
                    pnl, "MAX_HOLD",
                )
                notifier.send_trade_alert(
                    symbol, strategy_name, "LONG", pos["entry"], close,
                    pos["shares"], pnl, "MAX HOLD", pos["hold_days"],
                )
            log.info(f"{strategy_name} | {symbol} MAX_HOLD @ {close:.2f} P&L={pnl:+.2f}")

    # --- 2. Check for new entry signals ---------------------------------
    committed = sum(p["cost"] for p in positions)
    available = strat_state["capital"] - committed

    if not market_regime_ok():
        log.info(f"{strategy_name}: NIFTY downtrend - new entries skip")
        available = 0.0

    block = risk_guard.entry_block_reason(
        strategy_name, len(positions), TRADES_FILE,
        strategy_capital=float(strat_state["capital"]),
    )
    if block:
        log.warning(f"{strategy_name}: entry BLOCKED - {block}")
        risk_guard.log_decision("bot", "ENTRY_BLOCKED", block,
                                {"strategy": strategy_name, "open": len(positions)})
        available = 0.0

    entries = 0
    for symbol in selected_symbols:
        if entries >= MAX_NEW_PER_SCAN or len(positions) >= MAX_OPEN_PER_STRATEGY:
            break
        if symbol not in all_data:
            continue
        if any(p["symbol"] == symbol for p in positions):
            continue
        if _in_cooldown(state, strategy_name, symbol):
            continue

        df = all_data[symbol]
        if len(df) < 25:
            continue
        if not _hourly_fresh(df):
            log.info(f"{strategy_name} | {symbol}: 1h candle stale - skip")
            continue

        prev = df.iloc[-2]   # signal candle
        bar = df.iloc[-1]    # current hour candle
        entry = float(bar["Close"])
        if not (pd.notna(entry) and entry > 0):
            continue

        prev_close = float(prev["Close"])
        prev_ema200 = float(prev["ema200"])
        prev_rsi = float(prev["rsi"])

        # Deep dip in uptrend: Close > 200 EMA AND RSI < 35
        if not (prev_close > prev_ema200 and prev_rsi < 35.0):
            continue

        # Reversal confirmation: current candle green (falling knife avoid)
        if float(bar["Close"]) <= float(bar["Open"]):
            continue

        # --- Risk-based position sizing (matches backtest.py) -----------
        risk_per_share = 2.0 * float(prev["atr"])
        shares_by_risk = int(RISK_PER_TRADE / risk_per_share) if risk_per_share > 0 else 0
        shares_by_capital = int(available / entry) if entry > 0 else 0
        shares = max(min(shares_by_risk, shares_by_capital), 0)
        if shares < 1:
            continue

        cost = shares * entry
        if cost > available:
            continue

        stop = entry - risk_per_share
        position = {
            "symbol": symbol,
            "side": "LONG",
            "entry": entry,
            "cost": cost,
            "initial_stop": stop,
            "trailing_stop": stop,
            "target": None,
            "shares": shares,
            "risk_per_share": risk_per_share,
            "entry_time": str(bar.name),
            "hold_days": 0,
            "last_date": str(bar["date"]),
        }
        if not dry_run:
            positions.append(position)
        committed += cost
        available -= cost
        entries += 1

        log.info(
            f"{strategy_name} | {symbol} DIP BUY @ {entry:.2f} qty={shares} RSI={prev_rsi:.1f}"
        )
        if not dry_run:
            notifier.send_trade_alert(
                symbol, strategy_name, "LONG", entry, None,
                shares, None, f"Uptrend dip RSI={prev_rsi:.1f} < 35",
            )

    state[strategy_name] = strat_state
    return state



# --------------------------------------------------------------------------- #
# Telegram /status command handler
# --------------------------------------------------------------------------- #
def handle_telegram_command(text: str, notifier: TelegramNotifier,
                            state: dict, last_scan_time: datetime) -> None:
    """Handle /status or 'status' messages from the authorized chat."""
    lower = text.strip().lower()
    if "status" not in lower:
        return

    total_capital = sum(state[name]["capital"] for name in ("Strategy B", "Strategy C"))
    total_pnl = total_capital - 2 * CAPITAL
    total_open = sum(len(state[name]["positions"]) for name in ("Strategy B", "Strategy C"))

    lines = [
        "<b>[STATUS] PAPER BOT STATUS</b>",
        f"<b>Time:</b> {now_ist().strftime('%Y-%m-%d %H:%M IST')}",
        f"<b>Last Scan:</b> {last_scan_time.strftime('%Y-%m-%d %H:%M IST') if last_scan_time else 'N/A'}",
        "",
    ]
    for name in ("Strategy B", "Strategy C"):
        s = state[name]
        lines.append(
            f"<b>{name}</b>\n"
            f"  Capital: INR {s['capital']:,.2f}\n"
            f"  P&L: INR {s['capital'] - CAPITAL:+,.2f}\n"
            f"  Open Positions: {len(s['positions'])}"
        )
    lines.append("")
    lines.append(f"<b>Total Capital:</b> INR {total_capital:,.2f}")
    lines.append(f"<b>Total P&L:</b> INR {total_pnl:+,.2f}")
    lines.append(f"<b>Total Open:</b> {total_open}")

    notifier.send_message("\n".join(lines))


# --------------------------------------------------------------------------- #
# Main run
# --------------------------------------------------------------------------- #
def _read_trade_stats(days: int | None = None) -> dict:
    """paper_trades_log.csv-la irundhu real stats (trades/wins/win rate/P&L).

    days=7 na last 7 naal trades mattum (weekly report-ku).
    """
    stats = {
        name: {"trades": 0, "wins": 0, "pnl": 0.0}
        for name in ("Strategy B", "Strategy C")
    }
    path = Path(TRADES_FILE)
    if not path.exists():
        return stats

    cutoff = None
    if days is not None:
        cutoff = now_ist().date() - timedelta(days=days - 1)

    try:
        with open(path, "r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                name = (row.get("strategy") or "").strip()
                if name not in stats:
                    continue
                if cutoff is not None:
                    raw_day = (row.get("exit_time") or "")[:10]
                    try:
                        exit_day = datetime.fromisoformat(raw_day).date()
                    except ValueError:
                        continue
                    if exit_day < cutoff:
                        continue
                try:
                    pnl = float(row.get("pnl") or 0.0)
                except ValueError:
                    pnl = 0.0
                stats[name]["trades"] += 1
                stats[name]["pnl"] += pnl
                if pnl > 0:
                    stats[name]["wins"] += 1
    except OSError as exc:
        log.warning(f"Trade log read fail: {exc}")

    for values in stats.values():
        values["pnl"] = round(values["pnl"], 2)
    return stats


def run_once(notifier: TelegramNotifier, state: dict,
             last_scan_time: datetime, dry_run: bool = False) -> tuple:
    """Single scan: screen, check signals, manage positions, save state.
    Returns (last_scan_time, state).
    """
    started = time.time()
    log.info(f"=== RUNNING PAPER SCAN{' (DRY RUN)' if dry_run else ''} ===")

    # Step 1: Screen stocks
    universe = get_nifty_100_symbols()
    selected = screen_stocks(universe, max_selected=15)
    if not selected:
        log.error("No stocks selected by screener. Scan skip.")
        return last_scan_time, state
    log.info(f"Selected {len(selected)} stocks: {', '.join(selected)}")

    # Step 2: Load state
    state = load_positions()

    # Step 3: Run strategies
    state = run_strategy_b(state, notifier, selected, dry_run=dry_run)
    state = run_strategy_c(state, notifier, selected, dry_run=dry_run)

    # Step 3b: Morning "scan OK" message (oru naal-ku oru vaati)
    now = now_ist()
    today_str = now.date().isoformat()
    if (
        not dry_run
        and state.get("last_morning") != today_str
        and is_market_hours()
    ):
        open_b = len(state["Strategy B"]["positions"])
        open_c = len(state["Strategy C"]["positions"])
        regime = _regime_cache.get("nifty")
        regime_txt = "LONGS ON" if (regime and regime[1]) else "LONGS OFF"
        msg = (
            "<b>[MORNING] PAPER BOT SCAN OK</b>\n"
            f"<b>Date:</b> {today_str}\n"
            f"<b>Stocks screened:</b> {len(selected)}\n"
            f"<b>Open:</b> B {open_b} | C {open_c}\n"
            f"<b>NIFTY regime:</b> {regime_txt}\n"
            f"<b>Capital:</b> INR {state['Strategy B']['capital'] + state['Strategy C']['capital']:,.2f}"
        )
        if notifier.send_message(msg):
            state["last_morning"] = today_str
            log.info("Morning scan message sent")

    # Step 4: Daily summary (din-ku oru vaati mattum - 15:20 IST appuram)
    total_capital = sum(state[name]["capital"] for name in ("Strategy B", "Strategy C"))
    total_pnl = total_capital - 2 * CAPITAL
    trade_stats = _read_trade_stats()
    stats = {}
    for name in ("Strategy B", "Strategy C"):
        s = state[name]
        t = trade_stats[name]
        trades = t["trades"]
        wins = t["wins"]
        stats[name] = {
            "capital": s["capital"],
            "trades": trades,
            "wins": wins,
            "win_rate": round(100.0 * wins / trades, 1) if trades else 0.0,
            "pnl": round(s["capital"] - CAPITAL, 2),
            "max_dd": 0.0,
            "open_positions": len(s["positions"]),
        }
    stats["total_pnl"] = total_pnl

    summary_due = (
        not dry_run
        and state.get("last_summary") != today_str
        and (now.hour, now.minute) >= (15, 20)
    )
    if summary_due:
        if notifier.send_daily_summary(stats):
            state["last_summary"] = today_str
            log.info("Daily summary sent")

    # Step 4b: Weekly report (Friday 15:20 appuram, oru vaati)
    if (
        not dry_run
        and now.weekday() == 4
        and (now.hour, now.minute) >= (15, 20)
        and state.get("last_weekly") != today_str
    ):
        week = _read_trade_stats(days=7)
        week_total = round(week["Strategy B"]["pnl"] + week["Strategy C"]["pnl"], 2)
        lines = [
            "<b>[WEEKLY] PAPER TRADING REPORT (7 days)</b>",
            f"<b>Week ending:</b> {today_str}",
            "",
        ]
        for name in ("Strategy B", "Strategy C"):
            w = week[name]
            wr = round(100.0 * w["wins"] / w["trades"], 1) if w["trades"] else 0.0
            lines.append(
                f"<b>{name}</b>: {w['trades']} trades | "
                f"wins {w['wins']} ({wr}%) | P&L INR {w['pnl']:+,.2f}"
            )
        lines += [
            "",
            f"<b>Week P&L:</b> INR {week_total:+,.2f}",
            f"<b>Open positions:</b> "
            f"B {len(state['Strategy B']['positions'])} | "
            f"C {len(state['Strategy C']['positions'])}",
            f"<b>Total capital:</b> INR {total_capital:,.2f} "
            f"(P&L INR {total_pnl:+,.2f})",
        ]
        if notifier.send_message("\n".join(lines)):
            state["last_weekly"] = today_str
            log.info("Weekly report sent")

    # Step 5: Save state
    if not dry_run:
        save_positions(state)
        log.info("Positions saved to paper_positions.json")
    else:
        log.info("DRY RUN - positions file NOT saved")

    log.info(
        f"Total capital: INR {total_capital:,.2f} | Total P&L: INR {total_pnl:+,.2f} "
        f"| scan {time.time() - started:.1f}s"
    )
    log.info("=== SCAN COMPLETE ===")

    return now, state


SCAN_INTERVAL = 300.0   # 5 minutes
POLL_INTERVAL = 5.0     # Telegram poll (1s-la irundhu 5s - API/CPU load kammi)


def _poll_telegram(notifier: TelegramNotifier, state: dict,
                   last_scan_time: datetime) -> None:
    try:
        for cmd in notifier.poll_updates(timeout=0):
            handle_telegram_command(cmd["text"], notifier, state, last_scan_time)
    except Exception as exc:  # noqa: BLE001
        log.error(f"Telegram poll error: {exc}")


def run_loop(notifier: TelegramNotifier, state: dict,
             last_scan_time: datetime, dry_run: bool = False) -> None:
    """Continuous loop during market hours with Telegram polling."""
    log.info("=== STARTING PAPER BOT LOOP ===")
    next_scan = 0.0

    while True:
        if not is_market_hours():
            _poll_telegram(notifier, state, last_scan_time)
            wait_until_market_open()
            next_scan = 0.0
            continue

        now = time.monotonic()
        if next_scan == 0.0 or now >= next_scan:
            _poll_telegram(notifier, state, last_scan_time)
            started = time.monotonic()
            try:
                last_scan_time, state = run_once(
                    notifier, state, last_scan_time, dry_run=dry_run
                )
            except Exception as exc:  # noqa: BLE001
                log.exception(f"Scan error: {exc}")
            elapsed = time.monotonic() - started
            # Fixed cadence: scan time-ah kazhichu 5 nimisham
            next_scan = time.monotonic() + max(SCAN_INTERVAL - elapsed, 30.0)
        else:
            _poll_telegram(notifier, state, last_scan_time)

        time.sleep(POLL_INTERVAL)


def main() -> None:
    parser = argparse.ArgumentParser(description="Zerodha Algo Bot - Live Paper Trading")
    parser.add_argument("--once", action="store_true", help="Run a single scan and exit")
    parser.add_argument("--loop", action="store_true", help="Run continuously during market hours")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Scan + alerts mattum; positions file-ah change panna maattom",
    )
    args = parser.parse_args()

    # Single-instance PID lock (dry run-kum venum - data race thadukka)
    if not acquire_pid_lock():
        sys.exit(1)

    notifier = TelegramNotifier()
    state = load_positions()
    last_scan_time = None

    if args.once:
        run_once(notifier, state, last_scan_time, dry_run=args.dry_run)
    elif args.loop:
        run_loop(notifier, state, last_scan_time, dry_run=args.dry_run)
    else:
        parser.print_help()



if __name__ == "__main__":
    main()
