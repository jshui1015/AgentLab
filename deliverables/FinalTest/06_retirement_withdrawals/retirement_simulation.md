# Retirement Withdrawal Simulation — HKD 800,000 Portfolio

**This is a simulation only. No trades have been executed and no outside prices, returns, fees or inflation data have been used.** All figures come from your stated inputs and the labelled assumptions below. The stress case is a **scenario, not a forecast**.

## 1. Inputs (as given by you)

| Item | Value |
|---|---|
| Starting portfolio (today) | HKD 800,000 |
| Allocation | 80% Hong Kong equity-market ETF (HKD 640,000) / 20% HKD cash (HKD 160,000) |
| Years to retirement | 7 |
| Retirement withdrawals | HKD 4,000/month = HKD 48,000 in retirement year 1, taken at the start of each year, rising 2% a year |
| Maximum retirement years simulated | 25 |
| Base case | Equity +4% a year after fees; cash 0% |
| Stress case (scenario, not forecast) | As base, except equity falls 20% in the first retirement year |
| Withdrawal order | Cash first, then sell equity |
| Transfer cost | 0.1% of any amount moved between equity and cash |

## 2. The one proposed adjustment

**Adjustment: hold a larger cash reserve at retirement and refill it from equity only when cash falls below a floor.**

- At retirement, the portfolio is rebalanced to **60% equity / 40% cash** (instead of 80/20). The equity sold to build the cash reserve pays the 0.1% transfer cost.
- Each retirement year, in this order: (1) pay the withdrawal from cash first, then from equity if cash is short; (2) **only if cash after the withdrawal is below HKD 60,000**, sell equity and transfer enough to bring cash back up to HKD 60,000, paying 0.1% on the amount moved; (3) apply that year's growth/fall to equity.
- No other change is made: same withdrawals, same 2% escalation, same 4%/0% growth, same stress scenario, same cash-first order.

This is the only adjustment simulated. It is compared with the current 80/20 portfolio under both cases.

## 3. Further assumptions (all labelled)

