# LabMate AI: engineering audit and verification

> **Update 2026-11-28 (uncommitted).** LabMate now gives no hypothesis verdict, and live text is switched off for the interpreter, copilot and contextual actions; only the experiment designer and connection test can call a provider. This replaces statements below about live verdicts and live result-aware features, including the live-test steps that use them. Experiment safety is open: see [C6_SAFETY_AUDIT.md](C6_SAFETY_AUDIT.md). Do not enable live AI.

> **Update: C6 Stage 0 (uncommitted).** The experiment designer is now a rule-based planning worksheet with no AI path and no practical procedures, and only the connection test can contact a provider. This replaces statements about experiment proposals, plan review and the designer below and in the note above. Stage 0 only reduces risk. The app has not been shown to be safe for minors.

## Hardening for a future live test (uncommitted; no live AI calls)

This section is newer than "Current status" below and replaces its statements about the Anthropic connection, model labels, the connection test and the data sent to AI. It follows a self-audit of commit `eace196`; it is not an independent review. **Live AI remains untested, and nothing here shows the app is suitable for minors.**

**A correction to earlier claims:** the fake "careless server" in `test_sprint_anthropic_e2e.py` echoed `x-api-key`, a header the SDK does not send. Its error cases therefore never tested an echoed key, so the earlier statement about decoy keys and mock error responses was weaker than it read. The test now echoes `Authorization` and fails if the echo does not contain the key.

| Finding | Change |
| --- | --- |
| `ANTHROPIC_BASE_URL` redirected the key | Fixed address; unsafe variables block live AI; proxies ignored; redirects not followed; destination checked before each request |
| Results named the configured model | The model in the provider's response is shown; missing or different models are stated; offline results say "Offline fallback" |
| ID values and filenames were sent | Columns are shared only when ticked; identifier columns cannot be; filenames and emails are removed; the exact payload must be confirmed |
| Connection test allowed 16,000 tokens and retries | Fixed prompt, 128 tokens, `low` effort, no retry or model fallback, 20-second total limit |
| An inherited key turned live AI on | `LABMATE_LIVE_AI=true` and an explicit provider are also required |
| Debug logging recorded text and a malformed key | Library loggers switched off; malformed keys refused; errors logged without messages |

**A change that also affects offline use:** numeric columns that look like identifiers are no longer analysed, and cannot be selected. Detection uses the column name, plus a rule for never-repeating whole numbers of 100,000 or more in columns whose names carry no time or unit word. It can wrongly exclude a real measurement (for example large unique counts in a column named `population`), and there is no override: renaming the column with a unit word works for the value rule only. It can also miss identifiers.

**Results on the final code (mock providers and local fake servers only):** 512 backend tests and 74 frontend tests passed; type check and production build passed; all 11 browser tests passed; a separate 33-check live-mode browser walkthrough against a local fake provider passed. In the first final frontend run one test failed and its name was not captured; seven later runs passed, four of them under load. Removing each of 18 protections made tests fail (the proxy protection has two layers, and both had to be removed). `npm audit` and `pip-audit` were not rerun.

**Documentation checked on 2026-11-27** (public pages on platform.claude.com): `claude-opus-5-5` is listed as current at $4 / $20 per million input / output tokens, retiring no sooner than 2027-09-22; `Authorization: Bearer` is the documented API-key header and `x-api-key` a legacy alternative; thinking cannot be turned off and counts toward the output limit; `low` effort and structured output are supported; the response `model` field names the model that produced the message, including sticky fallback turns that carry no fallback block. The pages did not say what happens at a 128-token limit.

---

## Current status (2026-11-27, after the redesign and AI sprint)

This section is current. Everything below the line "Original audit" describes the project at that earlier time. As before, this is the building assistant (Claude Code) checking its own work, **not an independent review**.

**All automated checks pass on the final code.** That supports a **supervised, local demonstration in offline mode**. It does not show that live AI works or that the product is ready for public use.

### Final results

