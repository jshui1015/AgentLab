# Evidence Log — Semiconductor Industry Outlook (End-2026 Perspective)

Research node deliverable. All retrieval dates are the date the tool call was executed in this task run: **2026-12-10** (UTC).
Only sources actually returned by the web tools are listed. Status labels:
- **[FETCHED]** — page retrieved and substantive text read; the quoted/paraphrased fact is taken from the retrieved text.
- **[SNIPPET]** — only a search-result snippet was returned; not read in full; used only as a discovery pointer, not as a standalone factual basis.
- **[GAP]** — no usable source obtained; the claim is explicitly unresolved and must not be asserted as fact in the deck.

---

## 1. Market size / growth

| Fact supported | Source | URL | Date | Status |
|---|---|---|---|---|
| Global semiconductor sales were **$182.7B in October 2026**, +5.9% MoM vs September 2026 ($172.6B) and **+149.9% YoY** vs October 2025 ($73.1B); market grew for the **20th consecutive month**; WSTS Autumn 2026 forecast: **$1.8 trillion in 2026** (+126.6%) and **>$2.6 trillion in 2027**; regional YoY growth October: Americas +209.6%, Asia Pacific/All Other +137.6%, China +115.1%, Europe +108.7%, Japan +84.0% | Semiconductor Industry Association (SIA) press release, Dec 4, 2026 | https://www.semiconductors.org/global-semiconductor-sales-increase-5-9-month-to-month-in-october/ | 2026-12-10 | **[FETCHED]** — full press release text captured, including the WSTS forecast sentence and regional figures |
| 2025 annual sales reached a record **$791.7B, +25.6%**, driven largely by AI hardware (per SIA); logic was the largest product category at **$301.9B**, memory **$223.1B**; regional growth 2025: Asia Pacific +45.0%, Americas +30.5%, China +17.3%, Europe +6.3%, Japan −4.7%; industry projected to reach roughly **$1 trillion in 2026** | Wikipedia "Semiconductor industry" (secondary; cites SIA) | https://en.wikipedia.org/wiki/Semiconductor_industry | 2026-12-10 | **[FETCHED]** — article body text captured; note the article carries an "needs to be updated (April 2026)" banner and is a secondary source; the $1T-2026 figure here is superseded by the SIA/WSTS $1.8T-2026 figure above |
| Historical anchor: 2017 global sales **$412.2B, +21.6%**; memory was largest category at $124.0B (+61.5%), DRAM +76.8%, NAND +47.5%; logic $102.2B | SIA press release, Feb 5, 2018 | https://www.semiconductors.org/annual-semiconductor-sales-increase-21.6-percent-top-400-billion-for-first-time/ | 2026-12-10 | **[FETCHED]** — full press release text captured; used only as a historical cycle reference |

**Source limitation:** SIA/WSTS figures are industry-association aggregates based on member-reported data (SIA states it represents 99% of the U.S. industry by revenue and nearly two-thirds of non-U.S. chip firms). The +149.9% YoY and +126.6% 2026 growth rates are extraordinary and should be treated as reported aggregates, not independently audited. The Wikipedia article is secondary and flagged as needing updating.

---

## 2. AI / data-center demand

