"""
judge_agent.py
--------------
Judge Agent: combines Bull and Bear agent outputs into a final CNC delivery
LONG-trade decision on 1-hour data.

LONG-ONLY: Zerodha CNC delivery does not allow overnight shorting.
SELL decisions are not issued — Judge returns HOLD for any SHORT signal.

Enforced rules for LONG:
    1. Risk-Reward >= 2.5:0    (minimum acceptable R:R)
    2. bull_score >= 6         (required for BUY)
    3. bear_risk_score <= 5    (required for BUY)
    4. Max loss per trade      <= Rs. 300

Returns:
    decision (BUY / HOLD)  — SELL is never returned (LONG-only)
    reasoning (human-readable string)
    supporting scores
"""

from __future__ import annotations

MAX_LOSS_PER_TRADE = 300.0   # Rs. max loss allowed on any single trade
MIN_RR = 2.5                 # minimum 2.5:1 risk-reward


def judge(bull_result: dict, bear_result: dict,
          signal_side: str,
          min_bull_long: int = 6, max_bear_long: int = 5) -> dict:
    """
    Combine Bull and Bear agent outputs into a final LONG-only decision.

    Parameters
    ----------
    bull_result : dict
        Output from bull_agent.analyze_bull.
    bear_result : dict
        Output from bear_agent.analyze_bear.
    signal_side : str
        "LONG" or "SHORT" - SHORT is always HOLD (CNC delivery constraint).
    min_bull_long : int
        Minimum bull_score required for a BUY.
    max_bear_long : int
        Maximum bear_risk_score allowed for a BUY.

    Returns
    -------
    dict with keys: decision, reasoning, bull_score, bear_risk_score, rr,
                    expected_profit, max_loss, checks (dict of rule results)
    """
    bull_score = bull_result["bull_score"]
    expected_profit = bull_result["expected_profit"]
    bear_risk_score = bear_result["bear_risk_score"]
    max_loss = bear_result["max_loss"]

    rr = expected_profit / max_loss if max_loss > 0 else 0.0

    checks: dict[str, bool] = {}
    reasons: list[str] = []

    # CNC delivery constraint: LONG-only
    if signal_side != "LONG":
        return {
            "decision": "HOLD",
            "reasoning": "CNC delivery: LONG-only (SHORT disabled)",
            "bull_score": bull_score,
            "bear_risk_score": bear_risk_score,
            "rr": round(rr, 2),
            "expected_profit": expected_profit,
            "max_loss": max_loss,
            "checks": {"cnc_long_only": False},
        }

    # Rule 1: R:R >= MIN_RR
    rr_ok = rr >= MIN_RR
    checks["rr_ok"] = rr_ok
    if not rr_ok:
        reasons.append(f"R:R {rr:.2f} < {MIN_RR}:1")

    # Rule 2: bull_score >= min_bull_long
    bull_ok = bull_score >= min_bull_long
    checks["bull_score_ok"] = bull_ok
    if not bull_ok:
        reasons.append(f"bull_score {bull_score} < {min_bull_long}")

    # Rule 3: bear_risk_score <= max_bear_long
    bear_ok = bear_risk_score <= max_bear_long
    checks["bear_risk_ok"] = bear_ok
    if not bear_ok:
        reasons.append(f"bear_risk_score {bear_risk_score} > {max_bear_long}")

    # Rule 4: max loss per trade within limit
    loss_ok = max_loss <= MAX_LOSS_PER_TRADE
    checks["max_loss_ok"] = loss_ok
    if not loss_ok:
        reasons.append(f"max_loss Rs. {max_loss} > limit Rs. {MAX_LOSS_PER_TRADE:.0f}")

    if all([rr_ok, bull_ok, bear_ok, loss_ok]):
        decision = "BUY"
        reasons.insert(0, "All checks passed for LONG entry")
    else:
        decision = "HOLD"

    return {
        "decision": decision,
        "reasoning": "; ".join(reasons),
        "bull_score": bull_score,
        "bear_risk_score": bear_risk_score,
        "rr": round(rr, 2),
        "expected_profit": expected_profit,
        "max_loss": max_loss,
        "checks": checks,
    }