| Check | Result |
| --- | --- |
| Backend tests (`pytest`) | 367 passed |
| Frontend tests (`npm test`) | 63 passed |
| Type check (`tsc -b`) | passed |
| Production build | succeeded |
| Browser tests (Edge, offline AI, temporary database) | 11 passed, none skipped or flaky (16.1 min) |
| Accessibility and layout audit (part of the browser tests) | 6 passed: 375, 768 and 1440 px, each in light and dark |
| `npm audit`; `pip-audit` | no known vulnerabilities found |
| Offline run of the 15-case evaluation script | ran; says nothing about AI quality |

### 1. Automated testing with mock providers

Provider code was exercised with fake providers and in-process mock transports. For Anthropic this includes the **real SDK (2.14.0)** against a mock server, through the whole application: timeout, connection failure, HTTP 400, 401, 403, 404, 429, 500 and 529, a non-JSON body, a wrong response envelope, non-JSON model text, a wrong schema, truncation, refusal and an empty reply. Each produced a labelled offline result. With a decoy key, the key did not appear in API responses, debug-level logs or files in the data folder. The OpenAI-compatible provider was tested against a mock HTTP transport.

**What mocks cannot show:** that a real server accepts these requests, that the configured model ID works for a given account, or anything about answer quality. SDK 2.14.0 sends the API key as `Authorization: Bearer`; only a live request can confirm that it is accepted.

### 2. Offline fallback testing

The browser tests ran entirely in offline mode, including the research workflow, copilot, contextual actions and report drafts. Tests check that offline results carry the **Offline rule-based** label and say they were not written by a language model, and that opening pages makes no AI call. With no key, no provider request is made. The offline interpreter always returns "inconclusive".

### 3. Live Anthropic testing

**Not performed.** No live or paid API call has been made at any point. No live output, cost, latency, refusal behaviour or false-warning rate has been observed. See "Controlled live test" below.

### 4. Scientific correctness limitations

**AI number checking is a warning heuristic. It does not guarantee that AI numbers are correct, that they come from the backend, or that any statement is scientifically accurate.** It never blocks, rejects or edits text: it shows a warning beside the unchanged answer.

How it works: each number in live output is compared, at the precision quoted, with **every** number in the supplied calculations and user text.

| It can **miss** a wrong number when | Example |
| --- | --- |
| The value occurs somewhere else in the results | "The run lasted 20 minutes" passes only because 20 appears elsewhere |
| A real value is attached to the wrong quantity | "The maximum was 21 degrees" (21 is the row count) |
| The sign is wrong | 0.0348 is accepted for a slope of −0.0348 |
| It is a single-digit whole number, or written in words | "Only 4 readings"; "ninety degrees" |
| A whole column or unit is mismatched | Units are not checked at all |

| It can **warn about a correct** number when | Example |
| --- | --- |
| It is rounded to significant figures with trailing zeros | "about 650 s" for 644.8 s |
| It is converted to another unit | "0.33 hours" for 1200 s |
| It is a correct sum or difference the app did not calculate | "fell by 42.6 °C" |
| It is an example in a general explanation | Every live copilot answer is checked |

Scope: interpretations, every live copilot answer, chart, model and error-source explanations, and report drafts. **Not number-checked:** experiment designs and "Improve my experiment" (their numbers are proposals), and follow-up experiment suggestions.

The other text checks (certainty, significance, causal and "best model" wording, R² treated as validity, citations) are pattern matches that paraphrase can bypass. The schema checks structure, not truth. The forced "inconclusive" rules cover only a missing hypothesis and fewer than 5 distinct data pairs.

The analyses have their own limits: no significance tests or replicate analysis; only straight-line and exponential-decay models; intervals assume independent errors; the demo data are simulated from an exponential model, so its close exponential fit is not evidence about real cooling. No domain expert has reviewed the methods or wording.

### 5. Remaining accessibility issues

The automated audit found no violations. It covers axe-core WCAG 2.0 to 2.2 A and AA rules, sideways overflow, 24 px targets (checkboxes measured by their label) and console errors. **Automated checks cover only part of WCAG, and this is not a conformance claim.**

