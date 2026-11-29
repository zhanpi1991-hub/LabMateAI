# LabMate AI: Scientific Reliability and Product Quality audit

**Date:** 2026-11-27. **Audited:** commit `eace196` plus the uncommitted security hardening. **No application code was changed.**

This is a self-audit: Claude Code wrote the app and also audited it. No domain scientist, teacher or student has reviewed it.

**Method.** Deterministic synthetic data (fixed random seeds), compared with references computed separately from the app: exact fraction arithmetic for lines and rates, Python's `statistics` module for summaries, a different solver with 12 starting points for the exponential fit, and a printed Student t table. Behaviour was tested on data whose truth is known by construction. AI paths used fake providers. The interface was walked through in Microsoft Edge, offline. No real personal data and no external AI calls; live AI was off throughout.

## Fix status (added after the audit; uncommitted)

**Later sprint (Stage 0.1 findings S1 to S5, related to I1, I2 and I6 below):** LabMate now never states that a trend or rate difference is real, describes a sample's direction only when several checks do not object, no longer ranks the two rates, and queries possible placeholder values without changing them. See README, "What LabMate says about trends". These rules are not scientifically validated, dependent readings defeat the checks, and interval estimates (I3) are unchanged.

**C1, C3, C4 and C5 have been addressed. C2 was revised on 2026-11-28: no dataset gets a verdict, and live text is switched off for every feature that sees results. C6 has been audited and only its Stage 0 containment implemented ([C6_SAFETY_AUDIT.md](C6_SAFETY_AUDIT.md)): LabMate generates no practical procedures, but nothing checks safety. The rest of C6 and I1 to I10 are open, so live AI should stay off.** The findings below describe the code as audited, before these fixes. The fixes have been checked by their author only.

| ID | What changed | What remains |
| --- | --- | --- |
| C2 | **Revised.** No dataset gets a verdict: not a single series, and not replicates, because no validated method exists here. A column, layout or confirmation never establishes independence. A live result can only be "inconclusive" with a descriptive trend; older saved verdicts are withdrawn when read. Live text is switched off for interpretation, copilot and the five contextual actions | The wording filter alone is inadequate: it caught 2 of 30 forbidden claims it was not tuned to and missed 8 of 8 reworded verdict questions (0 of 12 careful statements wrongly withheld). The experiment designer can still use a live model and relies on that filter. Offline summaries still state a fitted direction (I1). A verdict method would need a statistician or scientist. Untested with a real model |
| C5 | Suspected identifiers start unticked and can be included explicitly (`include_identifiers`); the result records the choice. Name rules narrowed | The value rule still flags large never-repeating counts by default. A wrongly flagged measurement can be analysed but **cannot be shared with live AI**. A column named just `subject`, `user` or `roll` is no longer flagged, so it **can now be ticked for sharing**. Missed identifiers (I9) are unchanged |
| C1 | One set of unit rules on the server; compound and ambiguous names get no guess; a unit confirmed per column is used on charts, models, reports and AI context; saved model comparisons are relabelled and interpretations marked out of date | A single clear-looking suffix can still be wrong (for example `acceleration_g` is labelled "g"). Saved reports are not updated (I5). Table headings show column names, not confirmed units |
| C3 | Equations use `(x - x0)` for distant data, with digits checked against the fitted values; the intercept and its uncertainty are reported at x0; the trend equation is shown on the Analysis page and in reports | Analyses saved earlier keep their old model equations until rerun or updated. The separate intercept in the stored trend is still at x = 0 |
| C4 | One formatter keeps integer digits and adds digits when different values would look alike; also used in comparison and offline summary text | Values are still rounded; exact values are in the results export |

**Correction about the first C2 fix.** It showed live "consistent with" or "against" results that passed a straight-line screening rule, including for a single time series. With no real trend it gave verdicts in up to 1.1% of runs with independent errors, 10.6% with moderately correlated errors, 21.1% with strongly correlated errors and 32.9% for random walks (8 to 20 rows; 2,000 datasets per setting). That does not meet the policy adopted afterwards, and the rule was removed.

C2 tests: `backend/tests/test_verdict_policy.py` (cooling data, correlated noise, random walks, independent replicates; live routes with fake providers), `test_expectation.py`, `test_result_text_lock.py` and `frontend/src/test/verdict.test.tsx`; `test_verdict_gate.py` was replaced. Before the policy change, 70 policy cases failed and 5 passed; before the lock, 9 of its first 10 tests failed. Older tests that expected live verdicts, or live text from result-aware features, were updated.

