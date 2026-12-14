"""Self-test for the paper bot fixes (P&L, hold-days, stale data, cooldown).

Run:  venv\\Scripts\\python.exe tools\\selftest_paper_bot.py
"""

from __future__ import annotations

import os
import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Test logs real bot.log-ah thoda koodadhu
os.environ["BOT_NO_FILE_LOG"] = "1"

import live_paper_bot as bot  # noqa: E402
import trading_costs as tc  # noqa: E402

# Test trade log real file-ah thoda koodadhu
TEST_TRADES = str(Path(__file__).resolve().parent / "_selftest_trades.csv")
bot.TRADES_FILE = TEST_TRADES
if os.path.exists(TEST_TRADES):
    os.remove(TEST_TRADES)

PASS = 0
FAIL = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"[PASS] {name}")
    else:
        FAIL += 1
        print(f"[FAIL] {name} {detail}")


def bars(rows: list[dict], tz: bool = True) -> pd.DataFrame:
    index = pd.DatetimeIndex([r["time"] for r in rows], tz=bot.TZ if tz else None)
    df = pd.DataFrame(rows, index=index)
    df.index.name = "Datetime"
    return df


def daily_frame(last_date, prev_close=100.0, entry_close=101.0, low=99.0) -> pd.DataFrame:
    today = pd.Timestamp(last_date, tz=bot.TZ)
    rows = []
    # 28 filler days so len(df) >= 25 passes the guard
    for offset in range(29, 1, -1):
        day = today - pd.Timedelta(days=offset)
        rows.append({
            "time": day, "Open": 95.0, "High": 96.0, "Low": 94.0, "Close": 95.0,
            "Volume": 800.0, "ema200": 90.0, "rsi": 50.0, "atr": 2.0, "vol_ma20": 800.0,
            "high_20": 100.0, "high_20_prev": 99.0, "low_10": 95.0, "date": day.date(),
        })
    prev = today - pd.Timedelta(days=1)
    rows.append({
        "time": prev, "Open": 95.0, "High": 101.0, "Low": 94.0, "Close": prev_close,
        "Volume": 1000.0, "ema200": 90.0, "rsi": 60.0, "atr": 2.0, "vol_ma20": 800.0,
        "high_20": 100.0, "high_20_prev": 99.0, "low_10": 95.0, "date": prev.date(),
    })
    rows.append({
        "time": today, "Open": 100.0, "High": 106.0, "Low": low, "Close": entry_close,
        "Volume": 1200.0, "ema200": 90.0, "rsi": 62.0, "atr": 2.0, "vol_ma20": 900.0,
        "high_20": 106.0, "high_20_prev": 99.0, "low_10": 95.0, "date": today.date(),
    })
    return bars(rows)


def hourly_frame(last_time) -> pd.DataFrame:
    last = pd.Timestamp(last_time, tz=bot.TZ)
    rows = []
    for offset in range(29, 1, -1):
        stamp = last - pd.Timedelta(hours=offset)
        rows.append({
            "time": stamp, "Open": 100.0, "High": 101.0, "Low": 96.0, "Close": 100.0,
            "Volume": 1000.0, "ema200": 90.0, "rsi": 55.0, "atr": 2.0, "date": stamp.date(),
        })
    prev = last - pd.Timedelta(hours=1)
    rows.append({
        "time": prev, "Open": 100.0, "High": 101.0, "Low": 96.0, "Close": 97.0,
        "Volume": 1000.0, "ema200": 90.0, "rsi": 30.0, "atr": 2.0, "date": prev.date(),
    })
    rows.append({
        "time": last, "Open": 97.0, "High": 99.0, "Low": 96.5, "Close": 98.0,
        "Volume": 1200.0, "ema200": 90.0, "rsi": 34.0, "atr": 2.0, "date": last.date(),
    })
    return bars(rows)


class DummyNotifier:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def send_trade_alert(self, *args, **kwargs) -> bool:
        self.messages.append("trade")
        return True

    def send_message(self, text: str) -> bool:
        self.messages.append(text)
        return True

    def send_daily_summary(self, stats: dict) -> bool:
        return True

    def poll_updates(self, timeout: int = 0):
        return []


