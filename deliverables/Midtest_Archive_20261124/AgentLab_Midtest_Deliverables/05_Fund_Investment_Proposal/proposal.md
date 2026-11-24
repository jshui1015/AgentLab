# Simulated US-Stock Investment Proposal (Educational and Illustrative Only)

> **Important label:** This document is an **educational, illustrative simulation**. It is **not** personalized investment advice, a recommendation, or a trade instruction. It is a teaching example built for a hypothetical investor profile. Real decisions should involve a licensed adviser and your own research.

---

## 1. Introduction I can understand

Think of investing like packing for a trip. You keep some money in your pocket for the journey (your cash buffer), and you pack the rest for where you are going (your investments).

- You have **HKD 1,000,000** in total.
- You told us you need about **HKD 100,000** for near-term needs, so we **set that aside as cash / an emergency buffer**. It is not invested.
- That leaves **HKD 900,000** as the amount we simulate investing in US-listed securities.

A simple way to invest is to buy a **fund (an ETF)** that holds hundreds of companies at once, instead of picking one company. If one company does badly, it is only a small slice of the whole, so the damage is limited. This proposal uses **one broad US stock-market ETF** that is fully backed by official evidence, because the rule we followed is: *use fewer, fully evidenced holdings rather than many holdings with gaps.*

Because you are **aggressive** and have a **3–7 year horizon**, the example leans fully into stocks (growth), which can swing a lot in value. That is the trade-off: more potential growth, but bigger ups and downs along the way.

---

## 2. Investor profile and assumptions

| Item | Value |
|---|---|
| Age | 25 |
| Total capital | HKD 1,000,000 |
| Time horizon | 3–7 years |
| Risk tolerance | Aggressive (accepts large swings for higher potential growth) |
| Near-term liquidity need | About HKD 100,000 |
| **Cash / emergency reserve (not invested)** | **HKD 100,000** |
| **Investable amount** | **HKD 900,000** |
| Currency of all amounts | HKD |

**Assumptions:**
- All amounts are in HKD. No foreign-exchange (FX) rate was fetched, so **no USD conversions are shown** and none are invented.
- The HKD 100,000 reserve is treated as a cash/emergency buffer and is excluded from the allocation.
- This is a point-in-time simulation; fund data can change after the retrieval dates shown.

---

## 3. Simulated allocation (≤ 4 securities, summing to HKD 900,000)

| # | Security | Ticker | Type | Target weight | HKD amount |
|---|---|---|---|---|---|
| 1 | iShares Core S&P 500 ETF | IVV | US-listed ETF | 100% | HKD 900,000 |
| | **Total** | | | **100%** | **HKD 900,000** |

**Check:** 900,000 × 100% = **HKD 900,000**. The allocation uses **1 security** (within the limit of 4) and sums exactly to the investable amount.

> Why only one fund? The task rule says: if a security lacks the required fetched official evidence, **use fewer holdings (even a single fully evidenced fund) rather than allocating with caveats.** Only IVV had complete issuer evidence for both its expense ratio and its holdings, so the simulation uses IVV alone.

---

## 4. Why this allocation (plain-language rationale)

- **One fund, many companies.** IVV is designed to track the **S&P 500 Index**, giving exposure to large US companies in a single purchase. The issuer describes it as "a low-cost solution as a core building block within a portfolio."
- **Very low cost.** The issuer lists an **expense ratio of 0.03%** (fees as stated in the prospectus). Low fees mean more of your money stays invested.
- **Broad diversification.** The fund held **505 holdings** (as of Nov 16, 2026, per the issuer page), so no single company dominates your outcome.
- **Fits an aggressive, 3–7 year profile.** A 100% stock allocation is the growth-oriented end of the spectrum, matching an aggressive stance — but it also means larger swings (see risks below).

---

## 5. Risks (plain language)