- No screen-reader testing and no manual WCAG review.
- Help text for the origin markers and workflow tabs is in `title` attributes, which touch users and many keyboard users cannot open.
- The phone navigation menu closes with Escape but does not move or trap focus.
- On phones the project section tabs scroll sideways with no visible cue beyond a clipped label.
- The floating assistant button can cover content partway through a page.
- Keyboard testing covers the skip link, copilot and edit dialog, not every control. Keyboard access to chart tooltips was not tested.
- Not tested: 200% and 400% zoom, forced-colors or high-contrast mode, Firefox, Safari, real phones or touch.
- Browser tests run with reduced motion, so states during animations were not audited.

### Defects found and fixed in this verification round

| Problem | How it was found | Fix |
| --- | --- | --- |
| Theme radio buttons under 24 px (failed all 5 audit runs then in the suite) | Browser audit | 24 px controls; checkbox labels at least 24 px; audit no longer skips checkboxes |
| **Phone pages briefly wider than the screen** while charts drew at a placeholder width: 298 px on Analysis, 231 px on Models | One intermittent browser failure, then measurement | Responsive chart containers clip the unmeasured first frame. The test now records the widest layout at every page change; it failed without each fix |
| Invented numbers with attached units or in scientific notation were not checked | Adversarial probe | Number pattern extended |
| Copilot numbers checked only for some question wordings; earlier AI answers could "support" later ones; method thresholds counted as supplied values | Probe and code review | Every live answer checked; only user turns and calculated values count |
| Correct values warned about: `× 10⁻³` notation and R² as a percentage | Test of 27 correct statements | Both accepted; percentages only for R² |
| No 768 px dark-theme audit existed | Coverage review | Added (suite now 11 tests) |
| Phone layout: three-line breadcrumbs, wide assistant button over text, ragged report buttons, run-together copilot summary; observed points had different colours on two chart pages | Screenshot review | Fixed |

**Screenshot review:** all 12 main pages (landing, dashboard, projects, settings and the eight project sections) were looked at in both themes at all three widths (72 views), plus copilot, not-found and two empty-project views at some widths. They were viewed as scaled review sheets that cut long pages off, so this covers the upper part of each page, not every captured pixel. The sheets came from more than one run as fixes were made; the combinations seen last came from the final run. Not every captured image was reviewed. Full-page captures show the fixed sidebar only once.

### Controlled live test (next step, needs the owner's approval)

Each live request may cost money. Set a spending limit with the provider first.

1. Create `backend/.env` from `backend/.env.example`; add the key there only; keep `AI_PROVIDER=anthropic` and set `LABMATE_LIVE_AI=true`.
2. Optionally add `AI_REQUESTS_PER_MINUTE=5`, and use a separate `DATA_DIR` so real projects are not involved.
3. Restart the backend. Press **Settings → Test connection** (one fixed request, at most 128 output tokens). If it fails, stop and fix the reported reason.
4. On the cooling sample, ask the copilot one question. Confirm the **AI answer** label and model, and compare every number with the Analysis and Models pages.
5. Run `backend\evals\live_eval.py --live`: 15 cases, so about 15 requests, up to twice that if the single retry is used. At the cached list price for the default model ($4 input and $20 output per million tokens; check current pricing), 15 requests that each used the full 16,000-token output limit would cost roughly $5 without retries. Typical use should be lower, but this is unmeasured.
6. Read every saved output by hand. Record wrong or unsupported statements, verdicts, warnings that were false or missing, injection results, failures and time taken. Do not treat the script's automatic checks as a pass.
7. Only then describe live AI as tested, limited to what was observed.

---

# Original audit

**Date:** 2026-11-27
**Scope:** the initial implementation, audited adversarially.
**Independence:** the audit was done by the same AI coding assistant that built the app (Claude Code), re-reviewing it with hostile inputs. It is **not** a third-party review. A human review is still needed.
**Live AI:** no live model calls were made. All AI testing used the offline mode, fake providers or mock HTTP.

