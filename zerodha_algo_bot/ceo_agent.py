"""
ceo_agent.py
------------
Trading Desk **CEO** - paper-mode authority layer.

Yen ithu venum:
    Rubash-ku trading theriyadhu. Ovvoru chinna decision-um avar permission
    kekka koodadhu - appo time waste, trade miss. Adhanaala policy-la irukkura
    limits-ku ulla automatic-a approve pannum oru "CEO" layer venum.
    Limit veliya edhuvum vandha mattum Rubash-ku escalate pannum.

Ithu document mattum illa - **code-la enforce** aagum:
    - Entries -> risk_guard.entry_block_reason() (hard limits)
    - Live money -> can_trade_live() (default OFF, Rubash only)
    - Every decision -> logs/ceo_decisions.jsonl (append-only audit)
    - Exceptions -> logs/ceo_escalations.jsonl (Rubash kitta)

CEO authority (paper only):
    L1 OPERATE : paper entries approve/deny, kill switch on/off (paper),
                  reports generate, universe whitelist-ku ulla irundha OK.
    L2 PROTECT : trading halt panna, halt remove panna (paper), anomaly flag.
    L3 CAPITAL : **Rubash only** - live money, capital ceiling.
    L4 POLICY  : **Rubash only** - risk_policy.json, strategy rules.

Commands:
    python ceo_agent.py status
    python ceo_agent.py morning        (09:00 - pre-market brief)
    python ceo_agent.py midday         (11:30 - risk/monitor check)
    python ceo_agent.py close          (15:10 - full team report)
    python ceo_agent.py close --send   (Telegram - default OFF)
    python ceo_agent.py charter        (CEO_CHARTER.md print)
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import risk_guard  # noqa: E402
import market_calendar as cal  # noqa: E402

DECISIONS_FILE = ROOT / "logs" / "ceo_decisions.jsonl"
ESCALATIONS_FILE = ROOT / "logs" / "ceo_escalations.jsonl"
STATE_FILE = ROOT / "paper_positions.json"
TRADES_FILE = ROOT / "paper_trades_log.csv"
LOG_FILE = ROOT / "logs" / "bot.log"
PID_FILE = ROOT / "bot.pid"


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def decide(kind: str, reason: str, evidence: dict | None = None) -> None:
    risk_guard.log_decision("ceo", kind, reason, evidence or {},
                            limits=risk_guard.load_policy())


def escalate(kind: str, message: str, evidence: dict | None = None,
             notify: bool = False) -> None:
    """Rubash kitta mattum - limit veliya vandha. Default file only."""
    ESCALATIONS_FILE.parent.mkdir(exist_ok=True)
    entry = {
        "ts": datetime.now(cal.IST).isoformat(timespec="seconds"),
        "kind": kind,
        "message": message,
        "evidence": evidence or {},
        "resolved": False,
    }
    try:
        with ESCALATIONS_FILE.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass
    decide(f"ESCALATE_{kind}", message, evidence)
    print(f"[ESCALATION] {kind}: {message}")
    if notify:
        try:
            from telegram_notifier import TelegramNotifier

            TelegramNotifier().send_message(f"CEO ESCALATION\n{kind}\n{message}")
        except Exception as exc:  # noqa: BLE001
            print(f"Telegram fail: {exc}")


def find_bot_pids() -> list[int]:
    try:
        import psutil

        pids = []
        for proc in psutil.process_iter(["pid", "cmdline"]):
            cmd = proc.info.get("cmdline") or []
            # Exact filename match - "live_paper_bot.py" text vera process-la
            # (e.g. -c script) irundha false positive aagakoodadhu.
            if any(Path(str(part)).name.lower() == "live_paper_bot.py" for part in cmd):
                pids.append(proc.info["pid"])
        return pids
    except Exception:  # noqa: BLE001
        return []


def log_tail(lines: int = 3) -> str:
    try:
        content = LOG_FILE.read_text(encoding="utf-8", errors="ignore").strip().splitlines()
        return "\n".join(content[-lines:])
    except OSError:
        return "(bot.log illa)"


def trades_for(day: date) -> list[dict]:
    if not TRADES_FILE.exists():
        return []
    rows = []
    try:
        with TRADES_FILE.open("r", encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                if (row.get("exit_time") or "")[:10] == day.isoformat():
                    rows.append(row)
    except OSError:
        return []
    return rows


def daily_pnl(strategy: str, day: date) -> float:
    total = 0.0
    for row in trades_for(day):
        if row.get("strategy") != strategy:
            continue
        try:
            total += float(row.get("pnl") or 0.0)
        except ValueError:
            continue
    return total


def open_risk() -> tuple[int, float]:
    """(open positions, total risk at stops in rupees)."""
    state = read_json(STATE_FILE, {})
    count = 0
    risk = 0.0
    for bucket in state.values():
        if not isinstance(bucket, dict):
            continue
        for pos in bucket.get("positions") or []:
            count += 1
            entry = float(pos.get("entry") or 0.0)
            stop = float(pos.get("trailing_stop") or pos.get("initial_stop") or 0.0)
            qty = int(pos.get("shares") or 0)
            risk += max((entry - stop) * qty, 0.0)
    return count, risk


def losing_streak() -> int:
    """Aduthu aduthu loss aana naatkal (latest first)."""
    if not TRADES_FILE.exists():
        return 0
    per_day: dict[str, float] = {}
    try:
        with TRADES_FILE.open("r", encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                day = (row.get("exit_time") or "")[:10]
                if not day:
                    continue
                try:
                    per_day[day] = per_day.get(day, 0.0) + float(row.get("pnl") or 0.0)
                except ValueError:
                    continue
    except OSError:
        return 0
    streak = 0
    for day in sorted(per_day, reverse=True):
        if per_day[day] < 0:
            streak += 1
        else:
            break
    return streak


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #
def status() -> None:
    policy = risk_guard.load_policy()
    pids = find_bot_pids()
    count, risk = open_risk()
    today = date.today()
    print("=" * 58)
    print(f"  CEO STATUS  -  {datetime.now(cal.IST):%Y-%m-%d %H:%M} IST")
    print("=" * 58)
    print(f"Mode            : {policy.get('mode')} | live money: "
          f"{'ON' if policy.get('live_money_enabled') else 'OFF'}")
    print(f"Kill switch     : {'ON' if risk_guard.is_halted(policy) else 'OFF'}")
    print(f"Market open now : {cal.is_market_open()}")
    print(f"Bot             : {'RUNNING ' + str(pids) if pids else 'DOWN'}")
    print(f"Open positions  : {count} | risk at stops: Rs.{risk:,.0f}")
    for strat in ("Strategy B", "Strategy C"):
        print(f"{strat:12s}  : today {daily_pnl(strat, today):+,.0f}")
    print(f"Losing streak   : {losing_streak()} day(s)")
    print(f"Last log        : {log_tail(1)}")
    print("=" * 58)


def morning() -> None:
    policy = risk_guard.load_policy()
    pids = find_bot_pids()
    today = date.today()
    print(f"\n=== CEO MORNING BRIEF - {today} ===")
    print(f"Trading day : {cal.is_trading_day(today)}")
    print(f"Bot         : {'RUNNING ' + str(pids) if pids else 'DOWN'}")
    print(f"Kill switch : {'ON' if risk_guard.is_halted(policy) else 'OFF'}")
    print(f"Mode        : {policy.get('mode')} (live money "
          f"{'ON' if policy.get('live_money_enabled') else 'OFF'})")

    if not cal.is_trading_day(today):
        print("Holiday/weekend - naan scan panna solla matten.")
        decide("MORNING_NO_TRADE", "holiday/weekend", {"date": str(today)})
        return

    if not pids:
        escalate("BOT_DOWN_PREMARKET",
                 "Market open-ku munnadi bot run aagala. Watchdog check pannunga.",
                 {"date": str(today)})
    count, risk = open_risk()
    print(f"Carry positions: {count} | risk at stops: Rs.{risk:,.0f}")
    if risk > 2 * 150 * 5:
        escalate("OPEN_RISK_HIGH",
                 f"Open risk Rs.{risk:,.0f} - normal limit mela.",
                 {"open_risk": risk, "positions": count})

    print("Plan: 09:15 screener + regime check bot automatic-a pannum.")
    print("      Naan 11:30-ku midday check, 15:10-ku full team report tharen.")
    decide("MORNING_BRIEF", "pre-market checks done",
           {"bot_alive": bool(pids), "open_positions": count, "open_risk": risk})


def midday(notify: bool = False) -> None:
    policy = risk_guard.load_policy()
    today = date.today()
    print(f"\n=== CEO MIDDAY CHECK - {datetime.now(cal.IST):%H:%M} ===")
    if not cal.is_market_open():
        print("Market closed - midday check skip.")
        return

    pids = find_bot_pids()
    if not pids:
        escalate("BOT_DOWN_MARKET_HOURS",
                 "Market hours-la bot down. Trades miss aagum - udane restart venum.",
                 notify=notify)
        return

    count, risk = open_risk()
    for strat in ("Strategy B", "Strategy C"):
        pnl = daily_pnl(strat, today)
        capital = 10_000.0
        loss_pct = abs(pnl) / capital * 100 if pnl < 0 else 0.0
        print(f"{strat:12s}: today {pnl:+,.0f} ({loss_pct:.1f}% of capital)")
        if loss_pct >= 4.0:
            escalate("DAILY_LOSS_NEAR_LIMIT",
                     f"{strat} today {pnl:+,.0f} ({loss_pct:.1f}%) - 6% limit "
                     f"close aagudhu. New entries block aagum.",
                     {"strategy": strat, "pnl": pnl}, notify=notify)

    print(f"Open {count} positions | risk at stops Rs.{risk:,.0f}")
    if losing_streak() >= 3:
        escalate("LOSING_STREAK",
                 f"{losing_streak()} naal thodarchiya loss. Strategy review venum "
                 f"(market hours-ku appuram).", notify=notify)
    decide("MIDDAY_OK", "midday checks done",
           {"open_positions": count, "open_risk": risk})


def close(notify: bool = False) -> None:
    import tools.daily_team_report as report_mod  # noqa: E402

    text = report_mod.build_report()
    out = ROOT / "logs" / f"team_report_{date.today().isoformat()}.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(text)
    print(f"\nSaved: {out}")

    today = date.today()
    net = sum(daily_pnl(s, today) for s in ("Strategy B", "Strategy C"))
    count, risk = open_risk()
    print(f"\n=== CEO CLOSE VERDICT - {today} ===")
    print(f"Realised today: Rs.{net:+,.0f} | open {count} | risk at stops Rs.{risk:,.0f}")

    if net <= -1_200:
        escalate("DAILY_LOSS_LIMIT_HIT",
                 f"Innaiku realised Rs.{net:+,.0f} (-6% limit). Paper mode-la "
                 f"halt automatic-a apply aagum.", {"net": net}, notify=notify)
    elif losing_streak() >= 3:
        escalate("LOSING_STREAK",
                 f"{losing_streak()} naal thodarchiya loss - strategy review venum.",
                 notify=notify)
    decide("CLOSE_REVIEW", f"day closed net {net:+.0f}",
           {"net": net, "open_positions": count, "open_risk": risk})

    if notify:
        try:
            from telegram_notifier import TelegramNotifier

            TelegramNotifier().send_message(text[:3500])
            print("Telegram send: OK")
        except Exception as exc:  # noqa: BLE001
            print(f"Telegram fail: {exc}")


def charter() -> None:
    path = ROOT / "CEO_CHARTER.md"
    if path.exists():
        print(path.read_text(encoding="utf-8"))
    else:
        print("CEO_CHARTER.md illa.")


def main() -> None:
    ap = argparse.ArgumentParser(description="Trading Desk CEO (paper authority)")
    ap.add_argument("command", nargs="?", default="status",
                    choices=["status", "morning", "midday", "close", "charter"])
    ap.add_argument("--send", action="store_true",
                    help="Telegram-la anuppu (default OFF - Rubash approval venum)")
    args = ap.parse_args()

    if args.command == "status":
        status()
    elif args.command == "morning":
        morning()
    elif args.command == "midday":
        midday(notify=args.send)
    elif args.command == "close":
        close(notify=args.send)
    else:
        charter()


if __name__ == "__main__":
    main()