notifier = DummyNotifier()
today = bot.now_ist().date()

# --- 1. capital persists after a stop-out (old bug: reset to 10,000) ---------
state = {
    "Strategy B": {
        "capital": 10_000.0,
        "positions": [{
            "symbol": "TEST.NS", "side": "LONG", "entry": 100.0, "cost": 1000.0,
            "initial_stop": 99.0, "trailing_stop": 99.0, "target": None, "shares": 10,
            "risk_per_share": 5.0, "entry_time": "x", "hold_days": 1,
            "last_date": str(today - timedelta(days=1)),
        }],
    },
    "Strategy C": {"capital": 10_000.0, "positions": []},
    "cooldown": {},
}

bot.fetch_1d = lambda symbol: daily_frame(today, low=98.0)  # low <= stop 99 -> STOP
bot.fetch_1h = lambda symbol: hourly_frame(bot.now_ist())
bot.market_regime_ok = lambda: True

state = bot.run_strategy_b(state, notifier, ["TEST.NS"], dry_run=False)
capital_after = state["Strategy B"]["capital"]
check(
    "P&L capital persists after stop-out",
    abs(capital_after - (10_000.0 + tc.net_pnl(100.0, 99.0, 10))) < 0.05,
    f"capital={capital_after}",
)
check("position closed", state["Strategy B"]["positions"] == [])
check("cooldown set after stop", "Strategy B:TEST.NS" in state.get("cooldown", {}))

# --- 2. hold_days increments once per new date only -------------------------
state = {
    "Strategy B": {
        "capital": 10_000.0,
        "positions": [{
            "symbol": "HOLD.NS", "side": "LONG", "entry": 100.0, "cost": 1000.0,
            "initial_stop": 80.0, "trailing_stop": 80.0, "target": None, "shares": 10,
            "risk_per_share": 5.0, "entry_time": "x", "hold_days": 0,
            "last_date": str(today),
        }],
    },
    "Strategy C": {"capital": 10_000.0, "positions": []},
    "cooldown": {},
}
bot.fetch_1d = lambda symbol: daily_frame(today, low=99.0)  # no stop
state = bot.run_strategy_b(state, notifier, ["HOLD.NS"], dry_run=False)
hold_days = state["Strategy B"]["positions"][0]["hold_days"]
check("same-day scan does not increment hold_days", hold_days == 0, f"hold_days={hold_days}")

state["Strategy B"]["positions"][0]["last_date"] = str(today - timedelta(days=1))
state = bot.run_strategy_b(state, notifier, ["HOLD.NS"], dry_run=False)
hold_days = state["Strategy B"]["positions"][0]["hold_days"]
check("new day increments hold_days once", hold_days == 1, f"hold_days={hold_days}")
state = bot.run_strategy_b(state, notifier, ["HOLD.NS"], dry_run=False)
hold_days = state["Strategy B"]["positions"][0]["hold_days"]
check("second scan same day does not increment", hold_days == 1, f"hold_days={hold_days}")

# --- 3. stale data blocks new entries ---------------------------------------
state = {
    "Strategy B": {"capital": 10_000.0, "positions": []},
    "Strategy C": {"capital": 10_000.0, "positions": []},
    "cooldown": {},
}
stale_day = today - timedelta(days=5)
bot.fetch_1d = lambda symbol: daily_frame(stale_day)
bot.fetch_1h = lambda symbol: hourly_frame(stale_day)
state = bot.run_strategy_b(state, notifier, ["STALE.NS"], dry_run=False)
state = bot.run_strategy_c(state, notifier, ["STALE.NS"], dry_run=False)
check("stale data creates no positions", len(state["Strategy B"]["positions"]) == 0)
check("stale 1h data creates no positions", len(state["Strategy C"]["positions"]) == 0)

