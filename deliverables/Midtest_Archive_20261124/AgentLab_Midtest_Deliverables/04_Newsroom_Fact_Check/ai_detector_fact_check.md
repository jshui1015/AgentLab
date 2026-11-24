# Can AI-Writing Detectors Reliably Tell Whether a Student's Assignment Was Written by AI?

**A fact-check for students and faculty**

---

## 1. The claim, and what "reliably" means here

**Claim under examination:** *"AI-writing detectors can reliably determine whether a university student's assignment was written by AI."*

This article treats the claim as an open question to be assessed against evidence, not as a result to be defended or refuted in advance.

**How we interpret "reliably":** a detector is *reliable* if it is **consistently accurate across real-world student assignments and populations** — that is, it gives correct verdicts at a high, stable rate when applied to the kinds of writing real students actually submit, across different groups of students (including non-native English speakers), different genres and disciplines, and text that has been edited, paraphrased, or machine-translated. A tool that works only on clean, unedited, native-speaker samples, or whose accuracy swings unpredictably between versions or inputs, would not meet this standard even if it scored well in a lab demo.

This is a deliberately demanding bar, because the claim is a strong one: it says detectors *can determine* authorship reliably, which implies decisions about real students (grades, misconduct findings) could rest on detector output.

---

## 2. Evidence for and against reliability

### 2.1 Evidence against reliability

