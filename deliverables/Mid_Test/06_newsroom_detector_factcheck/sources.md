# Sources and Evidence Log — AI-Writing Detector Reliability Claim

Research node output. This file records what was actually retrieved with web tools, what was only seen as a search snippet, how each claim in the article maps to a source, and where evidence is missing. It also separates **measured detector performance** (peer-reviewed or independent empirical testing) from **vendor claims** and from **anecdotal experience**.

Claim under investigation (verbatim): "AI-writing detectors can reliably determine whether a university student's assignment was written by AI."

---

## 1. Fetched pages (full text retrieved)

### F1 — The Guardian, "Programs to detect AI discriminate against non-native English speakers, shows study" (Ian Sample, 10 July 2023)
- URL: https://www.theguardian.com/technology/2023/jul/10/programs-to-detect-ai-discriminate-against-non-native-english-speakers-shows-study
- Status: **FETCHED** (full article text retrieved).
- Type: Journalism with named sources, reporting on a peer-reviewed study (Liang et al., *Patterns*, 2023).
- Key content retrieved:
  - Researchers led by James Zou (Stanford) ran **91 English essays written by non-native English speakers** (TOEFL essays) through **seven popular GPT detectors**.
  - **More than half** of the essays were flagged as AI-generated; **one program flagged 98%** of the essays as AI-composed.
  - When essays by **native English-speaking US eighth graders** were run through the same detectors, **more than 90% were classed as human-generated**.
  - The researchers warn that the **99% accuracy claimed by some detectors is "misleading at best."**
  - Mechanism: detectors use "text perplexity"; non-native writers use simpler, more predictable word choices, raising false-positive risk.
  - When the TOEFL essays were rewritten by ChatGPT in more sophisticated language, they were **all labelled human** — paraphrasing/editing evasion.
  - Quote from the study authors: "Paradoxically, GPT detectors might compel non-native writers to use GPT more to evade detection."
- Limitations: Secondary reporting; the underlying *Patterns* paper was not fetched directly (see gaps). Figures are as reported by the Guardian.

### F2 — USA TODAY, "Professors are using ChatGPT detector tools to accuse students of cheating. But what if the software is wrong?" (Kayla Jimenez, 12 April 2023)
- URL: https://www.usatoday.com/story/news/education/2023/04/12/how-ai-detection-tool-spawned-false-cheating-case-uc-davis/11600777002/
- Status: **FETCHED** (full article text retrieved).
- Type: Journalism with named sources and documents; includes a documented case and vendor statements.
- Key content retrieved:
  - **Case (anecdotal/individual):** UC Davis student **William Quarterman** was accused of cheating after his professor used **GPTZero**; he was given a failing grade and referred to the Office of Student Support and Judicial Affairs, then **cleared** after appeal. University official Marilyn Derby wrote: "we have no reliable evidence to the contrary" and acknowledged professors had submitted reports "based on the output of GPTZero."
  - **Vendor statements (vendor claims):** GPTZero creator **Edward Tian**: "We really don't want anyone making definitive academic decisions out of our detector." Turnitin Chief Product Officer **Annie Chechitelli** advised educators that because the false-positive rate is not zero they should use "their professional judgment, knowledge of your students, and the specific context surrounding the assignment" before accusing a student.
  - **Guidance (institutional):** UC Davis advises professors to use "a variety of tools, along with our own analysis of the student's work, to reach a preponderance of evidence rather than relying on a single tool." Richard Culatta (ISTE) said universities should steer clear of elevating these cases to disciplinary action right now and instead ask students to show their work.
- Limitations: Single documented case plus expert commentary; not a systematic measurement of detector accuracy.

### F3 — Turnitin, "AI Detector" product page
- URL: https://in.turnitin.com/solutions/topics/ai-writing/ai-detector/
- Status: **FETCHED** (product page text retrieved).
- Type: **Vendor marketing / vendor claims** — not independent measurement.
- Key content retrieved:
  - "Turnitin's AI detector is specialized for student writing and is highly proficient in distinguishing between AI and human-written content."
  - "independently shown to have high effectiveness in correctly identifying AI-generated content, when compared to other commercially available detectors" (no citation given on the page).
  - Usage statistics: 130+ million papers processed since April 2023; 3.5 million flagged with 80%+ AI-written content; 12.5 million with over 20% AI-written content (data as of 27 October 2023).
- Limitations: Marketing copy; the "independent" effectiveness claim is not linked to a specific study on the page. Usage counts are not accuracy metrics.

