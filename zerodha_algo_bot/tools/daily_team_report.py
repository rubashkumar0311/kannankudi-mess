"""
tools/daily_team_report.py
--------------------------
15:15 "team report" - bot, CEO decisions, P&L, risk usage.

Innaiku ellaa team-um enna pannichu nu oru file-la ezhudhum:
    logs/team_report_YYYY-MM-DD.md

Eppadi run panna:
    venv\\Scripts\\python.exe -X utf8 tools\\daily_team_report.py
    venv\\Scripts\\python.exe -X utf8 tools\\daily_team_report.py --send   (Telegram)

Telegram send default-a OFF - Rubash explicit-a kekkum podhu mattum --send.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import risk_guard  # noqa: E402
from trading_costs import round_trip_cost  # noqa: E402


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def read_trades(day: str) -> list[dict]:
    path = ROOT / "paper_trades_log.csv"
    if not path.exists():
        return []
    rows = []
    with path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if (row.get("exit_time") or "")[:10] == day:
                rows.append(row)
    return rows


def build_report() -> str:
    today = date.today().isoformat()
    state = read_json(ROOT / "paper_positions.json", {})
    policy = risk_guard.load_policy()
    trades = read_trades(today)

    lines = [f"# Team Report - {today}", ""]
    lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')} IST")
    lines.append("")

    # --- 1. Bot / system state ---
    pid = read_json(ROOT / "bot.pid", None)
    lines.append("## 1. Bot status")
    lines.append("")
    lines.append(f"- Mode: **{policy.get('mode')}** | Live money: "
                 f"**{'ON' if policy.get('live_money_enabled') else 'OFF'}**")
    lines.append(f"- Kill switch: **{'ON' if risk_guard.is_halted(policy) else 'OFF'}**")
    if (ROOT / "logs" / "bot.log").exists():
        tail = (ROOT / "logs" / "bot.log").read_text(encoding="utf-8",
                                                     errors="ignore").strip().splitlines()[-6:]
        lines.append("- Last log lines:")
        lines.append("```")
        lines.extend(tail)
        lines.append("```")
    lines.append("")

    # --- 2. Trades today ---
    lines.append("## 2. Innaiku trades")
    lines.append("")
    if not trades:
        lines.append("Innaiku completed trade illa (positions hold-la irukkalaam).")
    else:
        lines.append("| Strategy | Symbol | Entry | Exit | Qty | Hold | Net P&L | Reason |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for t in trades:
            lines.append(f"| {t.get('strategy')} | {t.get('symbol')} | {t.get('entry')} | "
                         f"{t.get('exit')} | {t.get('shares')} | {t.get('hold_days')}d | "
                         f"{t.get('pnl')} | {t.get('reason')} |")
        total = sum(float(t.get("pnl") or 0) for t in trades)
        lines.append("")
        lines.append(f"**Innaiku net: Rs.{total:+,.0f}**")
    lines.append("")

    # --- 3. Open positions + risk ---
    lines.append("## 3. Open positions & risk")
    lines.append("")
    total_open = 0
    total_risk = 0.0
    for strat in ("Strategy B", "Strategy C"):
        bucket = state.get(strat) or {}
        positions = bucket.get("positions") or []
        capital = float(bucket.get("capital") or 0.0)
        total_open += len(positions)
        lines.append(f"### {strat} - capital Rs.{capital:,.0f}, open {len(positions)}")
        if positions:
            lines.append("")
            lines.append("| Symbol | Entry | Stop | Qty | Risk (Rs.) | Hold |")
            lines.append("|---|---|---|---|---|---|")
            for p in positions:
                entry = float(p.get("entry") or 0)
                stop = float(p.get("trailing_stop") or p.get("initial_stop") or 0)
                qty = int(p.get("shares") or 0)
                risk = max((entry - stop) * qty, 0.0)
                total_risk += risk
                lines.append(f"| {p.get('symbol')} | {entry:.2f} | {stop:.2f} | {qty} | "
                             f"{risk:,.0f} | {p.get('hold_days', 0)}d |")
        else:
            lines.append("")
            lines.append("Position illa.")
        lines.append("")

    lines.append(f"**Total open positions: {total_open} | Total risk at stops: ~Rs.{total_risk:,.0f}**")
    lines.append("")

    # --- 4. CEO / guard decisions today ---
    lines.append("## 4. CEO & risk guard decisions")
    lines.append("")
    decisions_file = ROOT / "logs" / "ceo_decisions.jsonl"
    todays = []
    if decisions_file.exists():
        for line in decisions_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if str(entry.get("ts", "")).startswith(today):
                todays.append(entry)
    if todays:
        lines.append("| Time | Actor | Decision | Reason |")
        lines.append("|---|---|---|---|")
        for d in todays[-20:]:
            lines.append(f"| {d.get('ts', '')[11:16]} | {d.get('actor')} | "
                         f"{d.get('decision')} | {d.get('reason')} |")
    else:
        lines.append("Innaiku CEO/guard decision onnum illa (onnum block aagala).")
    lines.append("")

    # --- 5. Policy snapshot ---
    lines.append("## 5. Risk policy (active)")
    lines.append("")
    lines.append(f"- Max risk/trade: {policy.get('max_risk_per_trade_pct')}%")
    lines.append(f"- Max daily loss: {policy.get('max_daily_loss_pct')}% (per strategy)")
    lines.append(f"- Max open/strategy: {policy.get('max_open_positions_per_strategy')}")
    lines.append(f"- Max trades/day: {policy.get('max_trades_per_day')}")
    lines.append(f"- Allowed: {', '.join(policy.get('allowed_products', []))} / "
                 f"{', '.join(policy.get('allowed_sides', []))}")
    lines.append("")

    # --- 6. Tomorrow ---
    lines.append("## 6. Naalai plan")
    lines.append("")
    lines.append("- Regime filter + screener automatic-a run aagum (09:15).")
    lines.append("- Guard block irundha log-la `entry BLOCKED` nu varum.")
    lines.append("- Daily report 15:15-ku again generate pannalaam.")
    lines.append("")
    lines.append("---")
    lines.append("_Ithu paper trading report. Real money illa. Numbers costs-ku appuram._")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--send", action="store_true", help="Telegram-la anuppu (default: file mattum)")
    args = ap.parse_args()

    report = build_report()
    out = ROOT / "logs" / f"team_report_{date.today().isoformat()}.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(report, encoding="utf-8")
    print(report)
    print(f"\nSaved: {out}")

    if args.send:
        try:
            from telegram_notifier import TelegramNotifier

            notifier = TelegramNotifier()
            ok = notifier.send_message(report[:3500])
            print(f"Telegram send: {'OK' if ok else 'FAIL'}")
        except Exception as exc:  # noqa: BLE001
            print(f"Telegram fail: {exc}")


if __name__ == "__main__":
    main()