| Fact supported | Source | URL | Date | Status |
|---|---|---|---|---|
| AI hardware demand drove the 2025 record sales (+25.6%) per SIA; logic (incl. AI accelerators/GPUs) was the largest product category at $301.9B in 2025 | Wikipedia "Semiconductor industry" (secondary; cites SIA) | https://en.wikipedia.org/wiki/Semiconductor_industry | 2026-12-10 | **[FETCHED]** — body text captured |
| HBM (High Bandwidth Memory) is a high-value, high-performance memory that vertically interconnects multiple DRAM chips to dramatically increase data-processing speed vs conventional DRAM; six generations HBM→HBM4; surging AI demand and data-center power consumption are driving need for higher-bandwidth, more power-efficient memory | SK hynix press release, Sep 12, 2025 | https://news.skhynix.com/sk-hynix-completes-worlds-first-hbm4-development-and-readies-mass-production/ | 2026-12-10 | **[FETCHED]** — full press release text captured, including the HBM definition footnote and bandwidth footnote |
| HBM4: bandwidth doubled via 2,048 I/O terminals (2× prior gen), power efficiency improved >40%, operating speed >10 Gbps vs JEDEC 8 Gbps standard; SK hynix expects up to 69% AI service performance improvement; uses Advanced MR-MUF process and 1bnm (5th-gen 10nm-class) process | SK hynix press release, Sep 12, 2025 | https://news.skhynix.com/sk-hynix-completes-worlds-first-hbm4-development-and-readies-mass-production/ | 2026-12-10 | **[FETCHED]** — same page |

**Source limitation:** The AI-demand evidence is qualitative/company-sourced (SK hynix is a supplier with a commercial interest in HBM). No independent third-party quantification of AI/data-center semiconductor spend (e.g., a hyperscaler capex table or a market-research estimate) was retrieved. See §9 gaps.

---

## 3. Memory cycles (HBM and conventional DRAM/NAND)

| Fact supported | Source | URL | Date | Status |
|---|---|---|---|---|
| Memory was the largest and fastest-growing category in the 2017 up-cycle: $124.0B (+61.5%), DRAM +76.8%, NAND +47.5% — illustrating the amplitude of memory cycles | SIA press release, Feb 5, 2018 | https://www.semiconductors.org/annual-semiconductor-sales-increase-21.6-percent-top-400-billion-for-first-time/ | 2026-12-10 | **[FETCHED]** — full text captured |
| Memory products totaled **$223.1B in 2025** (second-largest category after logic) | Wikipedia "Semiconductor industry" (secondary; cites SIA) | https://en.wikipedia.org/wiki/Semiconductor_industry | 2026-12-10 | **[FETCHED]** — body text captured |
| SK hynix is one of the "Big Three" memory makers (with Samsung and Micron); FY2025 revenue ₩97.15T (~US$72.49B), operating income ₩47.21T (~US$35.22B), net income ₩42.95T (~US$32.05B); major customers include Nvidia, Microsoft, Apple; products DRAM (incl. HBM), NAND flash, SSDs | Wikipedia "SK Hynix" (secondary) | https://en.wikipedia.org/wiki/SK_Hynix | 2026-12-10 | **[FETCHED]** — infobox and body text captured |
| HBM4 development/mass-production readiness and technical specs (see §2) | SK hynix press release, Sep 12, 2025 | https://news.skhynix.com/sk-hynix-completes-worlds-first-hbm4-development-and-readies-mass-production/ | 2026-12-10 | **[FETCHED]** |

**Source limitation:** No first-party DRAM/NAND contract-price series (e.g., TrendForce/DRAMeXchange) was retrieved, so the deck must not assert specific 2026 memory price levels or a precise "cycle peak/trough" date. The 2017 figures are historical and used only to illustrate cycle amplitude. Conventional (non-HBM) memory supply/demand balance for 2026 is a **[GAP]**.

---

## 4. Foundry — advanced and mature nodes

