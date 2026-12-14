# MONDAY PLAYBOOK - Zerodha Paper Bot (Tanglish)

> Idhu **paper trading** (virtual money). Real money illa. So risk zero -
> aana strategy-ah test panna perfect window.

---

## 1. Monday kaalaila checklist (07:00 - 09:15)

| Nera | Enna pannanum |
|------|----------------|
| 07:00 | PC on pannunga. Charger connected-a irukkanum (battery 100%). |
| 07:05 | `Paper_Bot_Status.bat` double-click. **BOT: RUNNING** nu varanum. |
| 07:05 | `Ruby_AI_Start.bat` (illana Ruby already background-la irukkum). |
| 09:10 | `Paper_Bot_Status.bat` again. "Market closed. Waiting until ... 09:15 IST" nu last log line irukkanum. |
| 09:15 | First scan automatic-a start aagum. Telegram-la alert varum. |
| 09:20 | Status check: bot 1st scan mudichirukkanum (log-la `SCAN COMPLETE`). |

**Mukkiyam:** Neenga edhuvum manually panna vendaam. Bot thani-ya
09:15-15:30 every 5 minutes scan pannum. Neenga just monitor pannunga.

---

## 2. Bot eppadi profit edukku? (2 strategies)

### Strategy B - 20-Day Breakout (daily candle)
- **Entry:** Nethu close, last 20 days high-ah break pannirukkanum +
  price 200 EMA mela irukkanum.
- **Confirm:** Volume 20-day average-ah vida 1.2x adhigam + RSI 75-kku keezh.
- **Stop:** Entry - (2 x ATR). **Target:** fixed illa - trail pannum.
- **Trail:** Stop = max(initial stop, 10-day low). Adhaan profit-ah lock pannum.
- **Exit:** Stop hit / 15 trading days max hold.
- **Capital:** Rs.10,000. **Risk per trade:** Rs.150.

### Strategy C - Uptrend Dip (1-hour candle)
- **Entry:** Price 200 EMA mela + RSI 35-kku keezh (dip) +
  current 1h candle green (reversal confirm).
- **Stop:** Entry - (2 x ATR).
- **Exit:** RSI > 65 (profit book) / stop hit / 15 days max.
- **Capital:** Rs.10,000. **Risk per trade:** Rs.150.

### Common safety (naan add pannadhu)
- **NIFTY regime filter:** NIFTY 50, 200-day EMA mela illainaa new entry
  eh kidaiyadhu. Downtrend-la breakout buys false signal - adhu thadukkum.
- **Max 5 open positions** per strategy, **max 3 new** per scan.
- **3-day cooldown:** Stop-loss aana stock-ah 3 naal re-entry pannaadhu.
- **Stale data block:** Today candle illainaa entry pannaadhu (old price-la
  buy panra bug fix).
- **Costs (2026-12-14 update):** `trading_costs.py` - real Zerodha CNC delivery
  charges: STT 0.1% buy + 0.1% sell, exchange + GST + stamp duty,
  DP Rs.15.34 per sell, slippage 0.05%/side. Rs.5,000 position-ku **~Rs.25-30
  round trip**. Ippo P&L-la ellame kazhichirukken (paper number-um honest).

---

## 3. Risk math (honest-a)

- Risk = **Rs.150** per trade, stop = 2 x ATR.
- Cost = **~Rs.25-30 per round trip** (ellame serthu).
- 35% win rate, avg win +200 / avg loss -100 => 10 trades: 3.5 x 200 - 6.5 x 100
  = **+50**. Costs 10 x 27 = **-270**. Adhanaala **cost-ku appuram edge zero**.
- 365-day backtest (15 stocks): Strategy C **-3,041** (realistic cost),
  Strategy B **-1,311**. 116-stock breadth test: B **-1,230**.
- **Mudivu:** ippo irukura rules-ku real-la edge illa. Paper trading-la continue
  pannalaam (learning + data), aana **real money podaadhinga**. Strategy-ah
  maathinaalum first 3 maasam paper-la validate pannunga.

**Mukkiyam:** Win rate 30% mela irundha profit. 2:1 R:R-la 40% win rate
kooda super profit. So **loss-ah accept pannunga** - stop-ah move pannaadheenga.

### Backtest reference (13-Dec-2026, 180 days, 15 screened stocks)

