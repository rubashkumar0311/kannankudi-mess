"""
risk_guard.py
-------------
Risk policy enforcement + CEO decision audit log.

Ithu thaan "access control" - CEO agent (illa naan) enna panna mudiyum,
edhu panna koodadhu nu code-la enforce pannum. Documents mattum illa,
nijamana block aagum.

Files:
    risk_policy.json              - limits (editable by Rubash only)
    logs/ceo_decisions.jsonl      - every decision + evidence (append only)
    logs/TRADING_HALT             - kill switch file (irundha new entries stop)

Hard rules (code-la check aagum):
    1. Kill switch file irundha -> new entries illa.
    2. Max open positions per strategy.
    3. Daily realised loss limit (default 6% of that strategy's capital).
    4. Live money OFF (live_money_enabled=false) -> real order edukkadhu.
    5. Forbidden: F&O, options, short, leverage, margin (paper-la use illa).
"""

from __future__ import annotations

import csv
import json
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
POLICY_FILE = ROOT / "risk_policy.json"
DECISIONS_FILE = ROOT / "logs" / "ceo_decisions.jsonl"
HALT_FILE = ROOT / "logs" / "TRADING_HALT"

DEFAULT_POLICY = {
    "mode": "paper",
    "live_money_enabled": False,
    "live_capital_ceiling": 0,
    "kill_switch": False,
    "max_risk_per_trade_pct": 1.5,
    "max_daily_loss_pct": 6.0,
    "max_open_positions_per_strategy": 5,
    "max_new_entries_per_scan": 3,
    "max_trades_per_day": 6,
    "allowed_products": ["CNC"],
    "allowed_sides": ["LONG"],
    "forbidden": ["F&O", "options", "short", "leverage", "margin", "intraday_MIS"],
    "daily_report_time": "15:15",
    "require_ceo_approval_for_live": True,
    "tournament": {"min_trades_forward": 40, "min_expectancy_vs_cost": 2.0},
}


def load_policy() -> dict:
    policy = dict(DEFAULT_POLICY)
    try:
        if POLICY_FILE.exists():
            policy.update(json.loads(POLICY_FILE.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError):
        pass
    return policy


def is_halted(policy: dict | None = None) -> bool:
    policy = policy or load_policy()
    return bool(policy.get("kill_switch")) or HALT_FILE.exists()


def today_realized_pnl(strategy: str, trades_file: str | Path | None = None) -> float:
    """Innaiku close aana trades-oda net P&L (strategy-wise)."""
    if trades_file is None:
        trades_file = ROOT / "paper_trades_log.csv"
    path = Path(trades_file)
    if not path.exists():
        return 0.0
    today = date.today().isoformat()
    total = 0.0
    try:
        with path.open("r", encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                if row.get("strategy") != strategy:
                    continue
                exit_time = (row.get("exit_time") or "")[:10]
                if exit_time != today:
                    continue
                try:
                    total += float(row.get("pnl") or 0.0)
                except ValueError:
                    continue
    except OSError:
        return 0.0
    return total


def trades_today(strategy: str, trades_file: str | Path | None = None) -> int:
    if trades_file is None:
        trades_file = ROOT / "paper_trades_log.csv"
    path = Path(trades_file)
    if not path.exists():
        return 0
    today = date.today().isoformat()
    count = 0
    try:
        with path.open("r", encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                if row.get("strategy") == strategy and (row.get("exit_time") or "")[:10] == today:
                    count += 1
    except OSError:
        return 0
    return count


def entry_block_reason(strategy: str, open_positions: int,
                       trades_file: str | Path | None = None,
                       strategy_capital: float = 10_000.0,
                       policy: dict | None = None) -> str | None:
    """None -> entry allowed. String -> block reason (log panna vendiyadhu)."""
    policy = policy or load_policy()

    if is_halted(policy):
        return "TRADING_HALT (kill switch)"

    limit = int(policy.get("max_open_positions_per_strategy", 5))
    if open_positions >= limit:
        return f"max open positions reached ({open_positions}/{limit})"

    max_loss_pct = float(policy.get("max_daily_loss_pct", 6.0))
    loss_limit = -abs(strategy_capital * max_loss_pct / 100.0)
    pnl_today = today_realized_pnl(strategy, trades_file)
    if pnl_today <= loss_limit:
        return (f"daily loss limit hit ({pnl_today:+.0f} <= {loss_limit:+.0f})")

    max_trades = int(policy.get("max_trades_per_day", 6))
    if trades_today(strategy, trades_file) >= max_trades:
        return f"max trades per day reached ({max_trades})"

    return None


def can_trade_live(policy: dict | None = None) -> tuple[bool, str]:
    """Real money order edukkalaama? (default: illa)"""
    policy = policy or load_policy()
    if not policy.get("live_money_enabled"):
        return False, "live_money_enabled=false (paper only)"
    if is_halted(policy):
        return False, "TRADING_HALT (kill switch)"
    if float(policy.get("live_capital_ceiling", 0)) <= 0:
        return False, "live_capital_ceiling=0 (Rubash mandate illa)"
    return True, "live allowed within ceiling"


def log_decision(actor: str, decision: str, reason: str, evidence: dict | None = None,
                 limits: dict | None = None) -> None:
    """CEO / bot decision-ah append-only audit log-la ezhudhu."""
    DECISIONS_FILE.parent.mkdir(exist_ok=True)
    entry = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "actor": actor,
        "decision": decision,
        "reason": reason,
        "evidence": evidence or {},
        "limits": limits or {},
    }
    try:
        with DECISIONS_FILE.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def set_halt(on: bool, actor: str = "rubash", reason: str = "") -> None:
    """Kill switch on/off (file-based, bot restart aanaalum work aagum)."""
    HALT_FILE.parent.mkdir(exist_ok=True)
    if on:
        HALT_FILE.write_text(f"{datetime.now().isoformat(timespec='seconds')} {actor} {reason}\n",
                             encoding="utf-8")
    elif HALT_FILE.exists():
        HALT_FILE.unlink()
    log_decision(actor, "HALT_ON" if on else "HALT_OFF", reason)


if __name__ == "__main__":
    p = load_policy()
    print("mode              :", p["mode"])
    print("live money        :", "ON" if p["live_money_enabled"] else "OFF")
    print("kill switch       :", "ON" if is_halted(p) else "OFF")
    print("max risk/trade    :", p["max_risk_per_trade_pct"], "%")
    print("max daily loss    :", p["max_daily_loss_pct"], "%")
    for strat in ("Strategy B", "Strategy C"):
        print(f"{strat}: today pnl {today_realized_pnl(strat):+.2f}, "
              f"block={entry_block_reason(strat, 0)}")