1. **Market risk / volatility.** Stock prices can fall sharply and stay down for a while. With 100% in stocks, your HKD 900,000 could be worth noticeably less at times. This is the price of seeking higher growth.
2. **Concentration in large US companies.** The fund is weighted by company size, so the largest companies carry the biggest weight. The top holdings at retrieval were Apple (8.05%), Microsoft (6.01%), NVIDIA (5.91%), Amazon (3.95%), and Alphabet Class A (2.60%). A slump in a few mega-caps can move the whole fund.
3. **Sector concentration.** Technology-related names were a large share of the top holdings, so tech-specific downturns can hit harder.
4. **Currency risk.** The fund is US-listed and priced in USD; your base currency is HKD. Exchange-rate moves can help or hurt your HKD result. (No FX rate is assumed or converted here.)
5. **Horizon risk.** A 3–7 year horizon is not very long for stocks. If you need the money at the end of that window during a downturn, you may have to sell at a low point. This is why the HKD 100,000 buffer is kept in cash.
6. **Single-fund risk.** Using one fund means you inherit whatever that index does; there is no second fund to offset it.

---

## 6. Evidence log

All evidence below was fetched on **2026-11-17** (UTC) from official issuer pages.

| Security | Fact | Source URL | Retrieval date |
|---|---|---|---|
| IVV | Expense ratio = 0.03% ("Fees as stated in the prospectus") | https://www.ishares.com/us/products/239726/ishares-core-sp-500-etf | 2026-11-17 |
| IVV | Fund objective: tracks S&P 500 Index; "low-cost solution as a core building block" | https://www.ishares.com/us/products/239726/ishares-core-sp-500-etf | 2026-11-17 |
| IVV | Number of holdings = 505 (as of Nov 16, 2026) | https://www.ishares.com/us/products/239726/ishares-core-sp-500-etf | 2026-11-17 |
| IVV | Representative holdings (top 10, Market Weight %): AAPL 8.05, MSFT 6.01, NVDA 5.91, AMZN 3.95, GOOGL 2.60, AVGO 2.48, META 2.16, GOOG 2.09, LLY 1.79, BRK B 1.73 (holdings "as of Nov 16, 2026") | https://www.ishares.com/us/products/239726/ishares-core-s-p-500-etf/latest-holdings.csv | 2026-11-17 |

**No individual stocks are included**, so no stock-level business-rationale source is required or cited.

---

## 7. Limitations

- **Only one security is fully evidenced.** A multi-fund or stock-picking version would require additional fetched issuer/regulator pages (expense ratio + holdings for each ETF; a business-rationale source for each stock). Those were not obtained, so they are not used.
- **VOO (Vanguard S&P 500 ETF) was excluded.** Its issuer page returned only a title with no expense ratio or holdings, so it is **NOT VERIFIED** and not used. IVV already provides the same S&P 500 exposure with full evidence.
- **No FX rate was fetched.** All amounts stay in HKD; no USD conversions are shown or invented.
- **No historical return, valuation, or drawdown-likelihood figures are claimed.** Any such numbers would be unsourced; none are used here.
- **No tax, estate, or regulatory-rate claims are made.** These were not verified from an official authority and are left as unresolved questions.
- **Point-in-time data.** Expense ratios and holdings are as of the dates printed on the issuer pages and can change.
- **Unresolved questions for the investor:** tax treatment of US-listed holdings for a Hong Kong resident, and how the HKD 100,000 buffer should be held (e.g., which cash vehicle) — both need verification from official sources before acting.

---

## 8. Validation (only checks actually performed)

| Check | Result |
|---|---|
| Allocation weights sum to 100% and HKD amounts sum to HKD 900,000 | Passed (900,000 × 100% = 900,000) |
| Number of securities ≤ 4 | Passed (1 security) |
| Reserve (HKD 100,000) + investable (HKD 900,000) = total (HKD 1,000,000) | Passed |
| Each ETF has issuer evidence for expense ratio with URL + date | Passed (IVV, 0.03%, iShares page, 2026-11-17) |
| Each ETF has issuer evidence for representative holdings with URL + date | Passed (IVV top-10 holdings, iShares CSV, 2026-11-17) |
| Each stock has issuer/regulator business-rationale source | Not applicable (no stocks selected) |
| No FX rate invented | Passed (no conversions shown) |
| No unsourced historical performance claims | Passed (none included) |
| No unverified tax/regulatory claims | Passed (labelled as unresolved) |

*These are document-level consistency checks performed while writing this file. No code was run and no live market data was re-fetched in this step.*