| Fact supported | Source | URL | Date | Status |
|---|---|---|---|---|
| TSMC holds approximately **70% of the global foundry market**; world's largest non-US company by market cap as of June 30, 2026; main supplier for Nvidia, Apple, Broadcom, Qualcomm; grew rapidly due to the AI boom; its role as a supply-chain bottleneck raises concern that a disruption could cause another worldwide chip shortage; FY2025 revenue NT$3.81T (~US$122.21B), operating income NT$1.94T (~US$62.24B), net income NT$1.72T (~US$55.12B); production 15.02M 12-inch-equivalent wafers (2025); services include contract wafer fabrication, photomask, advanced packaging and testing | Wikipedia "TSMC" (secondary) | https://en.wikipedia.org/wiki/TSMC | 2026-12-10 | **[FETCHED]** — infobox and body text captured |
| Foundry/fab process: fabrication is a multi-step photolithographic and physico-chemical process (thermal oxidation, thin-film deposition, ion implantation, etching) on silicon wafers; advanced-node fabrication can take up to ~15 weeks (11–13 weeks industry average); equipment makers include ASML, Applied Materials, Tokyo Electron, Lam Research; dies are then assembled and packaged | Wikipedia "Semiconductor device fabrication" (secondary) | https://en.wikipedia.org/wiki/Semiconductor_device_fabrication | 2026-12-10 | **[FETCHED]** — body text captured |
| Process-node roadmap context: 3nm (2022), 2nm (2025), 1nm (~2027 future) — used only to explain what "advanced node" means | Wikipedia "Semiconductor industry" (secondary) | https://en.wikipedia.org/wiki/Semiconductor_industry | 2026-12-10 | **[FETCHED]** — navbox/roadmap text captured |

**Source limitation:** No TSMC quarterly earnings release or CoWoS/advanced-packaging capacity figure was retrieved (a direct TSMC IR fetch was not attempted within budget; a targeted search returned no readable results). **Mature-node (legacy) foundry pricing, utilization and China capacity dynamics for 2026 are a [GAP]** — the deck must frame mature-node commentary as analytical judgment, not sourced fact.

---

## 5. Semiconductor equipment

| Fact supported | Source | URL | Date | Status |
|---|---|---|---|---|
| ASML is the world's **only commercial manufacturer of EUV lithography machines**, required to make the most advanced chips; largest supplier to the semiconductor industry; FY2025 revenue €32.7B, operating income €11.3B, net income €9.61B; ~44,175 employees (2025); network of nearly 5,000 direct suppliers; market cap ~US$515B as of Nov 2026 (Europe's largest tech company); the U.S. government imposed increasingly stringent controls on ASML's equipment sales to China during the 2010s–2020s | Wikipedia "ASML" (secondary) | https://en.wikipedia.org/wiki/ASML | 2026-12-10 | **[FETCHED]** — infobox and body text captured |
| Equipment makers named in the fab process: ASML, Applied Materials, Tokyo Electron, Lam Research | Wikipedia "Semiconductor device fabrication" (secondary) | https://en.wikipedia.org/wiki/Semiconductor_device_fabrication | 2026-12-10 | **[FETCHED]** |

**Source limitation:** No WSTS/SEMI equipment-spend (WFE) dollar figure for 2026 was retrieved. The equipment segment's revenue sizing and 2026 book-to-bill are a **[GAP]**; the deck should describe equipment as a high-concentration, EUV-gated oligopoly (supported) without asserting a specific WFE market size.

---

## 6. Materials

| Fact supported | Source | URL | Date | Status |
|---|---|---|---|---|
| Fabrication requires wafers (typically pure single-crystal silicon), high-purity source chemicals, thin-film deposition and etching materials, and large amounts of liquid nitrogen; the industry relies on a complex supply chain to provide wafers, high-purity source chemicals and processing equipment (historically vertically integrated, now outsourced) | Wikipedia "Semiconductor device fabrication" and "Semiconductor industry" (secondary) | https://en.wikipedia.org/wiki/Semiconductor_device_fabrication ; https://en.wikipedia.org/wiki/Semiconductor_industry | 2026-12-10 | **[FETCHED]** — body text captured |

**Source limitation:** No first-party materials-market sizing (e.g., SEMI materials market report) or specific supplier concentration data (e.g., photoresist, CMP slurry, ultra-pure chemicals, wafers) was retrieved. **Materials segment sizing and supplier-share figures are a [GAP]**; the deck must treat materials as a structurally important but under-quantified segment and label any sizing as an assumption.

---

## 7. Packaging / assembly / OSAT

