# Sources and Evidence Log — AI-Writing Detector Reliability Fact-Check

Research node: `research_evidence`. Purpose: record credible evidence on whether AI-writing detectors can reliably determine whether a university student's assignment was written by AI, for use by the fact-check article (`ai_detector_fact_check.md`).

**Method note.** Web search and fetch budgets were limited (4 searches, 5 fetches). Search providers (Bing/DuckDuckGo/Wikipedia backends) returned no usable results for most queries, so evidence was gathered mainly by fetching known arXiv abstract pages. Each entry below is labelled **[FETCHED]** (page content actually retrieved and quoted/paraphrased) or **[SNIPPET]** (search-result snippet only, not verified). Evidence gaps are listed at the end.

---

## 1. Peer-reviewed / preprint studies

### 1.1 Liang et al. (2023) — GPT detectors biased against non-native English writers **[FETCHED]**
- URL: https://arxiv.org/abs/2304.02819
- Citation: Liang, W., Yuksekgonul, M., Mao, Y., Wu, E., & Zou, J. (2023). *GPT detectors are biased against non-native English writers.* arXiv:2304.02819 (v3, 10 Jul 2023). Published version noted on the page (DOI 10.48550/arXiv.2304.02819).
- Key findings (from abstract, fetched):
  - Evaluated several widely used GPT detectors on writing samples from native and non-native English writers.
  - Detectors "consistently misclassify non-native English writing samples as AI-generated, whereas native writing samples are accurately identified."
  - Simple prompting strategies can both mitigate the bias and **bypass** detectors — i.e., detectors are also evadable.
  - Authors caution against use in evaluative/educational settings because detectors may penalize non-native English speakers.
- Relevance: Direct evidence of systematic false positives for non-native writers; also evidence of evasion (false negatives) via paraphrasing/prompting.

### 1.2 Weber-Wulff et al. (2023) — Testing of Detection Tools for AI-Generated Text **[FETCHED]**
- URL: https://arxiv.org/abs/2306.15666
- Citation: Weber-Wulff, D., Anohina-Naumeca, A., Bjelobaba, S., Foltýnek, T., Guerrero-Dib, J., Popoola, O., Šigut, P., & Waddington, L. (2023). *Testing of Detection Tools for AI-Generated Text.* International Journal for Educational Integrity 19, 26 (2023). DOI: 10.1007/s40979-023-00146-z. Preprint arXiv:2306.15666.
- Key findings (from abstract, fetched):
  - Tested 12 publicly available tools plus two commercial systems (Turnitin and PlagiarismCheck) widely used in academia.
  - Conclusion: available detection tools are "neither accurate nor reliable" and have a main bias toward classifying output as human-written rather than detecting AI-generated text (i.e., false negatives dominate).
  - Content obfuscation techniques "significantly worsen the performance of tools."
  - Described as one of the most comprehensive tests to date, with rigorous methodology and broad tool coverage.
- Relevance: Strongest independent benchmark-style evaluation; covers vendor tools (Turnitin) and obfuscation/paraphrasing.

### 1.3 Wang et al. (2023) — DecodingTrust **[FETCHED — but not directly about writing detectors]**
- URL: https://arxiv.org/abs/2306.11698
- Citation: Wang, B., et al. (2023). *DecodingTrust: A Comprehensive Assessment of Trustworthiness in GPT Models.* NeurIPS 2023 (Datasets and Benchmarks Track, Outstanding Paper). arXiv:2306.11698.
- Content (fetched): trustworthiness evaluation of GPT-4/GPT-3.5 across toxicity, bias, robustness, privacy, ethics, fairness. **Does not address AI-text detection reliability.**
- Status: **Not usable as evidence for the claim.** Recorded to document a failed retrieval (the intended target was a detection-robustness paper).