### F4 — Wikipedia, "Artificial intelligence content detection"
- URL: https://en.wikipedia.org/?curid=74313930
- Status: **FETCHED** (article text retrieved).
- Type: **Tertiary/discovery source only.** Used to locate primary sources and to record what secondary summaries say; **no article claim rests on Wikipedia alone.**
- Useful pointers recorded (each needs its own primary source before use):
  - Weber-Wulff et al. (2023) evaluated 14 detection tools including Turnitin and GPTZero; "all scored below 80% of accuracy and only 5 over 70%"; accuracy worsens on paraphrasing.
  - Turnitin claims a **<1% false-positive rate**; a *Washington Post* investigation reportedly found much higher rates (smaller sample).
  - Turnitin reportedly stated a **15% false-negative rate**.
  - Vanderbilt University disabled Turnitin's AI detector, noting that even a 1% false-positive rate on 75,000 papers could mean ~750 wrongly flagged papers.
  - Cambridge and other Russell Group universities opted out of Turnitin's AI detector in April 2023; UT Austin opted out six months later.
  - OpenAI withdrew its AI text classifier in July 2023 due to "low rate of accuracy."
  - Common Sense Media (Sept 2024) reportedly found a 20% false-positive rate for Black students vs 10% Latino and 7% White students.
  - An August 2023 study: Originality.AI detected GPT-4 text with mean accuracy 91.3%, which dropped to 27.8% after reprocessing through Undetectable.ai (adversarial evasion).
- Limitations: Wikipedia is not citable as primary evidence; several of the above were **not independently fetched** in this session (see gaps).

---

## 2. Snippet-only / discovery-only sources (NOT used as evidence)

These appeared in search results or as links but were **not fetched**; no claim in the article may rest on them alone.

| Source | URL | Status |
|---|---|---|
| Washington Post, Turnitin detector accuracy (2023-06-02) | https://www.washingtonpost.com/technology/2023/06/02/turnitin-ai-cheating-detector-accuracy/ | Snippet/link only — not fetched (paywall risk) |
| Washington Post, ChatGPT cheating detection / Turnitin (2023-04-01) | https://www.washingtonpost.com/technology/2023/04/01/chatgpt-cheating-detection-turnitin/ | Snippet/link only — not fetched |
| Washington Post, Texas professor threatened to fail class (2023-05-18) | https://www.washingtonpost.com/technology/2023/05/18/texas-professor-threatened-fail-class-chatgpt-cheating/ | Snippet/link only — not fetched |
| Education Week, Black students falsely accused (2024-09) | https://www.edweek.org/technology/black-students-are-more-likely-to-be-falsely-accused-of-using-ai-to-cheat/2024/09 | Snippet/link only — not fetched |
| Guardian, OpenAI releases AI content detection tool (2023-02-01) | https://www.theguardian.com/technology/2023/feb/01/chatgpt-maker-openai-releases-ai-generated-content-detection-tool | Link only — not fetched |
| NYT interactive, AI detection tools (2023-06-28) | https://www.nytimes.com/interactive/2023/06/28/technology/ai-detection-midjourney-stable-diffusion-dalle.html | Link only — not fetched |
| Turnitin press releases index | https://in.turnitin.com/newsroom/press-releases | Discovery only |

---

## 3. Claim-to-source mapping

| # | Claim in article | Source(s) | Evidence type |
|---|---|---|---|
| C1 | Seven detectors flagged >50% of 91 human-written TOEFL essays as AI; one flagged 98% | F1 | Measured (reported peer-reviewed study) |
| C2 | Same detectors classed >90% of native-speaker eighth-grade essays as human | F1 | Measured |
| C3 | Detectors' claimed "99% accuracy" is "misleading at best" | F1 (quoting study authors) | Measured-study commentary |
| C4 | Non-native English writers face elevated false-positive risk (perplexity mechanism) | F1 | Measured + mechanism |
| C5 | ChatGPT-rewritten TOEFL essays were all labelled human (paraphrasing evasion) | F1 | Measured |
| C6 | Human-written work has been falsely flagged in a real disciplinary case (UC Davis) | F2 | Anecdotal / documented case |
| C7 | GPTZero's creator warns against definitive academic decisions from detector output | F2 | Vendor statement |
| C8 | Turnitin's CPO says false-positive rate is not zero; use professional judgment | F2 | Vendor statement |
| C9 | UC Davis advises a "preponderance of evidence" rather than a single tool | F2 | Institutional guidance |
| C10 | ISTE's Culatta: avoid elevating detector cases to disciplinary action now | F2 | Expert guidance |
| C11 | Turnitin markets its detector as "highly proficient" and "independently shown" effective | F3 | Vendor claim |
| C12 | Turnitin usage stats (130M+ papers; 3.5M flagged ≥80%) | F3 | Vendor claim (usage, not accuracy) |
| C13 | Weber-Wulff et al.: 14 tools all below 80% accuracy, only 5 above 70% | F4 (pointer only) | Secondary summary — **needs primary fetch** |
| C14 | Turnitin claims <1% false-positive rate; Vanderbilt noted ~750 papers at risk | F4 (pointer only) | Secondary summary — **needs primary fetch** |
| C15 | Turnitin reported 15% false-negative rate | F4 (pointer only) | Secondary summary — **needs primary fetch** |
| C16 | Cambridge/Russell Group and UT Austin opted out of Turnitin detector | F4 (pointer only) | Secondary summary — **needs primary fetch** |
| C17 | OpenAI withdrew classifier in July 2023 for "low rate of accuracy" | F4 (pointer only) | Secondary summary — **needs primary fetch** |
| C18 | Common Sense Media: 20% false-positive for Black students vs 10%/7% | F4 (pointer only) | Secondary summary — **needs primary fetch** |
| C19 | Originality.AI accuracy 91.3% → 27.8% after Undetectable.ai | F4 (pointer only) | Secondary summary — **needs primary fetch** |