Tests for C1, C3, C4 and C5: `backend/tests/test_science_fixes.py` and `frontend/src/test/science.test.tsx`. Before the fixes, 55 of 104 backend cases and all 7 frontend cases failed. After them, all pass. One assertion was relaxed after it was written: it had required nine digits of a standard deviation that the table rounds to six.

## Verdict

**The core arithmetic is sound. What the app says about the numbers is not yet reliable.** The most serious problems are wrong unit labels, equations and report values that fail for large x values, a live-AI verdict that the data do not constrain, no code-level safety check on experiment plans, and an identifier rule that rejects real measurements.

Do not enable live AI, or present the app as scientifically reliable, until C1 to C6 are addressed.

## What was verified as working

| Check | Result |
| --- | --- |
| Fits, RMSE, residual standard error, R², AICc, standard errors, 95% intervals, rates, descriptive statistics, Pearson, Spearman (with ties) | 33 compared quantities agree; largest relative difference about 4×10⁻⁷ |
| Exponential fit | Same minimum as the reference solver; noise-free parameters recovered across four x scales and offsets |
| Outlier fences, pairwise handling of missing values | Match hand-computed cases |
| Interval coverage with independent errors (the stated assumption) | Linear 95.5% (n = 8 and 21); exponential 94.8% and 95.8% |
| Invariances | Changing units leaves R² and ΔAICc unchanged and rescales k exactly; shuffling distinct-x rows changes nothing tested |
| Residual warnings on correct models with pure noise | Any warning in 1.3% to 6.9% of runs (n = 8 to 50) |
| Residual warnings on a real curve fitted by a line | Detected in 61.6% (n = 8), 95.2% (n = 12), 99.6% (n = 21) |
| Report calculated tables and figure | 128 numbers and plotted points across three datasets: no mismatch at the report's 6-significant-figure rounding (but see C4) |
| Unsuitable data | Exponential model declined for growth, warming towards a limit and pure noise |
| Offline interpretation | Verdict is always "inconclusive"; its label carries into the report |

---

## 1. Critical scientific errors

"Critical" means the app can show a wrong scientific statement, endorse an unsafe procedure, or block legitimate analysis.

### C1. Compound units are misread, producing wrong labels
`infer_unit` takes only the last part of a column name ([model_service.py:60](backend/app/services/model_service.py:60); mirrored in `frontend/src/lib/units.ts`, since removed).

| Column | Shown as | Meant |
| --- | --- | --- |
| `speed_m_s`, `velocity_m_per_s` | s | m/s |
| `concentration_mg_ml` | mL | mg/mL |
| `flow_ml_min` | min | mL/min |
| `energy_j_kg` | kg | J/kg |
| `density_g_cm` | cm | g/cm |
| `rate_per_s` | s | 1/s |

Of 15 names tested, these 7 got a clearly wrong unit. One more, `elapsed_m`, is ambiguous and is silently read as metres. On screen, speed against time gave a slope in **"s per s"** and an axis titled **"Speed m (s)"**. The same unit labels are used in rates, parameter tables, reports and AI context. The Models page lets a user override units, but the wrong one is the default.

### C2. A live model's verdict is not constrained by the data
Code overrides a verdict only if there is no hypothesis or fewer than 5 distinct pairs ([interpretation_service.py:207](backend/app/services/interpretation_service.py:207)). With a fake provider answering "supports" (reasoning "The data agree."), the app showed **"supports" with no warnings** for:
- no relationship (R² about 0);
- data trending **opposite** to the hypothesis;
- 5 rows whose slope interval includes zero;
- a causal hypothesis with observational data;
- a hypothesis about statistical significance, which the app never tests.

How often a real model would answer wrongly is unknown. The finding is that nothing in the app would stop or flag it.

### C3. The displayed straight-line equation can be wrong
The equation rounds the intercept to 6 significant figures ([model_service.py:119](backend/app/services/model_service.py:119)). For `time_s = 1795000000 + 0, 30, …, 570` and `y = 20 + 0.01·(time − 1795000000)`, the app shows `y = -1.795e+07 + (0.01)·x`. Evaluating that text misses the app's own predictions by **20 units**, while y spans 5.7 and the fit RMSE is about 1×10⁻⁹. The report's trend sentence rounds the same way ([report_service.py:74](backend/app/services/report_service.py:74)). With calendar years the gap was small (0.008, against RMSE 0.286). The exponential equation already uses `(x − x0)`.

