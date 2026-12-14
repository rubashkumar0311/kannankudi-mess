# RESEARCH PLAN - 15 Days (Dec 15 -> Dec 31, 2026)
## Target: 01.01.2027 live start decision (real money)

> Ithu **honest** plan. Naan profit promise panna maatten - evidence mattum.
> CEO agent (L1/L2) ithai automatic-a execute pannum, Rubash (L3/L4) mattum
> live money decide pannuvaru.

---

## 1. Mudhalil oru nijam: "1% risk, 20% profit per day"

Ithu kanakku paakalaam:

| Target | Aaguma? |
|---|---|
| **20%/day** | 1.2^250 = **62,00,00,00,00,00,00,000x** per year. Impossible. |
| **20%/month** | 1.2^12 = **8.9x** per year. World top 0.001% funds kooda idhu illa. |
| **1%/day** | 1.01^250 = **12x** per year. Elite hedge fund level - retail bot-ku illa. |
| **20%/year** | ~1.5%/month. **Ithu realistic ambition.** |
| **10-15%/year** | Nalla algo-ku realistic (cost-ku appuram). |

**Yen 20%/day impossible (₹10,000 capital):**
- 20% = **₹2,000/day**. 1% risk = ₹100/trade, 2.5R win = ₹250.
- ₹2,000-ku **8 net winners/day** venum, zero loss. Max 6 trades/day, 5 positions.
- Structure-e allow pannaadhu. Adhu lottery, strategy illa.

**Naan target pannuradhu (honest):** 1% risk/trade, **+₹40-60 net per trade**
(cost-ku appuram), 40-80 trades/year -> **15-25%/year**, max DD < 15%.
Adhu sadhikkalaam - adhu thaan research goal.

---

## 2. Ippo enna irukku (database audit)

| Data | Ippo irukku | Problem |
|---|---|---|
| NIFTY 100 stocks | 116 symbols list | Screener 15 mattum select pannum |
| Daily OHLCV | 1 year (116 stocks) | **3-5 years venum** (regime coverage) |
| 1h OHLCV | 365 days (15 stocks) | 15 mattum, extended hours illa |
| Delivery % | **Illa** | NSE bhavcopy-la free-a kidaikkum |
| Corporate actions | Illa | Split/bonus adjust pannalaama? |
| Index data | NIFTY 50 (regime-ku) | NIFTYBEES benchmark venum |
| Fundamentals | Illa | Optional (quality filter) |
| Trade log | `paper_trades_log.csv` | Ippo 0 completed trades |
| Costs | `trading_costs.py` (real) | ✅ ready |

**Mukkiya gaps:** 3y history, delivery %, benchmark, corporate actions.

---

## 3. 15-day plan (naan automatic-a run pannuven)

### Phase 1 - Data foundation (Dec 15-17)
1. **NSE bhavcopy** downloader (official EOD, free, no API key) - OHLCV + delivery %
2. 3 years daily panel, 80-100 liquid stocks (price ₹50-800, avg vol > 3L)
3. Corporate action adjust (split/bonus) verify
4. Benchmark: NIFTYBEES buy&hold return (comparison-ku)
5. Data quality report: missing bars, zero volume days, price jumps > 20%

**Deliverable:** `data/` clean panel + `logs/data_quality.md`

### Phase 2 - Strategy tournament (Dec 18-20)
Ovvoru strategy-um same cost model + same risk rules-la test:

| # | Strategy | Logic | Expectation |
|---|---|---|---|
| 1 | B (control) | 20-day breakout + 200 EMA | Baseline |
| 2 | C (control) | 1h RSI < 35 + 200 EMA | Baseline |
| 3 | Breakout + RS | Breakout + stock > NIFTY 20d return | Better quality |
| 4 | 52-week high | Close near 52w high + trend | Momentum classic |
| 5 | RSI(2) mean reversion | RSI2 < 10 in uptrend, exit RSI2 > 60 | High win%, small edge |
| 6 | Dual momentum ETF | NIFTYBEES / GOLDBEES / cash rotation | Low cost, low noise |
| 7 | ATR squeeze breakout | NR7 / volatility contraction | Fewer, bigger trades |
| 8 | Opening range (later) | 15m data venum | Phase 4 |

**Metrics (ovvoru strategy-ku):** trades, win%, expectancy/trade (₹), PF, max DD,
yearly split (2024/25/26), **top-trade remove pannina profit** (luck test).

**Gate:** expectancy ≥ **+₹30/trade** AND ≥40 trades/yr AND top-trade remove
pannina positive AND 2/3 years positive. Ithu pass aagalana **reject**.