| Fact supported | Source | URL | Date | Status |
|---|---|---|---|---|
| After fabrication, dies are separated (die singulation / wafer dicing) and undergo further **assembly and packaging**; TSMC offers advanced packaging and testing as a service | Wikipedia "Semiconductor device fabrication" and "TSMC" (secondary) | https://en.wikipedia.org/wiki/Semiconductor_device_fabrication ; https://en.wikipedia.org/wiki/TSMC | 2026-12-10 | **[FETCHED]** — body text captured |
| HBM itself is a packaging-intensive product: multiple DRAM dies vertically stacked and interconnected, using Advanced MR-MUF (Mass Reflow Molded Underfill) to inject protective material between stacked chips — illustrating that advanced packaging is a value-add step, not a commodity | SK hynix press release, Sep 12, 2025 | https://news.skhynix.com/sk-hynix-completes-worlds-first-hbm4-development-and-readies-mass-production/ | 2026-12-10 | **[FETCHED]** — MR-MUF footnote captured |

**Source limitation:** No OSAT market-share data (e.g., ASE, Amkor) or CoWoS capacity figure was retrieved. **OSAT segment sizing and vendor shares are a [GAP]**; the deck should describe packaging as increasingly value-accretive (supported by the HBM/MR-MUF and TSMC advanced-packaging evidence) without asserting OSAT market size.

---

## 8. Export controls / geopolitics

| Fact supported | Source | URL | Date | Status |
|---|---|---|---|---|
| On Nov 16, 2026 the U.S. Department of Commerce published an **interim final rule to address remote access to advanced semiconductors**; SIA welcomed the formal rescission of the Biden-era AI Diffusion Rule and described the new rule as a "more targeted approach," noting entities can leverage super-intelligence (SI) compute without physical access to controlled hardware; SIA said it is still evaluating the impact | SIA statement, Nov 16, 2026 | https://www.semiconductors.org/sia-statement-on-new-export-control-rule-to-address-remote-access-to-advanced-semiconductors/ | 2026-12-10 | **[FETCHED]** — full statement text captured |
| The U.S. government imposed increasingly stringent controls on ASML's semiconductor-equipment sales to China during the 2010s–2020s, citing national security and protection of advanced technology | Wikipedia "ASML" (secondary) | https://en.wikipedia.org/wiki/ASML | 2026-12-10 | **[FETCHED]** — body text captured |
| SIA Board (Dec 4, 2026) urged Congress to extend the **Advanced Manufacturing Investment Credit (AMIC)**; a Nov 21, 2026 release notes bipartisan legislation (S.5809, Cornyn/Kelly) to extend AMIC for five years, currently set to expire | SIA Latest News index (headline + summary text) | https://www.semiconductors.org/news-events/latest-news/ | 2026-12-10 | **[FETCHED]** — index page summary text captured (headline-level; full releases not individually fetched) |

**Source limitation:** The SIA statement is an industry-association advocacy view, not a neutral legal analysis; the exact scope of the Nov 2026 interim final rule (which chips, which countries, thresholds) was not retrieved. **China retaliation measures and non-U.S. export-control regimes (e.g., Netherlands, Japan, China) for 2026 are a [GAP]**.

---

## 9. Capital intensity / cyclicality

| Fact supported | Source | URL | Date | Status |
|---|---|---|---|---|
| The semiconductor industry features "continuous growth but in a **cyclical pattern** with high market fluctuation over the short run"; the 20-year annual average growth is on the order of **13%**, accompanied by above-average volatility and "significant if not dramatic cyclical swings" | Wikipedia "Semiconductor industry" (secondary) | https://en.wikipedia.org/wiki/Semiconductor_industry | 2026-12-10 | **[FETCHED]** — body text captured |
| Capital intensity illustration: TSMC FY2025 total assets NT$7.93T vs revenue NT$3.81T; ASML total assets €50.6B vs revenue €32.7B; SK hynix total assets ₩194.97T vs revenue ₩97.15T — all capital-heavy balance sheets | Wikipedia "TSMC", "ASML", "SK Hynix" (secondary) | https://en.wikipedia.org/wiki/TSMC ; https://en.wikipedia.org/wiki/ASML ; https://en.wikipedia.org/wiki/SK_Hynix | 2026-12-10 | **[FETCHED]** — infobox figures captured |
| The industry was historically vertically integrated and has progressively outsourced wafer supply, chemicals, equipment and assembly — a structural shift that concentrates capital in foundries and memory makers | Wikipedia "Semiconductor industry" (secondary) | https://en.wikipedia.org/wiki/Semiconductor_industry | 2026-12-10 | **[FETCHED]** — body text captured |

