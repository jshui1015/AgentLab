# Can AI-Writing Detectors Reliably Tell Whether a Student Wrote an Assignment?

**A fact check for students and faculty.** Universities increasingly run student work through "AI detectors." This article asks whether those tools can do what the claim says they can — and what the evidence actually shows.

---

## The claim under examination

The claim, stated exactly as submitted:

> "AI-writing detectors can reliably determine whether a university student's assignment was written by AI."

Two words carry most of the weight. **"Reliably"** means the tool gives the right answer consistently enough to be trusted in decisions that affect a student's record — not merely better than a coin flip, and not merely on average. **"Determine"** means the tool establishes authorship, rather than offering a probabilistic signal that must be weighed alongside other evidence. A detector that is usually right but wrong often enough to accuse innocent students has not "reliably determined" anything about those students.

---

## Verdict: Not supported (as stated)

**The claim is not supported by the available evidence, in the scope it asserts.** The evidence does not show that current AI-writing detectors can reliably determine, on their own, whether a university student's assignment was written by AI. What the evidence does show is that detectors produce useful signals in some conditions, but also produce documented false accusations — disproportionately against some groups of writers — and can be defeated by ordinary paraphrasing. No source retrieved for this fact check demonstrates reliable authorship determination on real university assignments at scale.

This is a verdict about the claim *as worded*. It is not a finding that detectors are worthless, and it is not proof that no detector could ever work. It is a finding that the reliability the claim asserts has not been established, and that the documented failure modes are serious enough to matter for how institutions use these tools.

---

## What the evidence shows

### Evidence that supports detector reliability — and its limits

The strongest supporting evidence comes from detector developers and from small, controlled studies.

- **Vendor accuracy claims.** Turnitin has claimed a false-positive rate below 1% and has reported a false-negative rate of about 15% ([S3], summarizing Turnitin). These are the vendor's own figures. They are not peer-reviewed, and the methodology behind them has not been independently audited in the sources retrieved here.
- **High accuracy in a narrow lab setting.** One study reported that a commercial detector (Originality.AI) identified GPT-4-generated text with a mean accuracy of about 91.3% on a set of 20 journal abstracts ([S3], summarizing the study). This is the clearest data point in favor of detectors working — but it is a small sample, on a narrow text type, measured before any attempt to evade detection.
- **Correct classification of ordinary human writing in one comparison.** In the Stanford-led study discussed below, the same detectors that failed on non-native writers classified more than 90% of essays by native-English-speaking US eighth graders as human-written ([S1]). Detectors are not random; they do pick up real stylistic signal.

These points are real, and a fair reading credits them. But each is bounded: vendor claims are unverifiable from outside, the lab result is small and pre-evasion, and the "correct on native writers" result sits inside a study whose headline finding was bias against other writers.

### Evidence that challenges detector reliability

- **Peer-reviewed bias against non-native English writers.** A study led by James Zou at Stanford, published in *Patterns* in July 2023, ran 91 TOEFL essays written by non-native English speakers through seven popular detectors. More than half of the human-written essays were flagged as AI-generated, and one program flagged 98% of them as AI ([S1]). The same detectors classed more than 90% of native-English eighth-grade essays as human ([S1]). The researchers traced the bias to "text perplexity": non-native writers tend to use simpler, more predictable word choices, which resembles the low-perplexity output of language models ([S1]). The authors called the 99% accuracy claimed by some detectors "misleading at best" ([S1]).
- **Broad tool failure in independent testing.** A 2023 evaluation of 14 detection tools, including Turnitin and GPTZero, found that all scored below 80% accuracy and only five scored above 70%, with accuracy worsening under paraphrasing ([S3], summarizing Weber-Wulff et al., 2023).
- **Paraphrasing collapses accuracy.** In the same study that reported ~91.3% accuracy before evasion, reprocessing the text through an adversarial paraphrasing tool dropped the detector's mean accuracy to about 27.8% ([S3]). Ordinary paraphrasing — not exotic hacking — was enough to defeat the tool.
- **The developer of a leading detector warns against decisive use.** Edward Tian, creator of GPTZero, said: "We really don't want anyone making definitive academic decisions out of our detector" ([S2]).
- **OpenAI withdrew its own classifier.** OpenAI launched an AI text classifier in early 2023 and withdrew it in July 2023, citing a "low rate of accuracy" ([S3]).
- **Institutions opted out.** Cambridge University and other Russell Group universities opted out of Turnitin's AI detector in April 2023 over reliability concerns; the University of Texas at Austin opted out about six months later; Vanderbilt University disabled it in August 2023, noting that even a 1% false-positive rate on the 75,000 papers it had submitted in 2022 could mean roughly 750 wrongly flagged papers ([S3]).

