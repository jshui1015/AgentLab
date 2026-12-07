# Sources and Evidence Log — AI-Writing Detector Fact Check

Scope: evidence for and against the claim *"AI-writing detectors can reliably determine whether a university student's assignment was written by AI."* This log records what was actually retrieved, what was only seen as a search snippet, and what remains an evidence gap. It is the research backing for `ai_writing_detector_fact_check.md`.

Retrieval note: research was done with web search and page fetches. "Fetched" means the page body was retrieved and read in this session. "Snippet only" means only a search-result excerpt was seen and the underlying page was not read. "Fetch failed" means an attempt was made and did not return content.

---

## 1. Sources challenging detector reliability

### S1 — Liang et al., "GPT detectors are biased against non-native English writers" (Patterns, 2023)
- URL (as reported): https://www.theguardian.com/technology/2023/jul/10/programs-to-detect-ai-discriminate-against-non-native-english-speakers-shows-study (Guardian coverage, fetched)
- Underlying study: Liang, Yuksekgonul, Mao, Wu, Zou, *Patterns* (Cell Press), July 2023. Journal page not fetched in this session.
- Retrieval status: **Fetched** (Guardian article by Ian Sample, 10 July 2023).
- What the fetched article reports:
  - 91 English essays written by non-native English speakers (TOEFL essays) were run through **seven** popular GPT detectors.
  - **More than half** of the human-written essays were flagged as AI-generated; **one program flagged 98%** of them as AI.
  - The same detectors classed **more than 90%** of essays by native-English-speaking US eighth graders as human-generated.
  - Mechanism: detectors use "text perplexity"; non-native writers use simpler, more predictable word choices, which looks like low-perplexity AI text.
  - When the TOEFL essays were rewritten by ChatGPT with more sophisticated language, they were then labelled human — i.e., the bias can be gamed.
  - Authors warn of "false accusations of cheating" with consequences for students' academic careers and wellbeing; they call 99% accuracy claims "misleading at best."
- Limitations to record: small sample (91 essays); TOEFL-style essays are not typical university assignments; seven detectors as of mid-2023 (model/version drift); the Guardian is secondary reporting of the study.

### S2 — USA TODAY, "Professors are using ChatGPT detector tools to accuse students of cheating. But what if the software is wrong?" (Kayla Jimenez, 12 April 2023)
- URL: https://www.usatoday.com/story/news/education/2023/04/12/how-ai-detection-tool-spawned-false-cheating-case-uc-davis/11600777002/
- Retrieval status: **Fetched**.
- What it reports:
  - Case of **William Quarterman**, a UC Davis history student, whose take-home midterm was flagged by **GPTZero**; his professor gave a failing grade and referred him to the Office of Student Support and Judicial Affairs.
  - He denied AI use, provided Google Docs revision history, and was **cleared** on 24 March 2023; the university official wrote "we have no reliable evidence to the contrary."
  - UC Davis said "a number of professors" submitted reports based on GPTZero output and that it was learning about the tools' fallibility.
  - Quotes **Edward Tian**, GPTZero's creator: "We really don't want anyone making definitive academic decisions out of our detector."
  - Quotes Richard Culatta (ISTE) urging universities to avoid disciplinary action based on detectors and to ask students to show their work.
  - Mentions a Washington Post columnist finding Turnitin's AI tool falsely flagged several papers by California high schoolers.
- Limitations: single named case plus institutional statements; journalistic, not a controlled study; dates from 2023.

### S3 — Wikipedia, "Artificial intelligence content detection" (encyclopedic summary; used only as a discovery/index source)
- URL: https://en.wikipedia.org/wiki/Artificial_intelligence_content_detection
- Retrieval status: **Fetched** (full article body).
- Use: **discovery only.** It aggregates and cites primary sources; it is not itself treated as evidence. Claims taken from it must be traced to the primary source before use in the article.
- Leads it surfaced (each needs its own verification before citation):
  - Weber-Wulff et al. (2023): 14 detection tools tested, "all scored below 80% of accuracy and only 5 over 70%"; bias toward classifying text as human; accuracy worsens under paraphrasing.
  - Turnitin's claimed **<1% false-positive rate**; a Washington Post test reportedly produced much higher rates (~50%) on a smaller sample.
  - Turnitin reportedly stated a **15% false-negative rate**.
  - OpenAI withdrew its own AI text classifier in July 2023 citing "low rate of accuracy."
  - MIT Technology Review: detectors "struggled to pick up ChatGPT-generated text that had been slightly rearranged by humans and obfuscated by a paraphrasing tool."
  - Cambridge University and other Russell Group universities opted out of Turnitin's AI detector in April 2023; University of Texas at Austin opted out ~six months later; Vanderbilt disabled it in August 2023, noting that even a 1% false-positive rate on 75,000 submitted papers could mean ~750 wrongly flagged papers.
  - Texas A&M–Commerce professor used ChatGPT itself to "detect" AI and threatened to fail a class (May 2023); students were later exonerated.
  - Common Sense Media (Sept 2024) reported ~20% false-positive rate for Black students vs 10% Latino and 7% White students.
  - Undetectable.ai study (Aug 2023): Originality.AI detected GPT-4 text at ~91.3% mean accuracy, dropping to ~27.8% after adversarial paraphrasing.