**Source limitation:** No capex-to-sales ratio series, fab construction cost figure, or depreciation schedule was retrieved. **Specific 2026 industry capex dollar figures are a [GAP]**; the deck should use the qualitative cyclicality statement (sourced) and label any capex-intensity numbers as assumptions.

---

## 10. Search attempts that produced no usable evidence

- `web_search` "SIA global semiconductor sales October 2026 $182.7 billion WSTS forecast" (2026-12-10): provider returned no readable results. **[NO EVIDENCE]** — the underlying fact was instead obtained by fetching the SIA release directly (§1).
- `web_search` "TSMC Q3 2026 results advanced node N2 CoWoS capacity revenue" (2026-12-10): provider returned no readable results. **[NO EVIDENCE]** — TSMC facts obtained via the Wikipedia TSMC page instead (§4).
- `fetch_url` https://en.wikipedia.org/wiki/Semiconductor_equipment (2026-12-10): HTTP 404. **[NO EVIDENCE]** — equipment facts obtained via ASML and fabrication pages instead (§5).
- `web_search` "SK hynix HBM 2026 earnings results record revenue high bandwidth memory" (2026-12-10): returned only Wikipedia snippets (SK Hynix, Samsung, etc.). **[SNIPPET]** — used only to discover the SK hynix Wikipedia page and the SK hynix newsroom HBM4 release, both of which were then fetched.

---

## 11. Consolidated evidence gaps (must not be asserted as fact in the deck)

1. **AI/data-center spend quantification** — no hyperscaler capex table or independent AI-semiconductor market-size estimate retrieved.
2. **Conventional DRAM/NAND 2026 price and supply/demand balance** — no contract-price series retrieved.
3. **Mature-node foundry pricing, utilization, and China legacy-capacity dynamics for 2026** — no source retrieved.
4. **Equipment (WFE) market size and 2026 book-to-bill** — no SEMI/WSTS equipment figure retrieved.
5. **Materials market size and supplier-share data** (photoresist, CMP slurry, wafers, ultra-pure chemicals) — no source retrieved.
6. **OSAT market size and vendor shares** (ASE, Amkor, etc.) and CoWoS capacity — no source retrieved.
7. **Exact scope of the Nov 2026 U.S. interim final rule** (chips/countries/thresholds) and non-U.S. export-control regimes — not retrieved.
8. **2026 industry capex dollar figures and capex-to-sales ratios** — not retrieved.
9. **Valuation multiples** for any segment or company — no market-data source retrieved; the deck must not present P/E or EV/EBITDA figures as sourced facts.

Where the deck needs these, it must label them explicitly as **assumptions** or **scenario inputs**, not empirical claims.

---

## 12. Source-quality notes

- **First-party / primary:** SIA press releases (Oct 2026 sales, Nov 2026 export-control statement, Dec 2026 AMIC letter headline, 2018 historical release); SK hynix newsroom (HBM4). These are the strongest sources and are used for the deck's key factual claims.
- **Secondary:** Wikipedia articles (Semiconductor industry, TSMC, ASML, SK Hynix, Semiconductor device fabrication). Used for structural/definitional facts and company financials where no first-party page was fetched; flagged as secondary and, for the industry article, as needing updating.
- **Advocacy:** SIA statements reflect the U.S. industry association's position and should be read as such.
- **Not used as evidence:** search-result snippets (labeled [SNIPPET]) were used only to discover URLs that were then fetched.