| Strategy | Trades | Win % | Net P&L (Rs.10k) | Max DD |
|----------|-------:|------:|-----------------:|-------:|
| B - 20-Day Breakout | 20 | 60.0% | +1,289.66 | 3.11% |
| C - Uptrend Dip | 48 | 35.4% | +1,794.77 | 9.17% |
| **B + C combined** | **68** | **~42%** | **+3,084.43** | **~12%** |

*Caveat:* Idhu backtest (past data). Slippage, gap-down, survivorship bias
ellam real-la irukkum. So paper-la 30 naal confirm pannitu mattum real
money-ku ponga. Strategy A (stepped lock) backtest-la -142.62 loss -
adhaan live-la use pannala.

---

## 4. Alert vandha enna pannanum?

Telegram (`Rubash_Trade_bot`) la message varum:

1. **`PAPER BUY`** - Bot paper position open pannirukku. Neenga
   edhuvum panna vendaam. Just note pannunga.
2. **`PAPER EXIT`** - Stop/target/hold close. P&L message-la irukkum.
3. **`DAILY SUMMARY`** - 15:20 IST appuram oru vaati mattum.

**Neenga panna koodadhu:**
- Stop-loss-ah manual-a move panna koodadhu (bot manage pannum).
- Losing position-ah "average" panna koodadhu.
- Alert vandhadhukku appuram "innum konjam wait" nu manual entry panna koodadhu.

---

## 5. Daily routine (5 nimisham mattum)

- **09:20** - First scan complete-a? New BUY alert vandhucha?
- **12:00** - Oru vaati `Paper_Bot_Status.bat` (open positions + P&L).
- **15:20** - Daily summary Telegram-la varum.
- **15:35** - Bot automatically wait mode-ku poidum (next day 09:15).

---

## 5b. Ippo automatic-a ungalukku varra alerts (Tier 1)

Neenga edhuvum check panna vendaam - bot thani-ya sollum:

| Alert | Eppo varum | Enna artham |
|---|---|---|
| `[MORNING] PAPER BOT SCAN OK` | First scan mudinja odane (oru naal-ku oru vaati) | Bot 09:15-ku work pannirukku. Open positions + NIFTY regime message-la irukkum. |
| `[ALERT] Paper bot running illa` | Bot crash/hang aana odane | Watchdog automatic-a restart pannum. Message vandha just note pannunga. |
| `[ALERT] Paper bot X min-a scan pannala` | Market hours-la 15 min scan illainaa | Bot stuck - watchdog kill panni fresh-a start pannum. |
| `[WEEKLY] PAPER TRADING REPORT` | Friday 15:20 appuram oru vaati | 7 naal trades, win%, P&L, open positions. |
| `PAPER BUY` / `PAPER EXIT` | Signal vandha odane | Position open/close. |
| `DAILY SUMMARY` | 15:20 appuram oru vaati | Naal P&L + capital. |

**Pre-open warm-up:** 09:05-09:15-la bot data cache + NIFTY regime-ah
pre-load pannum. Adhanaala 09:15 first scan **instant** (cold download lag illa).

**Log:** `logs\bot.log` daily midnight-la auto rotate aagum, 14 naal history
vachikkum. Disk full aagadhu. (Old `bot_YYYYMMDD.log` files archive - delete panna vendaam.)

---

## 6. Weekly review (Friday 16:00)

`Paper_Bot_Status.bat` la:
- Total trades / Win% / Net P&L
- Strategy B vs C - edhu better?
- Max drawdown

**Rule:** 20 trades aagum varaikkum strategy-ah change panna koodadhu.
Oru vaaram loss vandhaalum sample size chinnaadhu - panic aagaadheenga.

---

## 7. Profit improvise panna - next steps (naan propose panradhu)

Ippo irukkura code validated behaviour-ah maathala. Indha improvements
backtest panni, win rate adhigamaanaal mattum live-la podalam:

1. **India VIX filter:** VIX > 20 aana new entries skip. Volatile naal-la
   stop hit aagum rate kammi aagum.
2. **Top-5 liquidity only:** 15 stocks-ku bathi 5 liquid stocks mattum -
   slippage kammi, quality adhigam.
3. **Stepped profit lock (T1-T5):** 1R profit aana stop breakeven-ku,
   2R aana 1R lock - adhu Strategy A-la already backtest-la irukku.
   B/C-kum add panni compare pannalam.
4. **Sector cap:** Oru sector-la (bank, PSU) 2 positions-ku mela vendaam -
   correlated loss thadukkum.