- Limitations: tertiary source; several figures are second-hand and must be checked against the primary papers/reports before being quoted in the article.

---

## 2. Sources potentially supporting reliability (and why they are weak or contested)

### S4 — Turnitin's own claimed false-positive rate (<1%) and 15% false-negative rate
- Source: vendor statements, as summarized in S3 (Wikipedia). Primary Turnitin page **not fetched** in this session.
- Retrieval status: **Snippet/secondary only.**
- Status in the article: can be cited only as *the vendor's claim*, clearly attributed, not as independent evidence. Vendor-reported accuracy is not peer-reviewed and is not reproducible by outsiders (commercial-tool opacity).

### S5 — Originality.AI detection accuracy (~91.3% on GPT-4 abstracts)
- Source: study summarized in S3 (Wikipedia); primary paper **not fetched**.
- Retrieval status: **Snippet/secondary only.**
- Status: the strongest "supporting" data point found, but it is (a) a small study on 20 journal abstracts, (b) measured before adversarial paraphrasing, and (c) partly vendor-adjacent. After paraphrasing, accuracy fell to ~27.8% — which undercuts reliability for real student use.

### S6 — OpenAI classifier and general detector performance
- Source: OpenAI's withdrawal statement, as summarized in S3; primary page **not fetched**.
- Retrieval status: **Snippet/secondary only.**
- Status: this is actually evidence *against* reliability (the developer withdrew its tool for low accuracy).

---

## 3. Evidence gaps and unresolved claims

1. **No fetched primary study** was read in full this session. The Liang et al. *Patterns* paper, Weber-Wulff et al., and the Originality.AI/Undetectable.ai study are known only through secondary summaries (Guardian, USA TODAY, Wikipedia). The article must attribute these carefully and should not overstate precision.
2. **Weber-Wulff et al. (2023)** — the "14 tools, all below 80% accuracy" figure is **snippet/secondary only**; primary paper not fetched. Treat as reported, not independently verified here.
3. **Washington Post Turnitin test (~50% false positives)** — the page fetch **timed out**; only the Wikipedia summary and a USA TODAY mention were seen. This figure must be labelled as reported by the Post with a small sample, not verified here.
4. **Vanderbilt / Russell Group / UT Austin opt-outs** — seen only via Wikipedia summary; primary institutional statements not fetched. Use as reported institutional actions with attribution.
5. **Common Sense Media demographic false-positive figures (20% / 10% / 7%)** — snippet/secondary only; primary report not fetched.
6. **No source found** that demonstrates detectors reliably determining authorship of *actual university assignments* at scale. The supporting evidence is vendor claims and small lab studies; the challenging evidence includes peer-reviewed bias findings and documented false accusations. This asymmetry is itself a finding, not proof either way.
7. **Model/version drift**: all sources date from 2023–2024. Detector and generator versions have changed since; no current (2025–2026) benchmark was retrieved. The article must state that reliability claims are time-bound.
8. **Commercial-tool opacity**: no vendor disclosed full methodology or allowed independent audit in the sources retrieved.

---

## 4. Mapping of article claims to sources

| Claim in article | Source | Retrieval |
|---|---|---|
| Non-native English essays falsely flagged at high rates (avg ~61%, one tool 98%) | S1 (Guardian/Liang et al.) | Fetched |
| Native English 8th-grade essays mostly correctly classed human (>90%) | S1 | Fetched |
| UC Davis student falsely accused via GPTZero, later cleared | S2 (USA TODAY) | Fetched |
| GPTZero creator warns against definitive academic decisions | S2 | Fetched |
| 14 tools tested, all <80% accuracy | S3 → Weber-Wulff et al. | Snippet/secondary |
| Turnitin claims <1% false positives; 15% false negatives | S3 → Turnitin | Snippet/secondary (vendor) |
| Paraphrasing collapses detector accuracy (~91% → ~28%) | S3 → Undetectable.ai study | Snippet/secondary |
| Universities opted out (Cambridge/Russell Group, UT Austin, Vanderbilt) | S3 | Snippet/secondary |
| OpenAI withdrew classifier for low accuracy | S3 | Snippet/secondary |
| Demographic false-positive disparities | S3 → Common Sense Media | Snippet/secondary |

---

## 5. Bottom line for the fact check

The evidence retrieved **does not support** the claim that detectors can *reliably* determine whether a university student's assignment was written by AI. Supporting evidence is limited to vendor claims and small lab studies; challenging evidence includes a peer-reviewed bias study, documented false accusations with institutional consequences, paraphrasing evasion, and institutional withdrawals. Remaining uncertainty: primary studies were not read in full here, figures are time-bound to 2023–2024, and no large-scale study of real university assignments was found. This is a documented evidence gap, not proof that detectors never work.