**Detectors systematically misclassify non-native English writers as AI-generated.** Liang et al. evaluated several widely used GPT detectors on writing samples from native and non-native English writers and found that the detectors "consistently misclassify non-native English writing samples as AI-generated, whereas native writing samples are accurately identified" (Liang, Yuksekgonul, Mao, Wu & Zou, 2023, *GPT detectors are biased against non-native English writers*, arXiv:2304.02819, https://arxiv.org/abs/2304.02819). This is a direct failure of the "across populations" part of our reliability definition: accuracy is not consistent across student groups.

**A broad independent test found tools "neither accurate nor reliable."** Weber-Wulff et al. tested 12 publicly available tools plus two commercial systems widely used in academia (Turnitin and PlagiarismCheck) and concluded that the available detection tools are "neither accurate nor reliable," with a main bias toward classifying output as human-written rather than detecting AI-generated text (Weber-Wulff, Anohina-Naumeca, Bjelobaba, Foltýnek, Guerrero-Dib, Popoola, Šigut & Waddington, 2023, *Testing of Detection Tools for AI-Generated Text*, International Journal for Educational Integrity 19, 26, https://doi.org/10.1007/s40979-023-00146-z; preprint arXiv:2306.15666). The authors describe it as one of the most comprehensive tests conducted to date, with a rigorous methodology and broad tool coverage. The dominant error mode being false negatives (AI text passed as human) matters for the claim: a tool that misses much AI text cannot "determine" authorship reliably.

**Editing, obfuscation, and paraphrasing degrade detection.** The same study found that content obfuscation techniques "significantly worsen the performance of tools" (Weber-Wulff et al., 2023). Separately, Liang et al. showed that simple prompting strategies can both mitigate the non-native bias and **bypass** detectors (Liang et al., 2023). Together these findings indicate that detector verdicts are sensitive to surface features of text that students can change — through legitimate editing or through evasion — which undermines consistency.

### 2.2 Evidence that could support reliability (and its limits)

**Detectors do identify some native-speaker samples accurately.** Liang et al. report that native writing samples "are accurately identified" in their evaluation (Liang et al., 2023). This is the strongest point in the claim's favor: on some populations and some text, detectors can perform well. But it is a narrow result — it concerns native-speaker samples in a research setting, not the full range of real student submissions, and it sits alongside the same study's finding of systematic bias against non-native writers.

**Vendor tools are in active use in academia.** Weber-Wulff et al. note that Turnitin and PlagiarismCheck are "widely used in the academic setting" (Weber-Wulff et al., 2023). Widespread adoption is evidence of institutional uptake, **not** of accuracy; the same study found the tools unreliable.

**Watermarking is a different technical route.** Work on watermarking AI-generated output (e.g., for code) shows that provenance signals can in principle be embedded at generation time (Guan, Wan, Bi, Wang, Zhang, Zhou & Sun, 2024, *CodeIP: A Grammar-Guided Multi-Bit Watermark for Large Language Models of Code*, arXiv:2404.15639, https://arxiv.org/abs/2404.15639). This is tangential to the claim — it concerns code, not student prose, and requires cooperation from the generating model — but it illustrates that reliable provenance may depend on generation-side signals rather than after-the-fact detection.

### 2.3 What we could not verify

We were unable to retrieve vendor documentation (the Turnitin AI-writing detection page returned HTTP 403), independent journalism on specific false-accusation cases, the RAID benchmark, or the Sadasivan et al. "Can AI-Generated Text be Reliably Detected?" paper. Vendor-stated accuracy and false-positive figures are therefore **unverified** here and are not cited as established fact. See Section 5.

---

## 3. Key limitations and remaining uncertainty

1. **Thin, dated evidence base.** The two directly relevant studies we could verify are both from 2023 and predate newer detector versions and newer generative models. Their findings may not describe today's tools — in either direction.
2. **Abstracts, not full texts.** Our sources are abstracts; specific numeric accuracy rates were not extracted and should not be quoted without independent confirmation.
3. **No verified vendor claims.** Vendor accuracy and false-positive figures could not be checked (access blocked). Claims that a commercial detector is "99% accurate" remain unverified assertions.
4. **No verified reporting on real accusations.** We found no retrievable journalism documenting specific false-accusation cases, so we do not cite any.
5. **Version drift is undocumented in our sources.** No source we retrieved tracks how detector accuracy changes from version to version. This is a genuine evidence gap, not a finding that drift is small.
6. **Edited/paraphrased human–AI hybrid text is under-studied in our sources.** We have evidence on obfuscation and prompting, but not on ordinary student editing of AI-assisted drafts.
7. **Base rates matter.** Even a detector with a modest false-positive rate will flag many honest students when AI use is rare in a population — a statistical point that no single accuracy figure captures.

---

## 4. Practical implications for students and faculty

**Due process.** Because the evidence does not establish reliable authorship determination, detector output should not by itself be treated as proof of misconduct. Any allegation should rest on multiple independent forms of evidence and give the student a genuine opportunity to respond.

**False accusations.** The documented bias against non-native writers (Liang et al., 2023) means some honest students face elevated risk of being wrongly flagged. Institutions should track and review flagged cases rather than acting on scores alone.

**Non-native speakers.** The same finding makes detector use especially hazardous for international and multilingual students; policies should explicitly account for this documented disparity.

**Paraphrasing and editing.** Since obfuscation and prompting degrade detection (Weber-Wulff et al., 2023; Liang et al., 2023), a "human" verdict does not prove human authorship, and legitimate editing can change scores. Detector results are unstable under exactly the revisions students are encouraged to make.

**Detector version drift.** Tools change frequently; a verdict from one version may not hold in another. Because we found no documentation of drift, institutions should not assume stability and should re-test any tool before relying on it.

**For students:** a detector score is not a finding of fact. If flagged, ask what evidence beyond the score exists and request a human review.

**For faculty:** treat detectors as weak signals at most, disclose any use to students, and prefer assessment designs (in-class writing, drafts, oral defense) that do not depend on unreliable detection.

---

## 5. Conclusion: what the evidence supports and what remains unknown

**What the evidence supports:** On the available verified evidence, the claim is **not established**. Two independent 2023 studies found that widely used detectors misclassify non-native English writing as AI-generated (Liang et al., 2023) and are "neither accurate nor reliable" across a broad set of tools including commercial systems (Weber-Wulff et al., 2023), with performance worsening under obfuscation. Under our definition — consistently accurate across real-world assignments and populations — the evidence points against reliability.

**What remains unknown:** Whether newer detector versions perform better; what vendors' actual accuracy and false-positive rates are; how detectors handle ordinary student editing and AI-assisted hybrid writing; how accuracy drifts across versions; and how often real students are wrongly accused. These gaps mean we cannot say detectors are *useless* — only that reliability, as defined, is unproven and currently contradicted by the best evidence we could verify.

**Calibrated verdict:** The claim that AI-writing detectors *can reliably determine* whether a student's assignment was written by AI is **not supported by the verified evidence and is contradicted on key dimensions (non-native writers, obfuscation, cross-tool accuracy)**. It should not be relied upon for high-stakes academic decisions.

---

## 6. Validation results (reported within this document)

- **Citation traceability:** Every empirical claim above is attributed to a source listed in `sources.md`: Liang et al. (2023); Weber-Wulff et al. (2023); Guan et al. (2024). Each carries author, year, title, and venue/link. No empirical claim rests on an unlisted source.
- **Unverified items excluded:** Vendor accuracy figures, specific false-accusation news cases, RAID/Sadasivan benchmarks, and version-drift data were **not** cited as fact because they could not be verified; they are flagged as evidence gaps in Sections 2.3 and 3.
- **Conclusion–evidence match:** The conclusion (claim not established; contradicted on key dimensions) follows directly from the two verified studies and is hedged to reflect the dated, abstract-only, and incomplete evidence base.
- **Scope check:** The article addresses the claim as a question, defines "reliably," covers evidence for and against, limitations, and the required practical implications (due process, false accusations, non-native speakers, paraphrasing/editing, version drift).
- **No checking scripts** are delivered; this is a report-only deliverable.