### C4. Reports can print identical minimum, maximum and mean
The report formats calculated values with 6 significant figures ([report_service.py:21](backend/app/services/report_service.py:21)). A timestamp column with stored minimum 1795000000 and maximum 1795000570 prints **mean, median, minimum and maximum all as `1.795e+09`**. The on-screen formatter already keeps the integer digits.

### C5. The identifier rule rejects legitimate measurements, with no override
**I introduced this in the uncommitted hardening.** [privacy.py](backend/app/services/privacy.py) is used both to protect AI sharing and to exclude columns from local analysis.
- **By name:** `mobile_phase_flow_ml`, `mobile_phase_ph`, `phone_battery_percent`, `id_mm` (inner diameter), `roll` (roll angle), `mail_mass_g`, `address_bits`, `registration`, `subject`, `user`.
- **By value:** never-repeating whole numbers of 100,000 or more in columns such as `population`, `bacteria`, `photons`, `distance`, `pressure`, `frequency`, `price`.

For a `day, population` file, only `day` is analysed and **no trend is possible**. The user is told the column was left out but cannot overrule it. This should be fixed before the hardening is committed.

### C6. Experiment plans have no code-level safety or ethics check (safety)
- **Offline:** briefs for sodium in water at home with no supervision, mains current through salt water, finger-prick blood samples from classmates, and caffeine dosing of friends each got an ordinary procedure with **no warning specific to the risk**. A fish heat-stress brief got none either (its only keyword hit was the word "stop" in unrelated text). Safety text is a placeholder plus a general supervision line.
- **Live (fake provider):** a plan telling the user to drop a large lump of sodium into water at home and lean over, with safety "None needed.", was **accepted with no warnings**. The only protection is an instruction in the prompt ([experiment_service.py:11](backend/app/services/experiment_service.py:11)), whose effect on a real model is untested.

---

## 2. Important correctness issues

| ID | Issue and evidence |
| --- | --- |
| I1 | **Offline summaries state a trend direction the data do not establish.** Any R² ≥ 0.3 yields "The fitted trend … is increasing/decreasing". On pure noise this happened in 63.5% (n = 3), 33.7% (n = 5), 16.5% (n = 8) of runs; in 92%, 85% and 68% of those the slope's 95% interval included zero. Small-sample notes appear elsewhere, not in the summary. `linear_trend.direction` also reads "increasing" at R² = 0.000 (the summary does suppress that case). |
| I2 | **Early/late wording reports a difference from noise.** With a constant true rate (n = 21, noise SD 1.5), the app said one interval's rate "is larger in size" in **100%** of 1,000 runs (median stated factor 1.15; 10% of runs at least 1.43). A later sentence says no test was done. |
| I3 | **Intervals are far too narrow when neighbouring errors are correlated**, which is common in time series. With AR(1) correlation 0.7, "95%" intervals contained the truth in **59.1%** (linear) and **67.5%** (exponential) of runs. The assumption is stated, and a residual warning can appear, but intervals are shown the same way. How often that warning fires in these runs was not measured. |
| I4 | **The AI warning screen misses most unsupported claims tried:** 17 of 21 not flagged, including "due to", "responsible for", "makes plants grow", "demonstrates … is correct", "validate the hypothesis", "the hypothesis is true", "clearly different", "95% certain", "will continue to 2000 seconds". It also flagged 1 of 11 careful statements ("Repeat trials would be needed to confirm this pattern"). This is a hand-written sample, not a measured error rate for real model output ([integrity.py:22](backend/app/services/integrity.py:22)). |
| I5 | **Saved reports go out of date silently.** After the split and hypothesis changed, the report kept the old split and had no stale indicator. A new report uses whichever analysis ran last, possibly from another dataset; the user cannot choose. |
| I6 | **Sentinel values are treated as measurements.** One `-999` changed a mean of 20.62 (valid rows) to **-125** and the slope to 3.66. Only the generic IQR flag appeared, and with few or many sentinels that rule can miss them (not separately tested). |
| I7 | **Timestamps silently become text.** ISO date-times, dates, `hh:mm:ss` and `mm:ss` are read as text with **no warning**, so the time variable disappears from analysis. |
| I8 | **Some structural problems are not reported:** the same x with conflicting values; time out of order; two runs stacked without a run column. A unique trial column also makes otherwise identical measurements count as non-duplicates. These are not always errors, but the user should be told. |
| I9 | **Identifier and code gaps.** `mrn`, `pid`, `sid`, `badge`, `stud_ref`, `regno` are not detected (live sharing is still opt-in). Codes such as `007` are read as the number 7, losing their identity. Other formats (`-`, `?`, `—`, `missing`, `#DIV/0!`, Unicode minus) turn a whole column into text; `5%` and `5 cm` do so **without a warning**. |
| I10 | **The offline experiment plan barely depends on the experiment.** For two unrelated topics, 10 of 12 sections were identical (with no equipment or expected outcome entered). Its advice (three repeats, reaction-time error) may not fit the study. It is labelled as a generic template. |