### Reading the two sides together

The supporting evidence is thin and largely vendor-sourced or drawn from small, favorable conditions. The challenging evidence includes a peer-reviewed study, independent multi-tool testing, documented real-world false accusations, and the decisions of universities and even a tool's own developer to step back. The asymmetry is itself a finding: the reliability the claim asserts has not been demonstrated, while its failure modes have been documented.

---

## False positives and their documented consequences

A **false positive** is human-written work wrongly flagged as AI-generated. It is the failure mode that matters most in academia, because it is the one that leads to accusations.

- **A named case.** William Quarterman, a UC Davis history student, had his take-home midterm flagged by GPTZero. His professor gave him a failing grade and referred him to the university's Office of Student Support and Judicial Affairs for academic dishonesty. He denied using AI, supplied his Google Docs revision history, and was cleared on 24 March 2023; a university official wrote that "we have no reliable evidence to the contrary" ([S2]). Quarterman described the experience as causing "full-blown panic attacks" ([S2]).
- **Institutional scale.** UC Davis said "a number of professors" had submitted reports based on GPTZero output, and that the university was learning about the tools' fallibility ([S2]).
- **Disproportionate harm.** Because non-native English writers are flagged at high rates ([S1]), the burden of false positives falls unevenly. The Stanford-led authors warned that "non-native students bear more risks of false accusations of cheating, which can be detrimental to a student's academic career and psychological wellbeing" ([S1]).
- **Demographic disparities.** Common Sense Media reported in September 2024 that generative-AI detectors had a 20% false-positive rate for Black students, compared with 10% for Latino students and 7% for White students ([S3]).
- **Beyond the classroom.** A Gizmodo report in June 2024 described freelance writers and journalists losing work after their writing was mistakenly classified as AI-generated ([S3]).

A false positive is not a neutral error. It can trigger disciplinary proceedings, a failing grade, reputational harm, and lasting stress — and the student must then prove a negative, that they did not use a tool.

---

## Uncertainty and limitations

Honest fact-checking requires stating what this evidence cannot settle.

1. **Primary studies were not read in full for this article.** The Liang et al. *Patterns* paper, Weber-Wulff et al., and the Originality.AI/Undetectable.ai study are known here through secondary summaries — the Guardian, USA TODAY, and Wikipedia's encyclopedic summary ([S1], [S2], [S3]). Figures are attributed to those summaries and should be treated as reported rather than independently re-verified.
2. **Some figures are second-hand.** The Washington Post's test of Turnitin reportedly produced false-positive rates around 50% on a small sample ([S3]); the underlying page could not be retrieved for this check, so that figure is reported, not verified here. The same applies to the demographic figures and the institutional opt-outs, which were seen through the Wikipedia summary ([S3]).
3. **Small samples and narrow text types.** The bias study used 91 TOEFL essays ([S1]); the high-accuracy result used 20 journal abstracts ([S3]). Neither is a large-scale study of real university assignments.
4. **Model and version drift.** All sources date from 2023–2024. Detectors and the language models they try to catch have changed since; no current benchmark was retrieved. Any reliability claim is time-bound.
5. **Commercial-tool opacity.** No vendor in the retrieved sources disclosed a full methodology or allowed independent audit ([S3]). Vendor accuracy claims cannot be reproduced by outsiders.
6. **An evidence gap, not proof.** No source retrieved demonstrates reliable authorship determination on actual university assignments at scale. That absence is a documented gap. It does not prove detectors never work; it means the claim's strong version is unestablished.

---

## Practical implications for students and faculty

### For students

- **Keep evidence of your process.** Drafts, version history, notes, and outlines are the most practical defense against a false accusation — they are what cleared Quarterman ([S2]).
- **Know that style is not proof.** Writing in simple, predictable English — common for non-native speakers — can raise a detector's score without any AI involvement ([S1]). A high score is not a finding of misconduct.
- **Ask how a flag will be used.** If you are flagged, you are entitled to know whether the tool's output is being treated as evidence or as a lead, and to respond with your own work ([S2]).