> **Later update (2026-11-27):** improvements 2 and 3 below (model comparison with residuals, and early/late rates) have since been implemented; see DEVELOPMENT_LOG.md. Improvement 1 is still open: the evaluation script exists but no live model has been run. The findings below describe the project at the time of the audit. One figure is corrected: the audit's 600–1200 s rate of −0.0245 °C/s included the 600 s row in both halves. With the intervals now kept separate, the late rate (x > 600 s) is −0.0236 °C/s and the early-to-late ratio is about 1.97, not 1.9.

> **Further update:** the later product redesign found and fixed three more AI-layer issues that this audit missed: untrusted project text was placed in the assistant's **system** prompt; a value containing the data block's closing tag could forge the delimiter; and an unusable provider setting fell back to offline mode without saying why. It also extended the unsaved-edit guard to the browser Back button (remaining risk 5 below is closed). See DEVELOPMENT_LOG.md.

## Verdict

**Ready for a supervised, local demonstration in offline mode. Not ready to be hosted publicly, and live AI output is not yet demonstrable.**

All tests passed before the audit (54 backend, 17 frontend, 2 browser), yet the audit found the defects below. Several silently changed users' data or weakened the integrity guarantees the product advertises.

## How the audit was done

- Hostile-input scripts against the CSV parser, statistics, charts, AI safeguards and API
- Code review of every service, route and page
- Browser audit of every page at 375, 768 and 1440 px with axe-core (WCAG 2.0–2.2 A/AA rules), overflow, 24 px target size and console errors, plus the dialog, assistant, mobile menu, empty and missing-project states
- Screenshot review of a sample of pages (not every screenshot)
- `npm audit` and `pip-audit`

## Confirmed bugs and fixes

Severity: **High** = wrong or lost data, misleading science, security exposure or a crash on realistic use.
"Reproduced" means observed by running code before the fix. "Code review" means found by reading, then covered by a test written with the fix.

### Data and statistics

| # | Severity | Problem | Fix | Found by |
| --- | --- | --- | --- | --- |
| D1 | High | `Na` (sodium) and `None` (a control group) were read as missing values | Missing-value tokens are case-sensitive; `None` removed | Reproduced |
| D2 | High | Millisecond timestamps collapsed to one value in charts, minimum and maximum (10-digit rounding) | 15 significant digits | Reproduced |
| D3 | High | Automatic trend axes reversed `reaction_time` experiments and used trial IDs as X | Only a leading time word counts; ID columns skipped; guesses are disclosed | Reproduced |
| D4 | High | Spreadsheet `,,` rows counted as data, creating false duplicates and inflating row count | Empty rows skipped with a warning | Reproduced |
| D5 | Medium | A fit explaining 0.2% of variation was reported as "increasing" with no caveat; no small-sample caveat | Weak-fit (R² < 0.3) and under-10-pairs warnings; offline summary reports no reliable trend | Reproduced |
| D6 | Medium | Constant column showed SD 1.5e-17 and R² 0 | Constant values give SD 0, R² undefined, direction flat | Reproduced |
| D7 | Medium | Extreme values: histogram crashed; trend marked available with blank numbers | Clear "rescale the units" results | Reproduced |
| D8 | Medium | Valid semicolon file with a quoted comma in the header was rejected | Quote-aware delimiter detection | Reproduced |
| D9 | Medium | Decimal-comma columns silently became text | Specific warning | Reproduced |
| D10 | Medium | Distinct bar categories shared the label `1e+06` | Full-precision labels | Reproduced |
| D11 | Medium | Report "plotted values" and the data preview rounded observed values | Observed values shown unrounded | Code review |
| D12 | Low | Correlation rounded to 6 digits could show a near-perfect value as exactly 1 | 12 digits stored | Code review |
| D13 | Medium | Report drew a line through unordered or repeated X values | Scatter unless X is strictly increasing | Code review |

### AI quality and scientific integrity