### Phase 3 - Robustness (Dec 21-23)
1. Parameter neighborhood (±20% lookback) - edge stable-a?
2. Walk-forward: train 18 months -> test 6 months, roll
3. Monte Carlo: trade order shuffle -> DD distribution (95th percentile)
4. Slippage stress: 0.05% -> 0.10% -> 0.20%/side
5. Survivorship check (delisted stocks impact)

**Gate:** walk-forward positive in ≥60% windows, DD p95 < 20%.

### Phase 4 - Forward shadow (Dec 24-31, ~6 trading days)
Top 2 strategies-ah **parallel paper**-la run:
- Separate capital ledger (real bot-ah thodaadhu)
- 1% risk/trade, same cost model
- Daily record: signal, entry, exit, P&L
- Compare vs current bot (B + C)

**Ithu thaan real out-of-sample.** Backtest-la irukkura luck ithula theriyum.

### Phase 5 - Board review (Jan 1-3)
- Scorecard: backtest + walk-forward + shadow result
- Decision: **GO** (real money, ₹10,000 max) or **NO-GO** (paper continue)
- GO conditions: shadow expectancy > 0 after costs, no rule breach, DD < 10%
- CEO (L1) recommend pannum, **Rubash (L3) mattum approve pannuvaru**

**Jan 1:** NSE holiday-a irukkalaam (official 2027 list verify venum). First
trading session Jan 1 illa Jan 4-a irukkum. Live start = first trading day.

---

## 4. Trade choose / predict / sell (current + research)

### Choose (screener)
1. Universe: NIFTY 100, price ₹50-800, avg vol > 3L (liquidity)
2. Regime: NIFTY > 200 EMA (longs only)
3. Signal: breakout (20d high) or RSI oversold + uptrend
4. Quality: relative strength vs NIFTY (research-la add)

### Predict (honest-a)
Naan direction "predict" panna maatten. Historical base rate estimate pannuven:
- P(win) = wins/trades (backtest)
- Edge = P(win)×AvgWin − P(loss)×AvgLoss − Cost
- Edge > 0 illainaa trade illa. Adhu thaan "prediction".

### Sell (3 gates, order fixed)
1. **Stop first:** 2×ATR (or trailing 10d low) - hit aana udane exit
2. **Target:** 2.5R or RSI > 65/70
3. **Time:** 15 days max hold
No averaging down, no stop widening, no "hope hold".

---

## 5. Token usage (realistic-a)

| Item | Tokens |
|---|---|
| Local Python (backtest, data, report scripts) | **0** (PC-la run aagum) |
| Oru chat session (analysis + explanation) | 8-20k |
| 15-day program (25-35 working sessions) | **~1.0-2.0M** |
| Worst case (heavy research days) | ~3.0M |
| Free tier capacity (3 keys × 20 req/day × ~8k) | **~7M / 15 days** |

**Mudivu:** free tier-la ithu **fit aagum**, aana daily limit-ah care-full-a
use pannanum. OpenRouter key (free) kudutha 3x headroom - heavy research days-ku
safe. Data crunching = 0 token, so research cost mostly explanation mattum.

---

## 6. "Live result enna varum, epdi improvise" (framework)

Live start aana appuram **daily** ithu track pannuvom:

| Metric | Healthy | Warning | Stop |
|---|---|---|---|
| Expectancy/trade | > +₹30 | 0 to +30 | < 0 (20 trades) |
| Win rate | 35-55% | 30-35% | < 25% (30 trades) |
| Max DD | < 10% | 10-15% | > 15% |
| Rule breaches | 0 | 1 | 2+ |
| Slippage vs model | < 0.1% | 0.1-0.2% | > 0.2% |

**Improvise loop:** 20 trades -> review -> parameter tweak? **No.** 20 trades
kooda statistical-a weak. 40+ trades (2-3 months) -> appuram mattum change.
Ovvoru change-um backtest + shadow first, appuram live.

---

## 7. Rubash enna panna venum (minimum)

1. **PC 09:00-15:30 on** (charger, sleep off) - CEO report-ku
2. **01.01.2027 live decision** - Jan 1-3 board review appuram, evidence paatha appuram
3. **Real money ceiling** - ₹10,000 max (recovery easy, learning safe)
4. **OpenRouter free key** (optional) - heavy research days-ku
5. **File delete / real order / external message** - YES/NO mattum (safety)

Adhu thavira edhuvum thevai illa. Naan + CEO automatic-a nadathuvom.