# --- 4. fresh breakout creates exactly one position -------------------------
state = {
    "Strategy B": {"capital": 10_000.0, "positions": []},
    "Strategy C": {"capital": 10_000.0, "positions": []},
    "cooldown": {},
}
bot.fetch_1d = lambda symbol: daily_frame(today, prev_close=105.0, low=99.0)
state = bot.run_strategy_b(state, notifier, ["BUY.NS"], dry_run=False)
positions = state["Strategy B"]["positions"]
check("fresh breakout opens 1 position", len(positions) == 1, f"n={len(positions)}")
if positions:
    pos = positions[0]
    check("entry uses current price", pos["entry"] == 101.0, f"entry={pos['entry']}")
    check("last_date stored as string", isinstance(pos["last_date"], str))
    check("shares >= 1", pos["shares"] >= 1)

# --- 5. cooldown blocks re-entry -------------------------------------------
state["cooldown"]["Strategy B:BUY.NS"] = today.isoformat()
before = len(state["Strategy B"]["positions"])
state = bot.run_strategy_b(state, notifier, ["BUY.NS"], dry_run=False)
check("cooldown blocks same symbol", len(state["Strategy B"]["positions"]) == before)

# --- 6. market hours / next open sanity -------------------------------------
now = bot.now_ist()
next_open = bot.next_market_open()
check("next market open is a weekday", next_open.weekday() < 5, str(next_open))
check("next market open is in the future", next_open > now, str(next_open))
# Wall-clock dependant check-a maathinom: market open samayathula run pannaalum
# fail aagaadhu. Real clock-oda logic match aagudha nu paakrom.
_expect_open = (
    now.weekday() < 5
    and (now.hour, now.minute) >= (9, 15)
    and (now.hour, now.minute) <= (15, 30)
)
check(
    "market hours matches real clock",
    bot.is_market_hours() is _expect_open,
    f"now={now:%a %H:%M} expect={_expect_open}",
)

# --- 7. Monday open/close time boundaries (fake clock) ---------------------
_real_now = bot.now_ist

bot.now_ist = lambda: pd.Timestamp("2026-12-14 09:15:00", tz=bot.TZ).to_pydatetime()
check("Monday 09:15 is market hours", bot.is_market_hours() is True)
bot.now_ist = lambda: pd.Timestamp("2026-12-14 09:16:00", tz=bot.TZ).to_pydatetime()
check("Monday 09:16 is market hours", bot.is_market_hours() is True)
bot.now_ist = lambda: pd.Timestamp("2026-12-14 15:30:00", tz=bot.TZ).to_pydatetime()
check("Monday 15:30 still open", bot.is_market_hours() is True)
bot.now_ist = lambda: pd.Timestamp("2026-12-14 15:31:00", tz=bot.TZ).to_pydatetime()
check("Monday 15:31 closed", bot.is_market_hours() is False)
bot.now_ist = lambda: pd.Timestamp("2026-12-13 10:00:00", tz=bot.TZ).to_pydatetime()
check("Sunday 10:00 closed", bot.is_market_hours() is False)
bot.now_ist = lambda: pd.Timestamp("2026-12-14 08:59:00", tz=bot.TZ).to_pydatetime()
nxt = bot.next_market_open()
check(
    "next open from 08:59 is Monday 09:15",
    (nxt.date().isoformat(), nxt.hour, nxt.minute) == ("2026-12-14", 9, 15),
    str(nxt),
)
bot.now_ist = _real_now

# --- 10. realistic cost model (trading_costs.py) ----------------------------
check("buy charges include STT + stamp", 1.15 < tc.buy_charges(1000.0) < 1.30,
      str(round(tc.buy_charges(1000.0), 3)))
check("sell charges include DP flat fee", tc.sell_charges(1000.0) > 16.0,
      str(round(tc.sell_charges(1000.0), 2)))
flat = tc.net_pnl(200.0, 200.0, 25)
check("no-move trade loses only costs", -35.0 < flat < -15.0, str(flat))
check("winner still positive after costs", tc.net_pnl(100.0, 110.0, 10) > 60.0,
      str(tc.net_pnl(100.0, 110.0, 10)))
check("net pnl always less than gross",
      tc.net_pnl(100.0, 110.0, 10) < 100.0)
check("bot P&L ippo cost model use aagudhu",
      bot.net_pnl is tc.net_pnl)

print(f"\nRESULT: {PASS} passed, {FAIL} failed")
if os.path.exists(TEST_TRADES):
    os.remove(TEST_TRADES)
sys.exit(0 if FAIL == 0 else 1)