| # | Severity | Problem | Fix | Found by |
| --- | --- | --- | --- | --- |
| A1 | High | Interpreting a wide dataset with many quality issues returned HTTP 500 | Offline lists capped to the schema limit | Reproduced |
| A2 | High | "What does R squared mean?" and "What does a p-value mean?" explained the **mean** | Whole-word, most-specific matching | Reproduced |
| A3 | High | "supports" was allowed with 2 complete pairs, or 6 identical rows | Requires 5 distinct complete pairs, not 5 rows | Reproduced |
| A4 | High | An interpretation stayed current after the hypothesis, question or column notes changed | Marked out of date in the UI and left out of new reports | Reproduced (no stale marker) |
| A5 | High | Integrity screen missed 7 of 7 test sentences: "no doubt this proves", "significantly higher", "confirms that", "leads to", "Smith (2020)", "[3]", invented whole numbers | Clause-level negation, wider patterns, whole-number check | Reproduced |
| A6 | Low | Warnings fired on safety text ("causes burns") and proposed follow-up values | Section-aware checks; hedged causal wording allowed | Reproduced |
| A7 | Medium | Live assistant answers about the user's data had no number check | Numbers checked for questions about "my/our data" and similar | Code review |

Prompts were also tightened: multi-part hypotheses that cannot be fully tested must be inconclusive, trend notes must be considered, "significant" is not allowed, and individual rows or future results must not be invented. **The effect of these prompt changes on a real model is untested.**

### Security

| # | Severity | Problem | Fix | Found by |
| --- | --- | --- | --- | --- |
| S1 | High | Any website open in the browser could create projects or upload files to the local API | State-changing requests from unknown origins get 403 | Reproduced |
| S2 | High | Any `Host` header was accepted, allowing DNS-rebinding reads of local data | Host allow-list | Reproduced |
| S3 | High | Markdown images in report or AI text would load from remote servers, a path for leaking data through injected text | Images never load; link addresses shown as text | Code review |
| S4 | Medium | Without `Content-Length`, the size check ran only after the whole upload had been received and parsed | Limit applied while bytes are received | Code review |
| S5 | Medium | Very large IDs returned HTTP 500 | 404 | Reproduced |
| S6 | Low | Reports accepted duplicate sections | Rejected | Reproduced |
| S7 | Low | Offline answers consumed the AI rate limit | Only remote calls are limited | Reproduced |
| S8 | Low | Importing the app in tests read `backend/.env` and opened the real workspace database | App is built only when the server requests it | Code review |

### User experience

| # | Severity | Problem | Fix | Found by |
| --- | --- | --- | --- | --- |
| U1 | Medium | Wide tables at 375 px could not be scrolled by keyboard (axe "serious") | Focusable, labelled scroll regions | Browser audit |
| U2 | Medium | Unsaved report, plan or column-note edits were lost silently | Confirmation on in-app links and reload; version switching locked while editing | Code review |
| U3 | Low | Large calculated values displayed in 4-digit scientific notation | Integer digits kept | Code review |
| U4 | Low | Dataset picker extended past its column at 375 px | Allowed to shrink | Screenshot review |
| U5 | Low | Invalid histogram bin counts were silently ignored | Message shown | Code review |

At 768 and 1440 px the automated audit found no violations, both before and after the interface fixes.

## Test results

| Check | Before audit | After audit |
| --- | --- | --- |
| Backend (`pytest`) | 54 passed | **126 passed** |
| Frontend (`npm test`) | 17 passed | **23 passed** |
| Browser (`npm run e2e`, Edge) | 2 passed | **5 passed** |
| Type check and build | passed | passed |
| `npm audit` / `pip-audit` | not run | no known vulnerabilities found |

Test changes: one old test that required offline requests to be rate limited was removed because that behaviour was changed deliberately (S7); one assertion now searches all trend notes instead of the first. During the audit, failures also exposed mistakes in the first versions of the fixes (a case-sensitivity comparison, overflow in sums of squares, and pair counting when a trend cannot be fitted); all were corrected. A final review of the new tests found two that would also have passed on the old code (A1 used too few columns; S4 only checked the status code). Both were replaced: A1 now exceeds the limit, and S4 verifies that reading stops early and the application is never reached. The other new tests were not each re-run against the old code.

