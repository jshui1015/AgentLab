# Can AI-Writing Detectors Reliably Tell Whether a Student's Assignment Was Written by AI?

**A fact-check for students and faculty**

> **Claim under investigation:** "AI-writing detectors can reliably determine whether a university student's assignment was written by AI."

We treat this as a question to be tested against evidence, not a conclusion to be defended. Below we define what "reliably" would have to mean, weigh the measured evidence against vendor marketing and anecdotal reports, and then give a verdict with explicit uncertainty.

---

## 1. What the claim would have to mean to be true

"Reliably determine" is a strong standard. For the claim to hold for a single student's assignment, a detector would need, at minimum:

1. **High accuracy** — correct classification of AI-written and human-written text at a rate high enough to justify a consequential decision.
2. **Low false-positive rate** — human-written work is rarely flagged as AI. In a disciplinary context a false positive is a wrongful accusation.
3. **Low false-negative rate** — AI-written work is rarely missed, otherwise the tool cannot "determine" authorship.
4. **Robustness across models** — it works against different AI systems, not just the one it was trained on.
5. **Robustness across edits** — light paraphrasing, editing, or translation does not defeat it.
6. **Robustness across languages and disciplines** — it performs comparably for non-native English writers and across subject areas.
7. **Validity for high-stakes individual decisions** — its error rates are low enough, and its output interpretable enough, to support an accusation against a named student.

A tool can be useful for triage and still fail this standard. The question is whether the evidence supports the *strong* claim, not whether detectors have any signal at all.

---

## 2. What the measured evidence shows

### 2.1 Independent testing found high false-positive rates against non-native English writers