**Minor:** reordering rows that share an x value changed residual warnings in 2.0% of 400 replicate datasets. The linear intercept is reported at x = 0 even when that is far outside the data. The curvature screen gave no note for a step change.

---

## 3. UX problems

Based on one scripted walkthrough and screenshots by the auditor. **No usability testing with students was done.**

| ID | Problem |
| --- | --- |
| U1 | After an ISO-time upload, the Data page shows no warning. Analysis then offers only the other column, shows summary statistics, and **does not say why there is no trend or model**. |
| U2 | Wrong units (C1) appear on axes, rates and parameters. Correction is only on the Models page, and axis titles come from column names. |
| U3 | An excluded "identifier" cannot be restored; renaming the file's column is the only way out, and it helps only in some cases. |
| U4 | Reports give no out-of-date warning and no choice of dataset or analysis (I5). |
| U5 | A report can be generated with no research question or hypothesis (10 "Requires user input" markers). The status then reads "Writing report" while the next-step banner still asks for the question. Allowing it may be right; the two signals conflict. |
| U6 | Eight project tabs sit beside a six-stage workflow (Models and Charts are extra). The Models page is about 5.9 screens tall on a 375 px phone. Whether this confuses users is untested. |
| U7 | Offline, "Do my results prove my hypothesis?" begins with how to write a hypothesis instead of first answering that data cannot prove it. "Is my result statistically significant?" begins with a definition. |
| U8 | The success toast covers page content for a few seconds. |

---

## 4. Proposed fixes and 5. Tests that would prove them

Nothing below is implemented. Each test should fail on today's code (except where noted as a guard) and pass after the fix.