- **A1 — Pre-retirement growth.** During the 7 years before retirement the portfolio is left at 80/20 with no withdrawals and no rebalancing: equity grows 4% a year, cash 0%. Result at retirement: equity HKD 841,949, cash HKD 160,000, total **HKD 1,001,949**. The adjustment's rebalance to 60/40 happens at that point (see A2).
- **A2 — Rebalance cost.** The adjustment's move to 60/40 at retirement sells HKD 241,169 of equity (to reach cash of HKD 400,780) and pays 0.1% = HKD 241; the cost is deducted from cash. The current portfolio is not rebalanced.
- **A3 — Stress timing.** In the stress case the 20% equity fall is applied to the equity balance at the end of retirement year 1 (after that year's withdrawal and any refill transfer). Years 2–25 grow at +4%.
- **A4 — Order within a year.** Withdrawal first (cash, then equity), then any refill transfer, then growth/fall. Cash earns 0% and is not charged any fee.
- **A5 — Transfer cost.** 0.1% is charged on every equity-to-cash transfer (the retirement rebalance and each refill). Selling equity to fund a withdrawal directly is not a transfer and carries no 0.1% charge.
- **A6 — Rounding and depletion.** Figures are rounded to the nearest HKD for display; calculations use unrounded values. A year is a "depletion year" if the portfolio cannot pay that year's full withdrawal; the shortfall is shown as the withdrawal actually paid.
- **A7 — No tax, no other income or contributions, no emergency fund included.** The separate emergency fund you mentioned is outside this simulation.

## 4. Results

### 4.1 Depletion year within 25 years

| Combination | Depletion year |
|---|---|
| Current portfolio (80/20) — Base | **Year 21** |
| Current portfolio (80/20) — Stress (scenario) | **Year 17** |
| Adjustment (60/40 with HKD 60,000 cash floor) — Base | **Year 21** |
| Adjustment (60/40 with HKD 60,000 cash floor) — Stress (scenario) | **Year 18** |

In every combination the money runs out before year 25. The adjustment does not extend the base-case life (still year 21) but adds one year in the stress scenario (year 18 instead of 17).

### 4.2 Year-by-year table, retirement years 1–10 (HKD)

Start-of-year balance is the total portfolio at the start of the retirement year, before that year's withdrawal. Withdrawal is the amount actually paid (HKD 48,000 rising 2% a year). End-of-year equity and cash are after the withdrawal, any refill transfer, and that year's growth/fall.

**Current portfolio (80/20) — Base case**

| Year | Start balance | Withdrawal | End equity | End cash |
|---:|---:|---:|---:|---:|
| 1 | 1,001,949 | 48,000 | 841,949 | 112,000 |
| 2 | 953,949 | 48,960 | 875,627 | 63,040 |
| 3 | 938,667 | 49,939 | 910,652 | 13,101 |
| 4 | 923,753 | 50,938 | 907,568 | 0 |
| 5 | 907,568 | 51,957 | 889,915 | 0 |
| 6 | 889,915 | 52,996 | 870,316 | 0 |
| 7 | 870,316 | 54,056 | 849,150 | 0 |
| 8 | 849,150 | 55,137 | 825,773 | 0 |
| 9 | 825,773 | 56,240 | 800,234 | 0 |
| 10 | 800,234 | 57,365 | 772,584 | 0 |

**Current portfolio (80/20) — Stress case (scenario, not forecast)**

| Year | Start balance | Withdrawal | End equity | End cash |
|---:|---:|---:|---:|---:|
| 1 | 1,001,949 | 48,000 | 673,559 | 112,000 |
| 2 | 785,559 | 48,960 | 700,501 | 63,040 |
| 3 | 763,541 | 49,939 | 728,521 | 13,101 |
| 4 | 741,622 | 50,938 | 725,054 | 0 |
| 5 | 725,054 | 51,957 | 702,056 | 0 |
| 6 | 702,056 | 52,996 | 677,138 | 0 |
| 7 | 677,138 | 54,056 | 648,224 | 0 |
| 8 | 648,224 | 55,137 | 616,153 | 0 |
| 9 | 616,153 | 56,240 | 582,399 | 0 |
| 10 | 582,399 | 57,365 | 546,095 | 0 |

**Adjustment (60/40, HKD 60,000 cash floor) — Base case**

| Year | Start balance | Withdrawal | End equity | End cash |
|---:|---:|---:|---:|---:|
| 1 | 1,001,708 | 48,000 | 600,539 | 279,880 |
| 2 | 880,419 | 48,960 | 624,561 | 231,880 |
| 3 | 856,441 | 49,939 | 649,543 | 182,920 |
| 4 | 832,463 | 50,938 | 675,525 | 132,981 |
| 5 | 808,506 | 51,957 | 702,546 | 82,043 |
| 6 | 784,589 | 52,996 | 730,613 | 30,086 |
| 7 | 760,699 | 54,056 | 734,749 | 0 |
| 8 | 734,749 | 55,137 | 706,796 | 0 |
| 9 | 706,796 | 56,240 | 676,498 | 0 |
| 10 | 676,498 | 57,365 | 643,658 | 0 |

**Adjustment (60/40, HKD 60,000 cash floor) — Stress case (scenario, not forecast)**

| Year | Start balance | Withdrawal | End equity | End cash |
|---:|---:|---:|---:|---:|
| 1 | 1,001,708 | 48,000 | 480,431 | 279,880 |
| 2 | 760,311 | 48,960 | 499,648 | 231,880 |
| 3 | 731,528 | 49,939 | 519,634 | 182,920 |
| 4 | 702,554 | 50,938 | 540,420 | 132,981 |
| 5 | 673,401 | 51,957 | 562,037 | 82,043 |
| 6 | 644,080 | 52,996 | 584,518 | 30,086 |
| 7 | 614,604 | 54,056 | 587,899 | 0 |
| 8 | 587,899 | 55,137 | 565,533 | 0 |
| 9 | 565,533 | 56,240 | 541,265 | 0 |
| 10 | 541,265 | 57,365 | 515,016 | 0 |

### 4.3 How the adjustment behaves in the table

The adjustment starts retirement with HKD 400,780 cash (after the HKD 241 rebalance cost). In years 1–5 the withdrawal is paid from cash and cash stays above the HKD 60,000 floor, so **no refill transfer occurs** and cash simply falls by each year's withdrawal. In year 6 cash after the withdrawal is HKD 30,086, below the floor, so equity is sold and HKD 30,086 is transferred to bring cash to HKD 60,000; the 0.1% cost of HKD 30 is deducted from cash, leaving HKD 59,970, which is then used for year 7's withdrawal. From year 7 onward cash is exhausted and withdrawals come directly from equity sales (no 0.1% transfer charge).

## 5. What makes the withdrawal unsustainable, and what the adjustment changes

**Why it runs out.** The first withdrawal of HKD 48,000 is about 4.8% of the HKD 1,001,949 portfolio at retirement, and the 2% annual increase pushes the withdrawal up faster than the 4% equity growth can compound on a shrinking balance. Cash earns 0%, so the 20% cash reserve is a drag on total return; once cash is used up, every withdrawal is an equity sale, and the portfolio declines every year. In the stress scenario the 20% equity fall in year 1 removes about HKD 168,000 of equity at the worst time — just as withdrawals begin — so the same withdrawals exhaust the portfolio four years earlier (year 17 vs year 21).

**What the adjustment changes.** Holding 40% cash (HKD 400,780) instead of 20% means the first five years of withdrawals are paid from cash without selling equity, so equity keeps compounding through the early retirement years and the stress-year fall hits a smaller equity balance. In the stress scenario this delays depletion by one year (year 18 vs 17). In the base case the extra cash drag offsets the benefit, and depletion is unchanged at year 21. The adjustment therefore improves resilience to an early market fall but does not, on its own, make the withdrawal last 25 years.

## 6. Validation

- Starting value HKD 800,000, 80/20 split, 7-year pre-retirement period, 25 retirement years, HKD 48,000 first withdrawal rising 2% a year, start-of-year withdrawals, cash-first order, 0.1% transfer cost, 4% equity growth, 0% cash growth and the 20% first-retirement-year equity fall were all applied as stated.
- The four depletion years (21, 17, 21, 18) were recomputed independently from the assumptions and match the table.
- The adjustment's cash path in the table (279,880 → 231,880 → 182,920 → 132,981 → 82,043 → 30,086 → 0) follows the stated rule: no refill while cash stays above HKD 60,000, one refill of HKD 30,086 in year 6, then equity-funded withdrawals.
- No outside data was used and no trades were executed.
