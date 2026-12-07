# A Simulated US-Equity Investment Proposal (Educational Only)

**Educational simulation only. No real trades are authorized. Nothing here is personalized advice, an offer, or a recommendation to buy or sell any security. All figures are hypothetical.**

---

## 1. Start here: a beginner-friendly introduction

Imagine you have HKD 1,000,000 and a long time before you need it. Instead of picking one company and hoping, most long-term investors spread money across many companies at once. This document shows one *simulated* way to do that with US stocks, written for a fictional 25-year-old.

Three ideas to keep in mind:

1. **You are buying small pieces of many businesses.** A fund (called an ETF) pools money and holds hundreds or thousands of companies. Buying one ETF share gives you a tiny slice of all of them.
2. **Prices move up and down, and you can lose money.** There is no guaranteed return. The value in HKD can fall, sometimes a lot, and it can stay down for years.
3. **You are investing in US dollars.** Your money is measured in HKD, but these assets are priced in USD, so the exchange rate matters too.

This proposal is deliberately simple: **two broad US equity ETFs**, no individual stocks, and no currency conversion figures (because no official exchange rate was retrieved).

---

## 2. Your profile used for this simulation

| Item | Assumption |
|---|---|
| Age | 25 (fictional) |
| Amount | HKD 1,000,000 (all investable savings in this simulation) |
| Objective | Long-term capital growth |
| Horizon | 10–15 years |
| Risk tolerance | Moderate: would hold through a temporary ~30% decline; a ~40% decline would be difficult, but would not sell solely because prices fell and would not automatically buy more |
| Liquidity | Separate emergency fund exists; no withdrawals needed for at least 5 years |
| Income need | None |

**How the allocation fits this profile:** a growth objective and a 10–15 year horizon support holding equities rather than cash. Because you have a separate emergency fund and need no income, the simulation can be fully in equities. Because you would not sell purely on price falls, a temporary decline does not force a sale. The moderate label is respected by keeping the core in large, broadly held companies and limiting the small-cap slice.

---

## 3. The simulated allocation (all amounts in HKD)

| # | Security | Ticker | Type | Simulated amount | Share |
|---|---|---|---|---|---|
| 1 | iShares Core S&P 500 ETF | IVV | US large-cap equity ETF | HKD 700,000 | 70% |
| 2 | iShares Russell 2000 ETF | IWM | US small-cap equity ETF | HKD 300,000 | 30% |
| | **Total** | | | **HKD 1,000,000** | **100%** |

- Number of securities: **2** (limit is 4).
- Sum check: 700,000 + 300,000 = **1,000,000**.
- All amounts are in HKD. **No USD conversion is shown**, because no official exchange rate was retrieved.

### Why these two, and why this split

- **IVV (the core, 70%)** tracks the S&P 500 Index, giving exposure to large US companies. Its issuer page states it "seeks to track the S&P 500 Index, providing exposure to large-cap U.S. companies." Its fetched holdings file shows the largest position (Apple) at about 7.9% and the next few each under 6%, so no single company dominates.
- **IWM (the smaller slice, 30%)** tracks the Russell 2000 Index, giving broad exposure to US small-cap stocks. Its issuer page states the fund "offers broad exposure to U.S. small-cap stocks" and lists about 1,959 holdings; the fetched holdings file shows the largest position at only about 0.5%, which illustrates how spread out it is.
- **Why both:** large and small companies do not always move together, so holding both spreads exposure beyond one segment. This is diversification *within* US equities — not across countries or asset classes.
- **Why no individual stocks:** no official issuer or regulator document supporting a specific company's business rationale could be fetched within the bounded attempts, so no stock is included. Using fewer, fully evidenced funds is preferred to adding a stock with a caveat.
- **Why no bonds or income funds:** you need no income and have a long horizon, so the simulation stays fully in equities.

---

## 4. Plain-language risks

### 4.1 Diversification — what it does and does not do

Diversification means not putting all your money in one company. If one company in a fund does badly, it is only a small part of the whole. That is why a fund holding hundreds or thousands of companies is generally less exposed to any single business than owning one stock.

But diversification is **not** protection against a market-wide fall. When US stocks broadly decline, both funds can fall at the same time. Diversifying across two US equity funds reduces company-specific risk, not overall market risk.

### 4.2 You can lose money, measured in HKD

Your result is measured in HKD. If the US holdings fall, the HKD value of your investment falls. The table below is **purely hypothetical arithmetic** — it is not a forecast, not a historical result, and not an estimate of how likely any decline is.