### 1.4 Guan et al. (2024) — CodeIP watermarking **[FETCHED — tangential]**
- URL: https://arxiv.org/abs/2404.15639
- Citation: Guan, B., Wan, Y., Bi, Z., Wang, Z., Zhang, H., Zhou, P., & Sun, L. (2024). *CodeIP: A Grammar-Guided Multi-Bit Watermark for Large Language Models of Code.* arXiv:2404.15639.
- Content (fetched): watermarking for AI-generated **code**, not prose detection. Mentions motivation of preventing cheating in programming exercises.
- Status: **Tangential.** Only supports the general point that provenance/watermarking is an alternative technical approach; not evidence on detector reliability for student prose.

---

## 2. Benchmark evaluations

- **Weber-Wulff et al. (2023)** (above) functions as the main independent multi-tool benchmark retrieved.
- **Not retrieved:** the RAID benchmark (Dugan et al., 2024) and the Sadasivan et al. (2023) "Can AI-Generated Text be Reliably Detected?" paper. A search for these returned no usable results, and a guessed arXiv fetch (2306.11698) returned an unrelated paper (DecodingTrust). **Evidence gap:** no direct fetched source on adversarial/paraphrase robustness benchmarks beyond the obfuscation finding in Weber-Wulff et al.

---

## 3. Vendor documentation

- **Turnitin AI writing detection** — attempted fetch of https://www.turnitin.com/products/features/ai-writing-detection returned **HTTP 403 Forbidden**. **[NOT RETRIEVED]**
- **Evidence gap:** No vendor documentation (Turnitin, GPTZero, Originality.ai, Copyleaks) was successfully fetched. Vendor-stated accuracy/false-positive figures are therefore **unverified** in this log and must not be cited as established fact. The only vendor-related evidence is indirect: Weber-Wulff et al. tested Turnitin as one of two commercial systems and found tools overall unreliable.

---

## 4. Independent testing and reporting on false positives/negatives

- **Independent testing:** Weber-Wulff et al. (2023) — 12 public + 2 commercial tools; false-negative bias; obfuscation degrades performance. **[FETCHED]**
- **False positives for non-native writers:** Liang et al. (2023). **[FETCHED]**
- **Reporting / journalism on false accusations:** A search for "AI detector false accusation student non-native English reporting" returned **no usable results** (providers rate-limited/blocked). **[NOT RETRIEVED]**
- **Evidence gap:** No fetched news reporting on specific false-accusation cases (e.g., students wrongly accused) was obtained. The article should either avoid citing specific cases or clearly mark them as unverified/omitted.

---

## 5. Edited / paraphrased text

- Liang et al. (2023): prompting strategies can bypass detectors (evasion). **[FETCHED]**
- Weber-Wulff et al. (2023): content obfuscation significantly worsens tool performance. **[FETCHED]**
- **Evidence gap:** No fetched source specifically on human editing/paraphrasing of AI text ("AI-assisted" writing) and detector performance; only obfuscation and prompting are covered.

---

## 6. Detector version drift

- **Evidence gap:** No fetched source documents version-to-version changes in detector accuracy over time. This should be flagged as an uncertainty rather than asserted.

---

## Summary of what the evidence supports

| Theme | Status | Source |
|---|---|---|
| Detectors misclassify non-native English writing as AI | Supported (fetched) | Liang et al. 2023 |
| Detectors are neither accurate nor reliable across tools | Supported (fetched) | Weber-Wulff et al. 2023 |
| Obfuscation/paraphrasing degrades detection | Supported (fetched) | Weber-Wulff et al. 2023; Liang et al. 2023 |
| Vendor accuracy claims | **Unverified** (403) | — |
| Specific false-accusation news cases | **Not retrieved** | — |
| Version drift | **Not retrieved** | — |
| RAID / Sadasivan benchmarks | **Not retrieved** | — |

## Source limitations

1. Search backends were largely non-functional during this session; most evidence came from direct arXiv fetches.
2. Only two directly relevant studies were successfully fetched (Liang et al.; Weber-Wulff et al.). Both are 2023 and predate newer detector versions.
3. No vendor documentation, no journalism, and no post-2024 benchmark could be verified.
4. All fetched items are abstracts, not full texts; specific numeric accuracy rates were not extracted and should not be quoted unless independently confirmed.