5. **Earnings blackout:** Results date-la entry skip (gap risk).
6. **Entry gap filter:** Breakout level-ah vida 3% mela gap-up aana
   entry skip (chasing avoid).
7. **Position size:** Fixed Rs.150-ku bathi capital-oda 0.75% risk -
   capital grow aana size automatic-a grow aagum.

### Tier 2 test results (13-Dec-2026 - ippo backtest panni mudinjachu)

| Filter | B: P&L change | C: P&L change | Verdict |
|---|---:|---:|---|
| VIX > 20 skip | +0.00 | +0.00 | **Inert** — signal days-la VIX max 19.71, never > 20. Crash insurance-a vachikkalam (cost illa). |
| Gap > 3% skip | +0.00 | n/a | No effect (aaana 5 chase entries-ah thaduthadhu) — harmless, keep. |
| Top-5 liquidity | **-437.94** | **-354.85** | **Worse** — 15 stocks-a vida 5 stocks profit kammi. Use pannaadheenga. |
| Sector cap 2 | -28.88 | +0.00 | Neutral — drawdown kammi aagala. Optional. |
| Risk 0.75% | **-620.11** | **-1,221.78** | Rs.10k-la 0.75% = Rs.75 (half size) — adhanaala profit-um half. Capital Rs.40k aana appuram idhu correct-a irukkum. |

**Mudivu:** indha sample-la **baseline rule-ah maatha vendaam**. Nalla
result kuduthadhu baseline dhaan (B +1,189 / 11 trades, C +1,795 / 48 trades).
Filters "profit kammi panniduchu" - adhanaala live bot-la edhuvum add pannala.

*Caveat:* B-ku 11 trades mattum - sample size chinna. 3-6 maasam paper-la
data serthu, appuram meendum test pannalam.

Idhu ellame **paper-la 30 naal test pannitu** mattum real money-ku pogunga.

---

## 8. Troubleshooting

| Problem | Fix |
|---------|-----|
| `Paper_Bot_Status.bat` la "NOT RUNNING" | `start_paper_bot.bat` double-click. Watchdog 1 nimishathula automatic-a restart pannum. |
| Telegram alert varala | `getMe`/`getChat` test pass aachu. Internet check pannunga. Bot 09:15-15:30 mattum scan pannum. |
| "daily candle stale - skip" | Normal at 09:15 first scan. 5 min la next scan entry edukkum. |
| Log-la `429` / rate limit | Bot automatic-a next scan-la retry pannum. 15-min screener cache add pannirukken. |
| PC restart aana | Startup-la watchdog shortcut irukku - login pannina automatic-a start aagum. |

---

## 9. Naan fix pannadhu (bug list)

1. **P&L reset bug:** Stop-out aana appuram capital 10,000-ku reset aagum. Fix.
2. **Hold-days bug:** Same day multiple scans-la hold_days double count. Fix.
3. **Weekend sleep bug:** Saturday start aana Monday varai sleep calculation wrong. Fix.
4. **Stale data entry:** Old candle price-la entry edukkum. Fix (freshness check).
5. **Naive clock:** IST constant irundhum local clock use pannirundhadhu. Fix (zoneinfo).
6. **Single-instance lock:** PID reuse-la duplicate bot. Fix (OS file lock).
7. **Dry-run side effects:** Dry run-la trade log write + Telegram alert. Fix.
8. **Daily summary spam:** Every 5 min summary. Fix (15:20-ku oru vaati).
9. **No cooldown:** Stop aana stock-ah udane re-entry. Fix (3-day cooldown).
10. **No market regime filter:** Downtrend-la breakout buy. Fix (NIFTY 200 EMA).
11. **Wikipedia call every scan:** 403 + slow. Fix (12h cache).
12. **121-symbol download every scan:** Rate-limit risk. Fix (15-min selection cache).
13. **Sequential downloads:** Market open lag. Fix (parallel 8 workers).
14. **No retry on scan failure:** Loop crash. Fix (try/except + fixed cadence).
15. **Corrupt positions file:** Bot crash. Fix (atomic save + corrupt backup).
16. **Watchdog bat crash (exit 255):** `echo (...)` la irukkura `)` cmd
    if-block-ah early-a close panniduchu → watchog udane exit. Fix (goto
    labels + ping-based wait, no parenthesized block).

---

*Prepared: 13-Dec-2026. Paper trading only. No real orders.*