A peer-reviewed study led by James Zou at Stanford ran **91 English essays written by non-native English speakers** (TOEFL essays) through **seven popular GPT detectors**. **More than half** of the human-written essays were flagged as AI-generated, and **one program flagged 98%** of them as AI-composed. When essays by **native English-speaking US eighth graders** were run through the same detectors, **more than 90% were classified as human-generated** ([Guardian, 2023](https://www.theguardian.com/technology/2023/jul/10/programs-to-detect-ai-discriminate-against-non-native-english-speakers-shows-study)).

The researchers traced the bias to how detectors score "text perplexity": non-native writers tend to use simpler, more predictable word choices, which detectors read as machine-like. They warned that the **"99% accuracy" claimed by some detectors is "misleading at best"** ([Guardian, 2023](https://www.theguardian.com/technology/2023/jul/10/programs-to-detect-ai-discriminate-against-non-native-english-speakers-shows-study)).

This is a direct hit on requirements 2 and 6 above: a tool that flags most human essays by a large group of students cannot "reliably determine" authorship for those students.

### 2.2 Light editing defeated the detectors

In the same study, when the TOEFL essays were rewritten by ChatGPT in more sophisticated language, **all of them were then labelled as human-written** ([Guardian, 2023](https://www.theguardian.com/technology/2023/jul/10/programs-to-detect-ai-discriminate-against-non-native-english-speakers-shows-study)). The authors noted the paradox that detectors "might compel non-native writers to use GPT more to evade detection." This bears on requirement 5: modest editing can flip the result.

### 2.3 A documented case of a human student wrongly accused

A UC Davis student, **William Quarterman**, was accused of cheating after his professor ran his exam through **GPTZero**; he received a failing grade and a referral to the student judicial office, then was **cleared** after appealing with his document history. A university official wrote that "we have no reliable evidence to the contrary" and acknowledged that professors had submitted reports "based on the output of GPTZero" ([USA TODAY, 2023](https://www.usatoday.com/story/news/education/2023/04/12/how-ai-detection-tool-spawned-false-cheating-case-uc-davis/11600777002/)).

This is a single documented case — anecdote, not a measurement — but it illustrates the real-world consequence of a false positive in a high-stakes setting (requirement 7).

---

## 3. What vendors claim (and why it is not the same as measured performance)

Turnitin markets its detector as "specialized for student writing and … highly proficient in distinguishing between AI and human-written content," and says it has been "independently shown to have high effectiveness" compared with other commercial detectors ([Turnitin product page](https://in.turnitin.com/solutions/topics/ai-writing/ai-detector/)). The page does not link that "independent" claim to a specific study, and its usage figures (130+ million papers processed; 3.5 million flagged with 80%+ AI content, as of 27 October 2023) are **usage counts, not accuracy metrics**.

Notably, vendor representatives themselves caution against over-reliance. GPTZero's creator Edward Tian said, "We really don't want anyone making definitive academic decisions out of our detector," and Turnitin's Chief Product Officer Annie Chechitelli advised that because the false-positive rate is not zero, educators should use "their professional judgment, knowledge of your students, and the specific context surrounding the assignment" before accusing a student ([USA TODAY, 2023](https://www.usatoday.com/story/news/education/2023/04/12/how-ai-detection-tool-spawned-false-cheating-case-uc-davis/11600777002/)).

**Takeaway:** vendor claims describe capability and intent; they are not independent measurements of accuracy on real student work, and the vendors themselves stop short of endorsing definitive individual decisions.

---

## 4. Failure modes supported by cited evidence

| Failure mode | What the evidence shows | Source |
|---|---|---|
| **False positives against non-native English writers** | >50% of 91 human TOEFL essays flagged as AI; one tool flagged 98% | [Guardian, 2023](https://www.theguardian.com/technology/2023/jul/10/programs-to-detect-ai-discriminate-against-non-native-english-speakers-shows-study) |
| **Human-written text flagged** | Native-speaker essays mostly passed, but a real student was wrongly accused and cleared | [Guardian, 2023](https://www.theguardian.com/technology/2023/jul/10/programs-to-detect-ai-discriminate-against-non-native-english-speakers-shows-study); [USA TODAY, 2023](https://www.usatoday.com/story/news/education/2023/04/12/how-ai-detection-tool-spawned-false-cheating-case-uc-davis/11600777002/) |
| **Paraphrasing / editing evasion** | ChatGPT-rewritten essays were all labelled human | [Guardian, 2023](https://www.theguardian.com/technology/2023/jul/10/programs-to-detect-ai-discriminate-against-non-native-english-speakers-shows-study) |
| **Adversarial conditions** | Deliberate rewriting defeats detection; the study authors note detectors may push writers toward more AI use to evade | [Guardian, 2023](https://www.theguardian.com/technology/2023/jul/10/programs-to-detect-ai-discriminate-against-non-native-english-speakers-shows-study) |
| **Short texts** | *No fetched source measured this* — see gaps | — |
| **Domain shift (disciplines/languages)** | *No fetched source measured this* — see gaps | — |
|

We list short texts and domain shift as **gaps**, not as findings: the absence of measurement is not evidence that detectors fail there, nor that they succeed.

---

## 5. Verdict

**The evidence does not support the claim as stated.** We assess the claim **false in its strong, general form** — that AI-writing detectors can *reliably determine* whether a specific student's assignment was written by AI — with **moderate-to-high confidence**.

Why:
- Independent, peer-reviewed testing found **false-positive rates above 50%** for a large group of human writers (non-native English speakers), and **light paraphrasing** flipped AI text to "human" ([Guardian, 2023](https://www.theguardian.com/technology/2023/jul/10/programs-to-detect-ai-discriminate-against-non-native-english-speakers-shows-study)).
- Vendors themselves disclaim definitive individual decisions ([USA TODAY, 2023](https://www.usatoday.com/story/news/education/2023/04/12/how-ai-detection-tool-spawned-false-cheating-case-uc-davis/11600777002/)).
- A documented case shows a human student wrongly accused and later cleared ([USA TODAY, 2023](https://www.usatoday.com/story/news/education/2023/04/12/how-ai-detection-tool-spawned-false-cheating-case-uc-davis/11600777002/)).

**Remaining uncertainty (why not "certain"):**
- The strongest figures come from **one study reported via journalism**; we did not fetch the underlying *Patterns* paper directly, so exact rates should be read as "as reported."
- Evidence is **dated to 2023**; detectors and language models have changed since, and we found no 2025–2026 independent measurement.
- We found **no fetched measurement** of short-text performance or cross-discipline/cross-language performance, so we cannot say how detectors behave there.
- A detector could still be **useful as a weak signal for triage** even though it fails the "reliable determination" standard; the claim is about reliability, not usefulness.

---

## 6. Practical implications for students and faculty

These follow from cited guidance, not from invented policy.

**For faculty:**
- **Do not treat detector output as sole proof.** Turnitin's own CPO says the false-positive rate is not zero and urges professional judgment and context ([USA TODAY, 2023](https://www.usatoday.com/story/news/education/2023/04/12/how-ai-detection-tool-spawned-false-cheating-case-uc-davis/11600777002/)).
- **Seek a preponderance of evidence.** UC Davis advises using "a variety of tools, along with our own analysis of the student's work, to reach a preponderance of evidence rather than relying on a single tool" ([USA TODAY, 2023](https://www.usatoday.com/story/news/education/2023/04/12/how-ai-detection-tool-spawned-false-cheating-case-uc-davis/11600777002/)).
- **Be cautious about escalating to discipline.** ISTE's Richard Culatta said universities should steer clear of elevating these cases to disciplinary action right now and instead ask students to show their work ([USA TODAY, 2023](https://www.usatoday.com/story/news/education/2023/04/12/how-ai-detection-tool-spawned-false-cheating-case-uc-davis/11600777002/)).
- **Watch for bias against non-native writers.** The measured false-positive disparity is a reason to scrutinize flags on such work especially carefully ([Guardian, 2023](https://www.theguardian.com/technology/2023/jul/10/programs-to-detect-ai-discriminate-against-non-native-english-speakers-shows-study)).

**For students:**
- **Keep evidence of your process.** In the UC Davis case, the student was cleared partly by producing his document history ([USA TODAY, 2023](https://www.usatoday.com/story/news/education/2023/04/12/how-ai-detection-tool-spawned-false-cheating-case-uc-davis/11600777002/)).
- **Know that a flag is not a finding.** Detector output is a signal, and vendors say it should not be the basis of a definitive decision ([USA TODAY, 2023](https://www.usatoday.com/story/news/education/2023/04/12/how-ai-detection-tool-spawned-false-cheating-case-uc-davis/11600777002/)).
- **Ask about disclosure and appeal.** Institutions are still developing AI-use and appeal policies; ask your course or integrity office what the rules and appeal routes are rather than assuming ([USA TODAY, 2023](https://www.usatoday.com/story/news/education/2023/04/12/how-ai-detection-tool-spawned-false-cheating-case-uc-davis/11600777002/)).

---

## 7. Evidence gaps (not proof either way)

- **Primary papers not fetched:** the *Patterns* study (Liang et al., 2023) is known here via the Guardian; figures are "as reported."
- **Short texts:** no fetched measurement of detector accuracy on short assignments.
- **Domain shift:** no fetched measurement across disciplines or non-English languages.
- **Vendor methodology:** Turnitin's "independent" effectiveness claim is not linked to a specific study on its page; its accuracy figures were not fetched from a primary document.
- **Regulator/official policy:** no official regulator guidance was fetched; practical implications rest on institutional statements reported in journalism.
- **Recency:** sources date from 2023; newer detectors and models are unmeasured here.

None of these gaps rescues the claim: the burden is on the claim, and the measured evidence already contradicts it for a large group of students. But the gaps do mean we cannot state precise error rates for every context.

---

## 8. Validation notes (reported inside the article)

- Every URL cited above was returned by a web tool during research and is recorded in `sources.md`; no URL was constructed or guessed.
- Sources are labeled by type: **measured** (Guardian reporting on the *Patterns* study), **vendor claim** (Turnitin product page; vendor statements in USA TODAY), **anecdote** (the UC Davis case), and **institutional guidance** (UC Davis, ISTE, both via USA TODAY).
- Claim-to-source mapping and fetched-vs-snippet status are recorded in `sources.md`. Failure modes without a fetched source (short texts, domain shift) are presented as gaps, not findings.

---

## References

1. Ian Sample, "Programs to detect AI discriminate against non-native English speakers, shows study," *The Guardian*, 10 July 2023. https://www.theguardian.com/technology/2023/jul/10/programs-to-detect-ai-discriminate-against-non-native-english-speakers-shows-study
2. Kayla Jimenez, "Professors are using ChatGPT detector tools to accuse students of cheating. But what if the software is wrong?" *USA TODAY*, 12 April 2023. https://www.usatoday.com/story/news/education/2023/04/12/how-ai-detection-tool-spawned-false-cheating-case-uc-davis/11600777002/
3. Turnitin, "AI Detector" product page. https://in.turnitin.com/solutions/topics/ai-writing/ai-detector/