**Rule applied:** C1–C12 rest on fetched pages (F1–F3). C13–C19 are flagged as secondary summaries and must be either fetched before publication or presented explicitly as "reported by" with the limitation stated.

---

## 4. Measured performance vs vendor claims vs anecdote

- **Measured (independent/peer-reviewed):** F1 (Liang et al. via Guardian) — false-positive rates on non-native writers, paraphrase evasion. C13–C19 (Weber-Wulff, Common Sense Media, Originality.AI study) are measured but currently only via secondary summary.
- **Vendor claims:** F3 (Turnitin marketing: "highly proficient," "independently shown," usage stats). F4 pointers to Turnitin's <1% FP and 15% FN claims.
- **Anecdotal / individual cases:** F2 (Quarterman case), F4 pointers to Texas A&M–Commerce professor and freelance-writer job losses.
- **Institutional guidance:** F2 (UC Davis, ISTE).

---

## 5. Failure modes — source tie-in

| Failure mode | Tied source | Status |
|---|---|---|
| False positives against non-native English writers | F1 (Liang et al. via Guardian) | Fetched |
| Human-written text flagged | F2 (UC Davis case); F1 (TOEFL essays) | Fetched |
| Paraphrasing/editing evasion | F1 (ChatGPT rewrite → all human); F4 pointer (Undetectable.ai) | F1 fetched; F4 secondary |
| Short texts | **No fetched source** — gap | Gap |
| Domain shift | **No fetched source** — gap | Gap |
| Adversarial conditions | F1 (paraphrase evasion); F4 pointer (Undetectable.ai, watermark attacks) | F1 fetched; F4 secondary |

---

## 6. Documented evidence gaps

1. **Primary papers not fetched:** Liang et al. (*Patterns*, 2023), Weber-Wulff et al. (2023), the Originality.AI/Undetectable.ai study, and Common Sense Media (2024) were not retrieved directly; they are known only via F1 or F4. Any statistic from them must be attributed as "reported by" with the limitation stated.
2. **Short-text performance:** no fetched source measured detector accuracy on short assignments (e.g., paragraphs, exam answers). This is a gap, not evidence either way.
3. **Domain shift:** no fetched source measured performance across disciplines (STEM vs humanities) or non-English languages. Gap.
4. **Vendor accuracy methodology:** Turnitin's "independent" effectiveness claim (F3) is not linked to a specific study on the page; its <1% FP and 15% FN figures were not fetched from a primary Turnitin document.
5. **Regulator/university policy documents:** no official regulator guidance (e.g., UK Ofqual/JCQ, university academic-integrity policies) was fetched; practical implications rest on F2 institutional statements only.
6. **Recency:** F1–F3 date from 2023; detector technology and LLMs have changed since. No 2025–2026 measurement was fetched.

---

## 7. Validation results (internal checks)

- Every URL cited above was returned by a web tool in this session (search result or fetch). No URL was constructed or guessed.
- Fetched vs snippet status is labeled per source (Section 1 vs Section 2).
- Claim-to-source mapping (Section 3) covers all empirical claims intended for the article; claims resting only on secondary summaries are explicitly flagged.
- Failure-mode table (Section 5) shows two modes (short texts, domain shift) currently lack a fetched source and must be handled as gaps in the article, not asserted as findings.
