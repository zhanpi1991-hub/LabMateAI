# Development log

## 2026-11-27: exponential fit, residual analysis, rate comparison (no live AI calls)

**Added:** `services/model_service.py`; `PUT /api/analyses/{id}/models`; the Models tab and `components/ModelCharts.tsx`; model, residual and rate results in the offline interpreter, AI context (summaries only), assistant reference, report and integrity screen (flags "best/correct model" claims). Changing model settings marks an interpretation out of date. No new dependencies.

**Demo results (simulated data generated from an exponential model plus noise):** RMSE 2.19 °C linear, 0.156 °C exponential; AICc 40.3 and −67.4; exponential C = 20.9 °C, A = 58.9 °C, k = 0.001075 per s; early rate −0.0464 and late rate −0.0236 °C/s (split 600 s, 11 and 10 rows). Parameters and standard errors agree with SciPy `curve_fit` in tests.

**Problems found while building, and fixed:** the exact-fit threshold was too strict (meaningless AICc on exact data); a single-step dataset was accepted although its rate is unidentifiable; residual axis ticks were uneven with no zero; large rate numbers had uneven spacing; the first browser check of the shared residual scale compared two empty lists and so proved nothing (it now requires five exact tick labels on both plots). Frontend chart tests need a mocked element size because jsdom has no layout, and cannot check axis labels.

**Evaluation script:** the two-claim cooling case now accepts "supports" or "inconclusive", because the rate comparison describes the second claim. It has still only run offline.

**Final verification:**

| Check | Result |
| --- | --- |
| `pytest backend` | 190 passed |
| `npm test` | 37 passed |
| `npm run build` (type check included) | succeeded |
| `npm run e2e` (Edge; audit at 375, 768, 1440 px includes the Models tab) | 5 passed |
| `evals/live_eval.py` without `--live` | 15 cases ran offline |
| `npm audit` | 0 vulnerabilities (`pip-audit` not rerun; Python requirements unchanged) |

## 2026-11-27: live AI evaluation prepared, not run

Live testing was requested, but no provider is configured (`backend/.env` does not exist), so **no live API calls were made**. Added `backend/evals/live_eval.py` with 15 synthetic cases and `backend/tests/test_eval_harness.py` (offline and fake provider). The offline run completed all 15 cases; `--live` without a key exits with no calls. `pytest`: 128 passed.

## 2026-11-27: engineering audit (self-audit, no live AI calls)

Adversarial review of the initial build. Full findings, severities and risks: [AUDIT_REPORT.md](AUDIT_REPORT.md).

| Area | Changes | Regression tests |
| --- | --- | --- |
| CSV and statistics | `Na`/`None` preserved; empty rows skipped; quote-aware delimiter; decimal-comma warning; 15-digit precision; safer automatic axes; weak-fit and small-sample warnings; constant and overflow handling; unrounded observed values; honest report figure type | `backend/tests/test_audit_data.py` |
| AI and science | Wide-dataset crash; offline assistant matching; verdict needs 5 distinct complete pairs; stale interpretations; stronger integrity screen; assistant number check; tighter prompts | `backend/tests/test_audit_ai_security.py`, frontend tests |
| Security | New `app/security.py` (origin, Host, body limit); no remote images or links in Markdown; large-ID and duplicate-section handling; only remote AI calls rate limited | same file, `SafeMarkdown` test |
| Test isolation | Server app created lazily | `backend/tests/test_audit_isolation.py` |
| UX | Keyboard-scrollable regions; unsaved-change guard; stale banner; large-number display; picker width; bin message | `frontend/src/test/app.test.tsx`, `frontend/e2e/audit.spec.ts` |
| Tooling | `@axe-core/playwright` added; browser tests run one at a time because they share a database; dev server uses a strict port | |

Problems met while fixing: the first parser fix still lowercased cells; the first overflow guard missed sums of squares; distinct pairs were not recorded when a trend could not be fitted; one new frontend expectation was wrong; parallel browser test files interfered through the shared database. All corrected before the final run. One obsolete rate-limit test was removed and one trend-note assertion was widened.

**Final verification:** `pytest` 126 passed; `npm test` 23 passed; `npm run build` succeeded; `npm run e2e` 5 passed; `npm audit` and `pip-audit` reported no known vulnerabilities. Default origin rules were checked against a temporary backend on port 8010 because ports 8000 and 5173 were already in use.

## 2026-11-26: initial build

**Phase 0, audit.** The project folder was empty. Found Python 3.15.2, Node 26.13.0, npm 11.20.0 and Git; no Docker; no LLM API key. Required Python packages installed from prebuilt wheels.

**Phase 1–2, foundation and data.** FastAPI, SQLite models, project CRUD, strict CSV parsing, deterministic analysis, chart series, simulated sample dataset.

**Phase 3, AI.** Provider abstraction (Anthropic SDK and OpenAI-compatible), strict schemas, labelled offline fallbacks, integrity screening, forced-inconclusive rules, deterministic report builder.

**Phase 2/4, interface.** Landing page, dashboard, seven-tab project workspace, assistant panel, origin markers, responsive layout, loading, empty, error and success states.

**Phase 5, problems found by testing and review, and their fixes:**

| Problem | Fix |
| --- | --- |
| A privacy test was too broad, and review showed the AI payload includes flagged outlier values | Test now checks a distinctive raw value; wording states exactly what is sent |
| Navigation test timed out while a lazy route compiled | Longer test wait; loading boundary moved inside the app shell |
| Deleting a project from its page re-requested it (404) | Stop refreshing the deleted project's query |
| Dashboard scrolled sideways at 375 px | Allow grid columns to shrink |
| Dates followed the browser locale inside an English interface | Fixed English date locale |
| Stray scrollbar on tab bar; misaligned trend labels | Layout corrections |
| Experiment template marker differed from the report's, so a section could appear complete with placeholders left | One shared marker; regression test added |
| Vite blocked the test dev server while another was running | Test config bypasses the dev-server lock |

**Phase 6, delivery. Final verification:**

| Check | Result |
| --- | --- |
| `pytest backend` | 54 passed |
| `npm test` | 17 passed |
| `npm run build` (includes type check) | succeeded |
| `npm run e2e` (Edge) | 2 passed |
| New virtual environment from `requirements.txt` | installed |
| README server commands | backend and frontend started; proxy health and `/docs` responded |
| Demo script numbers | matched the live API |

`npm install` from an empty `node_modules` was not repeated after the initial install.

## Not verified

- Live AI against a real model (no key). Mock coverage only.
- macOS, Linux, Firefox, Safari
- The system print dialog and paper output (the test checks the print layout and a headless PDF)
- Accessibility with a screen reader or a formal audit
- Large-file performance near the upload limits
- Dependency vulnerability audit

## Resume here

1. Restart the backend so it runs the current code.
2. Check that `backend/.env.example` contains no key (command in AUDIT_REPORT.md, remaining risk 4), then review and make the first commit.
3. Save a key in `backend/.env`, run `evals/live_eval.py --live`, and read the outputs.
4. Complete the team fields and the AI disclosure.