### For faculty and administrators

- **Do not treat a detector score as a verdict.** The creator of GPTZero himself warns against "definitive academic decisions" from detector output ([S2]).
- **Use detectors, if at all, as one lead among many.** UC Davis advised professors to use "a variety of tools, along with our own analysis of the student's work, to reach a preponderance of evidence rather than relying on a single tool" ([S2]).
- **Build in a human conversation before any referral.** Richard Culatta of ISTE urged universities to avoid elevating detector-based suspicions to disciplinary action and to ask students to show their work first ([S2]).
- **Weigh the arithmetic of false positives.** Vanderbilt's reasoning is instructive: even a 1% false-positive rate, applied to tens of thousands of submissions, means hundreds of wrongly accused students ([S3]).
- **Watch for disparate impact.** Given documented bias against non-native writers and demographic disparities ([S1], [S3]), any detector-based process should be monitored for who gets flagged.
- **Prefer transparent, process-based integrity policies.** Clear rules on AI use, disclosure requirements, and assessment designs that make authorship visible are more defensible than reliance on opaque commercial classifiers ([S3]).

---

## What would change this conclusion

The verdict — not supported as stated — would change if credible, independent evidence showed that detectors reliably determine authorship of real university assignments. Specifically:

- **Large-scale, peer-reviewed field studies** on genuine student assignments (not lab text or test essays), reporting false-positive and false-negative rates low enough to support high-stakes decisions.
- **Independent audits** of commercial detectors, with disclosed methodology, that reproduce vendor accuracy claims.
- **Robustness under ordinary editing and paraphrasing**, since current accuracy collapses when text is paraphrased ([S3]).
- **Evidence that the bias against non-native writers and demographic disparities has been eliminated** in current tool versions ([S1], [S3]).
- **Current (2025–2026) benchmarks**, since all evidence here is time-bound to 2023–2024.

Absent such evidence, the claim's strong version remains unestablished, and institutions should treat detector output as a signal to investigate — never as a determination.

---

## Methods and validation note

This fact check was assembled from a documented source log (`sources.md`) recording what was retrieved and how. Research used web search and page fetches; each source is marked as *fetched* (page body read) or *snippet/secondary only* (seen through a summary).

- **Links resolve.** The cited links in the references list below were retrieved during research: the Guardian article ([S1]) and the USA TODAY article ([S2]) were fetched and read; the Wikipedia summary ([S3]) was fetched and used only as a discovery/index source pointing to primary studies. Links that could not be fetched (for example, the Washington Post test) are not presented as verified.
- **Claims map to sources.** Every empirical claim in this article carries an inline citation to [S1], [S2], or [S3], and each maps to an entry in `sources.md` and in the references list below. Where a figure is second-hand, the text says so.
- **No checking scripts are delivered.** Helper checks were kept internal; this document is the deliverable.

---

## References

- **[S1]** Sample, Ian. "Programs to detect AI discriminate against non-native English speakers, shows study." *The Guardian*, 10 July 2023. Reporting on Liang, Yuksekgonul, Mao, Wu, and Zou, "GPT detectors are biased against non-native English writers," *Patterns* (Cell Press), July 2023. https://www.theguardian.com/technology/2023/jul/10/programs-to-detect-ai-discriminate-against-non-native-english-speakers-shows-study
- **[S2]** Jimenez, Kayla. "Professors are using ChatGPT detector tools to accuse students of cheating. But what if the software is wrong?" *USA TODAY*, 12 April 2023. https://www.usatoday.com/story/news/education/2023/04/12/how-ai-detection-tool-spawned-false-cheating-case-uc-davis/11600777002/
- **[S3]** Wikipedia, "Artificial intelligence content detection." Encyclopedic summary used only as a discovery/index source; it aggregates and cites primary sources including Weber-Wulff et al. (2023), Turnitin statements, the Originality.AI/Undetectable.ai study, OpenAI's classifier withdrawal, institutional opt-outs, and Common Sense Media (2024). https://en.wikipedia.org/wiki/Artificial_intelligence_content_detection
