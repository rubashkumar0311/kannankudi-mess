"""
evaluation_store.py
-------------------
Persistent store for Bull / Bear / Judge agent evaluations.
Used by backtest.py and live_paper_bot.py to record why each setup was
taken, rejected, or held. dashboard.py reads this to show the decision panel.

File: evaluation_store.json  (one JSON object per line, newline-delimited JSON)
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Optional

EVALUATIONS_FILE = Path(__file__).resolve().parent / "evaluation_store.json"
MAX_EVALUATIONS = 200  # keep file small


def record_evaluation(
    symbol: str,
    signal_side: str,
    bull_score: float,
    bear_score: float,
    rr: float,
    decision: str,
    reasoning: str,
    timestamp: Optional[str] = None,
) -> None:
    """Append a Bull/Bear/Judge evaluation to the store."""
    record = {
        "symbol": symbol,
        "signal_side": signal_side,
        "bull_score": round(bull_score, 1),
        "bear_score": round(bear_score, 1),
        "rr": round(rr, 2),
        "decision": decision,
        "reasoning": reasoning,
        "timestamp": timestamp or datetime.now().isoformat(),
    }

    # Read existing
    records: list[dict] = []
    if EVALUATIONS_FILE.exists():
        try:
            with open(EVALUATIONS_FILE, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        records.append(json.loads(line))
        except Exception:
            records = []

    records.append(record)
    # Keep only the most recent MAX_EVALUATIONS
    records = records[-MAX_EVALUATIONS:]

    with open(EVALUATIONS_FILE, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r) + "\n")


def get_recent_evaluations(limit: int = 50) -> list[dict]:
    """Return the most recent evaluations (newest first)."""
    if not EVALUATIONS_FILE.exists():
        return []
    records: list[dict] = []
    try:
        with open(EVALUATIONS_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    records.append(json.loads(line))
    except Exception:
        return []
    records.reverse()
    return records[:limit]


def get_evaluations_for_symbol(symbol: str, limit: int = 20) -> list[dict]:
    """Return recent evaluations for a specific symbol."""
    all_evals = get_recent_evaluations(limit=200)
    return [e for e in all_evals if e.get("symbol") == symbol][:limit]


def clear_evaluations() -> None:
    """Clear the evaluation store."""
    if EVALUATIONS_FILE.exists():
        EVALUATIONS_FILE.unlink()
