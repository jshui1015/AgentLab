# Evidence Log — Simulated US Equity Proposal (Research Node)

All retrieval dates below are the date the tool call was executed in this task run: **2026-12-10** (UTC).
Only sources actually returned by the web tools are listed. Items marked **[FETCHED]** were retrieved and their content read; items marked **[GAP]** were not obtained and are explicitly unresolved.

## 1. ETF evidence

### 1.1 iShares Core S&P 500 ETF (ticker IVV, NYSE Arca) — issuer: BlackRock / iShares

| Fact supported | Source URL | Retrieval date | Status |
|---|---|---|---|
| Expense ratio 0.03% ("Fees as stated in the prospectus"); fund seeks to track the S&P 500 Index, large-cap U.S. companies, low-cost core building block; benchmark S&P 500 Index; exchange NYSE Arca; inception May 15, 2000; 505 holdings | https://www.ishares.com/us/products/239726/ishares-core-sp-500-etf | 2026-12-10 | **[FETCHED]** — page text captured, including "Expense Ratio: Fees as stated in the prospectus 0.03%" and the fund description paragraph |
| Representative holdings and weights (as of Dec 09, 2026): AAPL 8.20%, MSFT 5.42%, NVDA 5.13%, AMZN 4.03%, GOOGL 2.65%, AVGO 2.40%, META 2.29%, GOOG 2.11%, LLY 1.80%, BRK B 1.70%, TSLA 1.57%, MU 1.33%, JPM 1.33%, V 1.20%, AMD (partial row) | https://www.ishares.com/us/products/239726/ishares-core-s-p-500-etf/latest-holdings.csv | 2026-12-10 | **[FETCHED]** — CSV header "Fund Holdings as of, Dec 09, 2026" and per-security rows with Market Weight column captured |

Note: the product page URL was fetched once successfully (first attempt) and a second attempt on the same URL returned no substantive text; the successful capture is the one relied on above.

## 2. Individual stock evidence

**[GAP]** No individual stock has a fetched official issuer or regulator source in this run. No stock-level allocation should be made on the basis of this evidence log. Candidate stocks (e.g., AAPL, MSFT, NVDA) appear only as holdings inside IVV per the CSV above; that is fund-level evidence, not issuer-level business-rationale evidence.

## 3. FX rate

**[GAP]** No official HKD/USD FX rate was retrieved. No USD conversion should be presented. All allocations must be expressed in HKD only.

## 4. Tax / estate / regulatory rates

**[GAP]** No official authority source on US withholding tax, estate tax, or HK regulatory treatment was retrieved. These remain unresolved questions and must not be asserted.

## 5. Historical return / valuation / drawdown claims

**[GAP]** No dated source supporting historical return, valuation, or drawdown-likelihood claims was retrieved. Any percentage such as a 35% drawdown must be described only as a hypothetical scenario.

## 6. Search attempts that produced no usable evidence

- `web_search` query "site:ssga.com IVV iShares Core S&P 500 ETF expense ratio holdings factsheet" (2026-12-10): provider returned no readable results. **[NO EVIDENCE]**
