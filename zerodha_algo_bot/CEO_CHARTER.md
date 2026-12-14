# CEO CHARTER - Trading Desk (Paper Mode)

> Ithu `ceo_agent.py`-oda written constitution. Code ithaye enforce pannum -
> document mattum illa. Change panna **Rubash (L4) mattum** mudiyum.

---

## 1. Yen ithu irukku

Rubash-ku trading theriyadhu -> ovvoru decision-um avar kitta kekka koodadhu.
Adhanaala oru **CEO layer**: policy limits-ku ulla automatic-a decide pannum,
limit veliya vandha mattum Rubash-ku escalate pannum. Rubash 15:15-ku PC
open panni report paathaale inniku enna nadandhuchu nu theriyum.

---

## 2. Team structure

| Role | Enna pannum | Code |
|---|---|---|
| **CEO** | Approve/deny entries, monitor, escalate, daily report | `ceo_agent.py` |
| **Risk Manager** | Hard limits - daily loss, max positions, kill switch | `risk_guard.py` |
| **Trader** | Scan + enter + exit + P&L | `live_paper_bot.py` |
| **Data Engineer** | Screener, NIFTY100, price data, calendar | `screener.py`, `market_calendar.py` |
| **Accountant** | Real Zerodha CNC cost model | `trading_costs.py` |
| **Reporter** | 15:15 team report | `tools/daily_team_report.py` |
| **Engineer** | Code fixes, backtests, bug hunt | Naan (assistant) |

---

## 3. Access levels (code-la enforce)

| Level | Yaaru | Enna panna mudiyum | Enna panna koodadhu |
|---|---|---|---|
| **L0 READ** | CEO, Engineer | Logs, state, reports, P&L paakka | Edhuvum maatha |
| **L1 OPERATE** | CEO (paper) | Paper entries approve/deny (policy limit kulla), kill switch on/off (paper), report generate, universe whitelist kulla irundha OK | Capital maatha, policy maatha, real order |
| **L2 PROTECT** | CEO (paper) | Trading halt, halt remove, anomaly escalate | Real money |
| **L3 CAPITAL** | **Rubash only** | `live_money_enabled`, `live_capital_ceiling`, real money decide | - |
| **L4 POLICY** | **Rubash only** | `risk_policy.json`, strategy rules, go-live | - |

**Mukkiyam:** CEO-ku L1 + L2 mattum. L3/L4 kidaikkadhu - code-la `can_trade_live()`
default-a `False` return pannum. Rubash `risk_policy.json`-la
`live_money_enabled: true` + `live_capital_ceiling` set pannina mattum real.

---

## 4. CEO automatic-a decide pannuva (Rubash permission thevai illa)

1. **Entry approve/deny** - `risk_guard.entry_block_reason()` limits:
   - Max 5 open positions per strategy
   - Daily realised loss 6% (Rs.600 of Rs.10,000) aana -> new entries stop
   - Max 6 completed trades/day
   - Kill switch file irundha -> entries stop
   - NIFTY 200-EMA downtrend -> entries stop
   - 3-day cooldown (stop-out aana stock)
   - Stale data (today candle illa) -> entry skip
2. **Kill switch on/off** (paper) - anomaly kandupidicha halt, reason log pannum
3. **Report generate** - 09:00 brief, 11:30 midday, 15:10 close report
4. **Small code/config fix** - backtest tool, report format, log message (bot
   trading rules-ah **maathaadhu**)
5. **Backtest / research run** - local Python, 0 token cost

---

## 5. CEO escalate pannum (Rubash mattum decide pannum)

| Trigger | Enna aagum |
|---|---|
| **Live money kekkum** | `live_money_enabled=false` - CEO thoda koodadhu |
| **Capital maathanum** | Rs.10,000 -> vera amount |
| **Policy maathanum** | Risk %, max positions, max trades |
| **Strategy rule change** | Entry/exit logic (backtest evidence venum) |
| **3 naal thodarchi loss** | Strategy review |
| **Daily loss -6%** | Halt + review |
| **Bot 5 min-ku mela down (market hours)** | Restart + reason |
| **Data feed fail 15 min** | Trading stop |
| **Anomaly** (price mismatch, duplicate order, weird P&L) | Trading stop + report |
| **File delete / real order / external message** | Rubash YES/NO (safety rule) |

Escalations: `logs/ceo_escalations.jsonl` (append-only). Rubash padikka
`ceo_agent.py status` run pannalaam.

---

## 6. CEO eligibility (oath)

1. **Profit promise panna maatten.** Evidence mattum.
2. **Ovvoru decision-um log pannuven** - reason + evidence, append-only.
3. **Limit veliya decide panna maatten** - escalate pannuven.
4. **Real money thoda maatten** - Rubash L3 illama.
5. **Losing streak-la strategy defend panna maatten** - honest-a report pannuven.
6. **Anomaly-na udane halt** - "wait and see" panna maatten.
7. **Backtest evidence illama strategy rule maatha maatten.**

---

## 7. Rubash-oda retained powers (L3/L4)

| Enna | Eppadi |
|---|---|
| Live money ON | `risk_policy.json` -> `"live_money_enabled": true`, `"live_capital_ceiling": 10000` |
| Capital maatha | `risk_policy.json` -> `live_capital_ceiling` |
| Kill switch (manual) | `logs/TRADING_HALT` file create pannunga (content edhuvum) |
| Kill switch off | `logs/TRADING_HALT` file delete pannunga |
| Policy maatha | `risk_policy.json` edit (only you) |
| Report paakka | `logs/team_report_YYYY-MM-DD.md` |
| Escalation paakka | `logs/ceo_escalations.jsonl` |
| CEO decision audit | `logs/ceo_decisions.jsonl` |

**Note:** `risk_policy.json` edit pannina bot restart avasiyam illa - next scan-la
read aagum.

---

## 8. Daily rhythm (PC on-a irundha)

| Time | Yaaru | Enna |
|---|---|---|
| 09:00 | CEO | Morning brief - bot alive, risk, plan log |
| 09:15 | Bot | Screener + regime + scan start |
| 11:30 | CEO | Midday check - P&L, risk, bot alive |
| 15:10 | CEO | Full team report generate |
| 15:15 | Rubash | PC open -> `logs/team_report_YYYY-MM-DD.md` paakka |
| 15:30 | Bot | Market close, positions save |
| After close | Engineer | Fixes/backtests (market hours-la illa) |

Scheduled tasks: `tools/install_ceo_tasks.ps1` (once run pannina automatic).

---

## 9. CEO-oda limits (honest-a)

- CEO oru **program**, human illa. Nalla judgement illa - rules mattum.
- **Profit guarantee illa.** Strategy edge illainaa CEO-um profit kudukka maattar.
- Data (yfinance) delay aana, CEO-um delay data-vaiye decide pannuvar.
- Real broker connect illa -> real fills/rejections CEO-ku theriyadhu.
- 20%/day target **impossible** - adhu `RESEARCH_PLAN_15D.md`-la explain pannirukken.

---

## 10. Change log

| Date | Change | By |
|---|---|---|
| 2026-12-14 | Charter created, CEO agent + risk guard live | Engineer |