| Hypothetical decline (stress scenario) | Resulting simulated value | Hypothetical HKD loss |
|---|---|---|
| −10% | HKD 900,000 | HKD 100,000 |
| −20% | HKD 800,000 | HKD 200,000 |
| −30% (you said you would hold) | HKD 700,000 | HKD 300,000 |
| −40% (you said would be difficult) | HKD 600,000 | HKD 400,000 |
| −50% | HKD 500,000 | HKD 500,000 |

These are illustrations of arithmetic only. They do not say a decline of any size will or will not happen. Because small caps can move more than large caps, a scenario in which IWM falls further than IVV would produce a larger loss than the simple percentages above; the table deliberately does not model that, to avoid implying any specific relative behaviour.

### 4.3 HKD/USD currency risk

Both funds hold US-dollar assets. Your real result in HKD depends on two things: how the US holdings perform **and** where the HKD/USD exchange rate moves.

- If the US dollar weakens against the HKD, the HKD value of the same US holdings falls even if their prices are unchanged.
- If the US dollar strengthens, the HKD value rises.
- Currency moves can add to or offset investment gains and losses.

No exchange rate is quoted in this document because none was retrieved from an official source; any conversion figure would be invented.

### 4.4 Other risks to be aware of

- **Concentration in one market:** both funds are US equities, so a US-specific downturn affects the whole portfolio.
- **Small-cap volatility:** the 30% IWM slice can swing more than the large-cap core.
- **Time:** a 10–15 year horizon gives time to recover from temporary falls, but does not guarantee a positive result by any date.

---

## 5. Evidence log

Every factual claim about a selected security below is backed by a page actually fetched from the issuer (BlackRock / iShares). Retrieval dates are UTC dates of the fetch.

| Security | Fact | Source URL | Retrieval date |
|---|---|---|---|
| IVV | Expense ratio 0.03% ("Fees as stated in the prospectus") | https://www.ishares.com/us/products/239726/ishares-core-sp-500-etf | 2026-12-04 |
| IVV | Fund objective: tracks the S&P 500 Index, large-cap U.S. companies | https://www.ishares.com/us/products/239726/ishares-core-sp-500-etf | 2026-12-04 |
| IVV | Representative holdings (Apple ~7.92%, NVIDIA ~5.70%, Microsoft ~5.43%, Amazon ~3.97%, Alphabet Class A ~2.68%) | https://www.ishares.com/us/products/239726/ishares-core-s-p-500-etf/latest-holdings.csv | 2026-12-04 |
| IWM | Expense ratio 0.19% ("Fees as stated in the prospectus") | https://www.ishares.com/us/products/239710/ishares-russell-2000-etf | 2026-12-04 |
| IWM | Fund objective: tracks the Russell 2000 Index, broad U.S. small-cap exposure; ~1,959 holdings | https://www.ishares.com/us/products/239710/ishares-russell-2000-etf | 2026-12-04 |
| IWM | Representative holdings (Glaukos ~0.52%, JFrog ~0.43%, BrightSpring Health ~0.39%, Bright Horizon Energy ~0.38%) | https://www.ishares.com/us/products/239710/ishares-russell-2000-etf/latest-holdings.csv | 2026-12-04 |

**Excluded securities (no usable fetched evidence):** Vanguard VTI and VOO pages returned only page titles, so they are not selected. No individual stock is selected because no official issuer or regulator document supporting a business rationale was fetched.

---

## 6. Validation section (only checks actually run)

- Read the inherited evidence log and confirmed both selected ETFs have fetched issuer pages for expense ratio and fetched holdings files — **passed**.
- Checked allocation arithmetic: 700,000 + 300,000 = 1,000,000 — **passed**.
- Checked security count: 2 ≤ 4 — **passed**.
- Checked that no individual stock is included without fetched rationale evidence — **passed** (none included).
- Checked that no USD conversion or FX rate appears — **passed**.
- Checked that every loss/drawdown percentage is labelled as a hypothetical stress scenario — **passed**.
- No market data, backtest, price check or live trading was run; none is claimed.

---

## 7. Unresolved questions (not asserted in this document)

1. **Tax treatment** of US dividends, capital gains, or withholding for a Hong Kong resident — not verified from an official authority; open question.
2. **Estate / inheritance treatment** of US-situs assets — not verified; open question.
3. **Regulatory or fee rates** (brokerage, platform, stamp duty) — not verified; open question.
4. **Current HKD/USD exchange rate** — not retrieved from an official source; no conversion is stated.
5. **Historical returns or drawdown likelihood** — no dated source was fetched; none is claimed.

---

## 8. Disclaimer

This document is an **educational simulation only**. **No real trades are authorized.** It is not personalized investment advice, not a recommendation, and not an offer to buy or sell any security. All amounts, allocations and loss figures are hypothetical. Investing involves risk, including the possible loss of the amount invested. Before any real decision, consult a licensed professional and verify current fund documents, fees and exchange rates from official sources.