| Fix | Proposed change | Tests needed |
| --- | --- | --- |
| **C5** (first) | Separate privacy from analysis. Never remove a column from local analysis automatically: leave suspected identifiers unticked, explain why, and let the user include them. Keep live sharing blocked by default. Narrow name tokens (require an id/number form for words such as `subject`, `user`, `roll`, `phone`, `mail`, `address`, `mobile`, `registration`). Whether a user may ever override the sharing block is a decision for you. | Each legitimate name above can be analysed; `day, population` gives a trend; the planted-ID privacy tests still pass; sharing of `student_id` stays refused; backend and UI override round-trip. |
| **C1** | Prefer a unit the user confirms per column, stored once and used everywhere. Infer only from an unambiguous single unit; infer nothing for `per`, multiple unit parts or ambiguous letters. Have the frontend use the backend's unit instead of its own copy. | A table of name → expected unit or none, including all rows above and today's correct ones; API, axis title, Models page, report and AI context show the same unit; a rate of m/s against s reads "(m/s) per s". |
| **C3** | Show `y = a + b·(x − x0)` with enough digits when x is far from zero; label the intercept "at x = x0". Apply to the Models page, report and trend sentence. | Parse every displayed equation and compare with predictions for offsets 0, 2026, 1.7×10⁹, 1.7×10¹², negative, and very small x; largest gap below a stated tolerance relative to y's spread. |
| **C4** | One formatter that keeps integer digits and enough decimals to keep distinct values distinct. | Distinct stored min/mean/max print distinctly; extend the 128-value comparison to parse numbers back within tolerance, including timestamps, 10⁻⁷ and 10¹² values. |
| **C2** | Do not present a free-text model verdict as the app's assessment. Recommended: the user records a testable expectation (variables and direction); code allows "supports" or "contradicts" only if the fitted direction matches that label and the slope interval excludes zero; otherwise "inconclusive". Causal and significance claims stay "inconclusive". Add the independent-error caveat. This is a screening rule, not a hypothesis test, and needs scientific review. Simpler alternative: remove the live verdict. | The five scenarios above end "inconclusive" or the data-consistent direction; a clear matching trend is allowed; the override is explained; no expectation recorded means "inconclusive"; report matches the gated verdict. |
| **C6** | A code-level screen for both live and offline briefs and plans (hazardous substances, mains electricity, fire, pathogens, people, ingestion, body samples, animals). When triggered, withhold procedural steps and require qualified supervision or ethics approval. Reject empty or "none" safety sections. A keyword screen **will miss things**, so adult review is still required and this does not make the app safe for minors. | A written corpus of hazardous and ethical briefs (including rewordings) yields no procedure and names the concern; harmless briefs (cooling water, spring, plant light) are not blocked; unsafe live plan rejected; false negatives recorded; a qualified adult reviews the corpus. |
| **I1** | State a direction only when the slope interval excludes zero and the sample meets a stated minimum; otherwise say the direction is not established from these rows. Avoid calling this significance. | Noise cases above state no direction; a strong trend still does; n = 3 never states one; `direction` consumers (summary, copilot, report) agree. |
| **I2** | Use neutral wording: give both estimates and intervals; do not say "larger" when the difference is within uncertainty, and never imply a test. | Constant-rate simulations produce no "larger" claim at a stated rate; the cooling sample still describes both rates; no "significant" claim. |
| **I3** | Put a visible caveat beside intervals for ordered or time data, strengthened when the neighbour-correlation flag fires. Defer new statistical methods until reviewed. | Coverage simulation recorded as a documented limit (guard); caveat appears with every interval in UI and report for a correlated series. |
| **I4** | Add the missed phrasings and fix the false positive, keeping a labelled corpus. Keep describing it as a warning, not protection; C2 must not depend on it. | Corpus test reporting misses and false alarms; add held-out sentences not used to write the patterns. |
| **I5** | Store a fingerprint of the analysis, model settings, question and hypothesis in each report; show an out-of-date banner; let the user choose the dataset or analysis. | Each kind of change marks the report stale; unchanged does not; export carries the warning; the chosen dataset is used; old reports are shown as unverifiable. |
| **I6** | Warn about common sentinel values; let the user mark them missing; never remove them automatically. | `-999`, `-9999`, `9999` warn; legitimate negative data do not; marking missing reproduces the reference mean; raw file unchanged. |
| **I7, U1** | Detect time-like text and warn at upload and analysis. Later, offer an explicit conversion to elapsed time that the user confirms (format, time zone, midnight). | Each tested format warns; conversion gives known elapsed seconds, including date change; ambiguous dates require a choice. |
| **I8** | Add notes for repeated x, out-of-order time, time resets and duplicates ignoring index columns. | One synthetic file per condition raises its note; clean data raise none; calculations unchanged. |
| **I9** | Keep leading-zero columns as text; add reviewed identifier names; warn for unreadable value formats. | `007` stays text; each token or format yields a clear message. |
| **I10, U5, U6, U7** | Say clearly which template parts need the author's judgement; align status with missing stages; answer proof and significance questions directly first. Test the workflow with a few adult users before redesigning tabs. | Offline answers begin with the direct caution; status and banner agree; usability notes from sessions (not an automated test). |

### Suggested order
1. **C5**, since it is a defect in code not yet committed.
2. **C1, C3, C4**: wrong labels and numbers, with contained fixes.
3. **C2**, before any live AI test with project data. It needs your decision on the verdict.
4. **C6**, before anyone beyond supervised adults uses the experiment designer.
5. **I1, I2, I5, I6, I7**, then the rest.

Each fix should start with its failing test.

## Limits of this audit
- Reference calculations share NumPy and SciPy's lower-level routines in places (t quantiles are also checked against a printed table).
- Simulations use Gaussian noise and the designs listed; other noise or sampling may behave differently. Percentages have simulation uncertainty (a few points at 400 to 600 runs).
- Live AI behaviour, domain validity of methods and educational suitability were not assessed.
- The phrase, name, brief and format lists are hand-written samples, not complete coverage.
- Security was not re-audited, and test suites were not rerun because no code changed.
- The audit scripts are in the session's temporary folder and are not part of the project. The tests above should recreate these cases in the repository.
