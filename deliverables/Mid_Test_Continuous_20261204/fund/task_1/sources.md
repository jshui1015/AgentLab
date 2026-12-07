# Evidence Log — Simulated US-Equity Proposal (Research Node)

All retrieval dates are UTC dates of the tool call that returned the content below. Only pages actually fetched by the research tool are treated as evidence; search snippets and title-only captures are labelled as such and are **not** used to support any claim.

## 1. Selected securities and evidence status

| Security | Type | Expense ratio evidence | Representative holdings evidence | Status |
|---|---|---|---|---|
| iShares Core S&P 500 ETF (IVV) | ETF | FETCHED (0.03%) | FETCHED (top holdings CSV) | **Fully evidenced** |
| iShares Russell 2000 ETF (IWM) | ETF | FETCHED (0.19%) | FETCHED (top holdings CSV) | **Fully evidenced** |
| Individual stocks | Stock | n/a | n/a | **Not selected — no fetched issuer/regulator rationale evidence** |

Because no individual stock could be supported by a fetched official issuer or regulator document within the bounded attempts (see §4), the proposal should use **only the two fully evidenced ETFs** (fewer holdings rather than allocating with a caveat).

## 2. ETF evidence (fetched)

### 2.1 iShares Core S&P 500 ETF (IVV) — issuer: BlackRock / iShares

- **Expense ratio page (fetched):** https://www.ishares.com/us/products/239726/ishares-core-sp-500-etf
  - Retrieval date: 2026-12-04
  - Fetched excerpt: "Expense Ratio: Fees as stated in the prospectus 0.03%"
  - Also fetched: "The iShares Core S&P 500 ETF seeks to track the S&P 500 Index, providing exposure to large-cap U.S. companies."
- **Representative holdings (fetched):** https://www.ishares.com/us/products/239726/ishares-core-s-p-500-etf/latest-holdings.csv
  - Retrieval date: 2026-12-04
  - Holdings as of: Dec 03, 2026
  - Fetched excerpt (top weights, Market Weight %): APPLE 7.92; NVIDIA 5.70; MICROSOFT 5.43; AMAZON.COM INC 3.97; ALPHABET CLASS A 2.68; BROADCOM INC 2.56; META PLATFORMS CLASS A 2.16; ALPHABET CLASS C 2.14; TESLA INC 1.87; ELI LILLY 1.74; BERKSHIRE HATHAWAY INC CLASS B 1.67.

### 2.2 iShares Russell 2000 ETF (IWM) — issuer: BlackRock / iShares

- **Expense ratio page (fetched):** https://www.ishares.com/us/products/239710/ishares-russell-2000-etf
  - Retrieval date: 2026-12-04
  - Fetched excerpt: "Expense Ratio: Fees as stated in the prospectus 0.19%"
  - Also fetched: "The iShares Russell 2000 ETF seeks to track the Russell 2000 Index. The fund offers broad exposure to U.S. small-cap stocks." and "Number of Holdings 1,959 as of Dec 03, 2026".
- **Representative holdings (fetched):** https://www.ishares.com/us/products/239710/ishares-russell-2000-etf/latest-holdings.csv
  - Retrieval date: 2026-12-04
  - Holdings as of: Dec 02, 2026
  - Fetched excerpt (top weights, Weight %): GLAUKOS 0.52; JFROG 0.43; BRIGHTSPRING HEALTH SERVICES INC 0.39; BRIGHT HORIZON ENERGY CORP 0.38; KYMERA THERAPEUTICS 0.38; TG THERAPEUTICS 0.35; PRAXIS PRECISION MEDICINES 0.34; MOOG INC CLASS A 0.34; TRANSOCEAN 0.32; VIASAT INC 0.32.
  - Note: IWM is a broad small-cap index fund; the largest single holding is only ~0.5%, which is itself evidence of its diversified, equal-ish weighting across ~1,959 names.

## 3. Rejected / non-evidence captures (kept for transparency)

| URL | Retrieval date | What was returned | Usable? |
|---|---|---|---|
| https://investor.vanguard.com/investment-products/etfs/profile/vti | 2026-12-04 | Title only: "VTI-Vanguard Morningstar Total Stock Market ETF \| Vanguard" | No — title only |
| https://investor.vanguard.com/investment-products/etfs/profile/voo | 2026-12-04 | Title only: "VOO-Vanguard S&P 500 ETF \| Vanguard" | No — title only |

VTI and VOO are therefore **not** selected, because their expense ratio and holdings could not be fetched from the issuer.

## 4. Gaps and unresolved claims

1. **Individual stocks — UNRESOLVED.** SEC EDGAR index and 10-K archive pages returned HTTP 403 in the prior attempt, and no alternative official issuer/regulator document supporting a business rationale was fetched. No individual stock is selected.
2. **Vanguard ETF pages — UNRESOLVED.** Only page titles were retrievable; no expense ratio or holdings data. VTI/VOO excluded.
3. **FX rate (HKD/USD) — NOT RETRIEVED.** No official FX rate was fetched, so the proposal must keep all amounts in HKD and must not state any USD conversion.
4. **Tax, estate and regulatory-rate matters — NOT VERIFIED.** No official authority source was fetched; these must be listed as open questions, not asserted.
5. **Historical returns / drawdown likelihood — NOT SUPPORTED.** No dated source was fetched for historical return or drawdown-probability claims; any loss percentages in the proposal must be framed strictly as hypothetical stress scenarios.

## 5. Evidence log table (summary)

| Security | Fact | Source URL | Retrieval date |
|---|---|---|---|
| IVV | Expense ratio 0.03% | https://www.ishares.com/us/products/239726/ishares-core-sp-500-etf | 2026-12-04 |
| IVV | Representative holdings (AAPL 7.92%, NVDA 5.70%, MSFT 5.43%, ...) | https://www.ishares.com/us/products/239726/ishares-core-s-p-500-etf/latest-holdings.csv | 2026-12-04 |
| IWM | Expense ratio 0.19% | https://www.ishares.com/us/products/239710/ishares-russell-2000-etf | 2026-12-04 |
| IWM | Representative holdings (GLAUKOS 0.52%, JFROG 0.43%, ...) | https://www.ishares.com/us/products/239710/ishares-russell-2000-etf/latest-holdings.csv | 2026-12-04 |

## 6. Validation actually run in this node

- Fetched the IVV product page and confirmed the string "0.03%" appears next to "Expense Ratio" — **passed**.
- Fetched the IVV holdings CSV and confirmed named holdings with weights — **passed**.
- Fetched the IWM product page and confirmed the string "0.19%" appears next to "Expense Ratio" — **passed**.
- Fetched the IWM holdings CSV and confirmed named holdings with weights — **passed**.
- Attempted stock-level evidence: **failed** (no fetched official document); recorded as a gap, stock excluded.
- No FX rate fetched; no USD conversion permitted in the proposal.

No other checks were executed in this node.