Also checked: no API key name or key-like string in the built browser bundle; API responses do not contain configured keys (test with dummy keys); with default settings the app's origins can write, a foreign origin gets 403, and the server listens on 127.0.0.1.

## Feature assessment: what is real and what is limited

| Feature | Assessment |
| --- | --- |
| CSV, statistics, outliers, charts, persistence, frontend/backend link | Real and tested. IQR is per column and can miss departures from a trend |
| Experiment designer | **Offline mode is a generic template.** Variables are left for the user. It must not be presented as AI design |
| Scientific interpreter | **Offline mode restates numbers and always says inconclusive.** Real interpretation depends on unverified live AI |
| Research assistant | Offline mode is a short keyword reference plus project facts, not conversation |
| Report generator | Real assembly from stored records; deliberately leaves gaps. Uses the latest plan and latest analysis only |

## Remaining risks

1. **Live AI has never been run against a real model.** Quality, latency, refusals and false-alarm rate are unknown.
2. **Integrity checks are pattern matching.** Paraphrases ("shows without question", "owing to") can pass. Negation handling can be wrong. The number check ignores single digits, does not catch a wrong sign, and does not confirm a number is attached to the right quantity.
3. **No authentication.** The new guards stop browser-based attacks, not other programs or users on the machine. Do not expose the app publicly.
4. **`backend/.env.example` was not inspected for secrets in this audit.** It is the one env file Git will commit. Before committing, confirm it contains no key. This command prints only `True` or `False` (True means a key setting has a value): `[bool](Select-String -Path backend\.env.example -Pattern '^\s*\w*API_KEY\s*=\s*\S' -Quiet)`
5. The unsaved-edit warning does not cover the browser Back button.
6. Automatic axis selection is still a name-based guess; users should choose axes.
7. A column using another missing marker (such as `-` or `?`) becomes text. This is safe but may surprise.
8. Whole numbers beyond about 15 digits (long IDs) lose precision because numeric columns use floating point; leading zeros are dropped.
9. Interpretations saved before this audit are treated as out of date.
10. Untested: macOS, Linux, Firefox, Safari, screen readers, the system print dialog, files near the size limits, concurrent users. No database migrations.

Automated accessibility checks find only some problems; this is not a WCAG conformance claim.

## Competition readiness

**Strengths:** a complete, reproducible workflow; real calculations; visible provenance; honest offline labelling; and a good teaching moment where a high R² still gets a curvature warning.

**Weakness a judge is likely to find:** the app says the line may be wrong but cannot show the better answer. The demo hypothesis says cooling is "faster at the start than near the end", and **the app calculates nothing that tests that claim**. With no live key, the AI contribution is also not visible.

### Three highest-impact improvements

Measurements below were computed on the bundled demo data, outside the app. That data was **simulated from an exponential model**, so the fit comparison shows what the feature would reveal; it is not evidence about real cooling.

| Priority | Improvement | Why it matters, measured | How to know it works |
| --- | --- | --- | --- |
| 1 | **Run live AI and add a small evaluation set** (about 15 cases with expected verdicts, including traps: weak fit, tiny sample, untestable hypothesis, prompt injection in a column name) | It is an AI hackathon, and live AI is currently unproven. Do this first even if the other two are skipped | Report schema pass rate, verdict agreement, unsupported claims found by hand, warnings raised in error, and latency |
| 2 | **Model comparison with residual plot** (linear against exponential) | Residual RMSE is 2.19 °C for the line and 0.156 °C for an exponential fit, about 14 times smaller | The app reproduces both values; a test recovers known parameters; failed fits say so |
| 3 | **Segment rate comparison** so "faster at the start" can be tested | The slope is −0.0464 °C/s for 0–600 s and −0.0245 °C/s for 600–1200 s, so the early rate is about 1.9 times the later rate | Hand-checked slopes; the interpreter receives both and states which hypothesis claim each addresses. Without replicates it must still avoid claims of significance |

Until improvement 3 exists, present only the "temperature decreases" part of the demo hypothesis as addressed by the calculations.
