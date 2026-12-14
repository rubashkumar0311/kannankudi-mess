"""
market_calendar.py
------------------
NSE trading calendar - single source of truth (bot + CEO agent).

Munnadi `NSE_HOLIDAYS = set()` (empty) irundhuchu, adhanaala holiday-naalum
bot scan pannum (waste + stale data risk). Ithu adha fix pannum.

Important:
    - Ithu **known** holidays mattum. NSE official list year start-la confirm
      pannanum (Dec-la next year list release aagum).
    - Bot-la irukkura stale-data check thaan final safety net: holiday-naalum
      today candle illa -> entry skip. Ithu extra layer.
"""

from __future__ import annotations

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

# YYYY-MM-DD - NSE equity segment full-day holidays (known/confirmed ones).
HOLIDAYS: set[str] = {
    # --- 2026 (remaining year) ---
    "2026-12-25",  # Christmas
    # --- 2027 (early, confirmed dates; list-ah year start-la verify pannunga) ---
    "2027-01-26",  # Republic Day
    "2027-03-22",  # Holi (tentative - verify)
    "2027-04-14",  # Dr. Ambedkar Jayanti
    "2027-05-01",  # Maharashtra Day
    "2027-10-02",  # Gandhi Jayanti
    "2027-12-25",  # Christmas
}

MARKET_OPEN = time(9, 15)
MARKET_CLOSE = time(15, 30)


def is_holiday(day: date) -> bool:
    return day.strftime("%Y-%m-%d") in HOLIDAYS


def is_trading_day(day: date) -> bool:
    return day.weekday() < 5 and not is_holiday(day)


def now_ist() -> datetime:
    return datetime.now(IST)


def is_market_open(moment: datetime | None = None) -> bool:
    """Market open-a irukka? (time zone aware, holiday + weekend check)."""
    moment = moment or now_ist()
    if not is_trading_day(moment.date()):
        return False
    return MARKET_OPEN <= moment.time() <= MARKET_CLOSE


def next_market_open(moment: datetime | None = None) -> datetime:
    """Aduthu market open aagura time (IST). Wait loop-ku use aagum."""
    moment = moment or now_ist()
    day = moment.date()
    for offset in range(0, 15):
        candidate = day.fromordinal(day.toordinal() + offset)
        if not is_trading_day(candidate):
            continue
        opening = datetime.combine(candidate, MARKET_OPEN, tzinfo=IST)
        if opening > moment:
            return opening
    return moment  # fallback (never hit)


if __name__ == "__main__":
    now = now_ist()
    print(f"Now (IST)      : {now:%Y-%m-%d %H:%M}")
    print(f"Trading day    : {is_trading_day(now.date())}")
    print(f"Market open    : {is_market_open(now)}")
    print(f"Next open      : {next_market_open(now):%Y-%m-%d %H:%M}")
    print(f"Holidays known : {len(HOLIDAYS)}")
