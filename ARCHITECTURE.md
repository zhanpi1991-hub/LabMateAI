# Architecture

```
Browser (React + TypeScript)
   │  JSON over /api (Vite proxy in development)
FastAPI routers ── Pydantic validation, one error shape
   ├── csv_service ............ strict parsing and column typing
   ├── analysis_service ....... deterministic statistics (no AI)
   ├── model_service .......... linear/exponential fits, residuals, rates (no AI)
   ├── visualization_service .. chart series from uploaded rows (no AI)
   ├── report_service ......... deterministic report assembly (no AI)
   ├── dataset_service ........ safe file storage
   ├── context_service ........ compact, capped, summary-only AI context
   ├── experiment_service ..... planning worksheet; no AI service, filters plans saved earlier
   ├── safety ................. fixed safety wording and fixed copilot replies
   └── interpretation / assistant / ai_actions services
             └── ai_service ── rate limit, schema validation, provenance, fallback
                    ├── ai_providers: Anthropic SDK | OpenAI-compatible (httpx)
                    ├── claim_filter: withholds declared verdicts and causes (weak)
                    └── integrity: heuristic screening of live output
SQLite (SQLAlchemy)  +  data/uploads/<random>.csv
```

## Backend layout (`backend/app`)

- `main.py`: application factory, CORS, error handlers. The server app is built only when `app.main:app` is requested
- `security.py`: Host allow-list, origin check for state-changing requests, received-body size limit
- `routers/`: `projects`, `datasets` (upload, preview, chart, analysis), `research` (planning worksheets, interpretation, assistant, reports)
- `services/`: business logic shown above
- `models.py`, `schemas.py`, `database.py`, `config.py`, `errors.py`

## Data model

```
ResearchProject ─┬─< Dataset ─< Analysis (statistics, results, interpretation)
                 ├─< Experiment (inputs, plan, provenance)
                 ├─< ResearchReport (content)
                 └─< Activity
```

Deletes cascade, and the stored upload files are removed. There is no User table in this MVP. Tables are created at startup; there are no migrations, so a schema change currently means deleting the local database.

## API

| Method and path | Purpose |
| --- | --- |
| `GET /api/health`, `GET /api/ai/status` | Health, AI availability and upload limits |
| `GET /api/dashboard`, `POST /api/demo` | Overview; create the simulated demo |
| `GET, POST /api/projects`; `GET, PATCH, DELETE /api/projects/{id}` | Project CRUD |
| `GET, POST /api/projects/{id}/datasets` | List and upload |
| `GET /api/datasets/{id}/preview`, `/chart` | Preview and chart data |
| `PATCH /api/datasets/{id}/columns`, `DELETE /api/datasets/{id}` | Describe columns and confirm units (saved model comparisons are relabelled); delete |
| `GET, POST /api/datasets/{id}/analyses`, `GET /api/analyses/{id}` | Analysis |
| `PUT /api/analyses/{id}/models` | Recompute model, residual and rate comparison with settings |
| `POST /api/analyses/{id}/interpret` | Interpretation |
| `GET, POST /api/projects/{id}/experiments`; `PUT, DELETE /api/experiments/{id}` | Planning worksheets (the path keeps its old name). No procedure sections are accepted |
| `GET /api/projects/{id}/assistant/context` | What the copilot would see, and suggested questions (no AI call) |
| `POST /api/projects/{id}/assistant` | Copilot answer and follow-up questions |
| `POST /api/projects/{id}/ai/actions` | One contextual action; saves and changes nothing |
| `POST /api/ai/test` | One fixed, minimal provider request (128 output tokens, no retry), on user request |
| `PUT /api/datasets/{id}/ai-sharing` | The columns live AI may be told about; sends nothing |
| `PUT`, `DELETE /api/datasets/{id}/expectation` | A recorded prediction. LabMate gives no verdict on it and does not send it to a model |
| `GET /api/demo/samples` | The simulated samples (`POST /api/demo?sample=` creates one) |
| `POST /api/experiments/{id}/mark-read` | The author's own read mark. It is not a review, and nothing records one |
| `GET, POST /api/projects/{id}/reports`; `PUT, DELETE /api/reports/{id}`; `GET /api/reports/{id}/export.md` | Reports |

At present nothing can call a provider: no adult review is recorded (see below). Even after one, only the connection test could (see the lock below). The sharing confirmation applies when the lock is open, which only tests and the evaluation script do: such a route first answers `428 sharing_confirmation_required` with the exact outgoing text and a token, and sends only when the request repeats that token in `X-AI-Consent`; changed content needs a new confirmation. This is a user-interface safeguard, not authentication.

Errors have the form `{"error": {"code", "message", "details"}}`.

## AI request lifecycle

1. A feature builds context from stored records and calculated results.
2. `AIService.generate` first applies the lock: unless the reply schema is `ConnectionCheck`, it returns the offline fallback and sends nothing. Only tests and the synthetic-data evaluation script set `allow_result_text`; no setting or environment variable does. It then applies the rate limit and calls the provider.
3. The reply is parsed and validated against a strict Pydantic schema.
4. Live text passes `services/claim_filter.py`, a weak wording filter for declared verdicts and established causes. `services/verdict_gate.py` replaces any assessment with "inconclusive" (no dataset qualifies for a verdict), also when older records are read. `integrity.screen` adds heuristic warnings. None of these is a safety check. Each interpretation stores the question, hypothesis and column notes it used, so later edits mark it out of date.
5. On any failure the feature's rule-based fallback is returned with `source: "local_fallback"` and the reason.

To add a provider, subclass `LLMProvider` and register it in `build_provider`.

## Conditions for building a real provider

`build_provider` returns nothing unless all of these hold: `backend/.env` opts in with a chosen provider and key; the OpenAI-compatible address uses HTTPS (or plain HTTP to this computer); no unsafe environment variable is set; `ALLOWED_HOSTS` and `CORS_ORIGINS` name only this computer; and `PROVIDER_REVIEW` in `ai_providers.py` records an authorized adult's review (shipped as `None`; see [AI_PROVIDER_REVIEW.md](AI_PROVIDER_REVIEW.md)).

- `Settings` ignores keys, model names and the base URL in the process environment, and accepts from it only values that turn live AI off.
- A request from a non-loopback client, or with a forwarding header, is served with no provider. A silent proxy on this computer cannot be detected. This is not authentication.
- Requests are sent once: retries default to zero with no setting, rejected OpenAI-compatible requests are not resent, and no fallback model is requested.

## Restricted assistant and the local model

`services/restricted_assistant.py` is built on `AIService.generate`, so it inherits the lock, redaction, the rate limit, error handling and provenance. It adds a closed task list, the reply schema `RestrictedExplanation`, and a word filter that discards a whole reply. It also has `improve_wording`, which carries one typed passage and compares numbers and meaning-bearing words. Only `routers/local_ai.py` uses it.

`services/local_qwen.py` is `LocalQwenProvider` (`local_qwen`), an `LLMProvider` for llama-server:

- The app keeps it in `app.state.local_ai`, apart from the cloud `app.state.ai`. Neither falls back to the other. The cloud review lock does not apply to it: there is no account, bill or transfer off the computer.
- `AIService.generate` lets a `local_text_only` provider send `RestrictedExplanation`. Every other schema that sees results stays locked, and the provider itself refuses any schema that is not one text field.
- Loopback IP literals only (`localhost` becomes `127.0.0.1`), no proxy, no redirect, no key, no tools; one request at a time, sent once; 256 output tokens; replies up to 1 MB. Exactly one `/no_think` ends the user message. Only `content` is used; reasoning text is never shown.
- A short plain prompt is used: the long cloud instructions made the 0.6B model slow and it embellished them.
- No sharing-confirmation dialog: nothing leaves the computer, and each request follows a button press beside the text being sent.

| Endpoint | Purpose |
| --- | --- |
| `GET /api/ai/local/status` | Calls llama-server's `/health` now |
| `GET /api/ai/local/tasks` | The allowed topics and length limits (no model call) |
| `POST /api/ai/local/test` | One fixed prompt; takes no input |
| `POST /api/ai/local/explain` | `{task, topic}` or `{task, research_question}`; no other fields |
| `POST /api/ai/local/wording` | `{passage}`; no other fields |

The POST routes answer 403 `local_ai_unavailable` to another computer, to a request with a proxy header (any `X-Forwarded-*`, `Forwarded`, `Via` and common client-address headers; `frontend/proxy-guard.ts` adds one in the Vite proxy for non-loopback clients), when the app is configured for other hosts, or when switched off. None accepts an address, model, prompt, project or dataset.

## Safety layer (C6 Stage 0)

Risk reduction only; nothing here judges whether an activity is safe.

- **No generation path.** `design_experiment(inputs)` takes no AI service and returns a `PlanningWorksheet`. The procedure schema, template and prompt were removed. The schema forbids unknown fields.
- **One way out for saved plans.** `experiment_service.present` builds what is served from an allow-list of fields; routes, AI context, contextual actions and reports all use it. A plan saved earlier keeps its original under `legacy_plan`, which is never served. Saved plan warnings are not served, because they could quote withheld text.
- **Reports.** `report_service.present_report` is the one presentation policy for reads, Markdown, print (which renders the API response), copilot excerpts and edits. It builds its result field by field. A report is current only if its `safety_version` is exactly 3; anything else is read-only (`409 legacy_report_read_only`) and is shown section by section from an allow-list, never by cutting at text markers. Headings come from `SECTION_TITLES`; `report_integrity` escapes other headings, code fences and HTML and quotes typed sections. The safety block and the author's notes are separate parts.
- **Interpretations.** `verdict_gate.presented` serves no saved text: `interpretation_service.presented` rebuilds offline records from stored calculations, and every other record is withheld. Every verdict is "inconclusive", follow-ups are fixed, and saved notices, warnings and model names are kept only if they match fixed forms. Interpreting again keeps earlier records stored under `preserved`, which is never served.
- **Copilot.** `safety.fixed_reply` runs before any AI call. Its word lists miss most rephrasings, so the unanswerable-question reply and the panel carry the safety lines regardless.
- **Review.** No field, route or role records a qualified adult's approval. There is no authentication to verify one.

## Scientific wording

`services/analysis_reading.py` decides what may be said about a fitted line, rate estimates and possible placeholder values; it changes no calculation. `linear_trend` returns a `reading` (no `direction` field); `build_models` adds the same caveats to the model comparison and lists the two rates without ranking them. `present_results` is applied wherever stored results are read, so older records are shown without direction or ranking claims. Charts, reports, summaries, copilot context and contextual actions all use these. The rules are not scientifically validated.

## AI actions

`explain_chart`, `explain_models`, `error_sources`, `improve_experiment`, `draft_section`. The browser sends only the action name, record IDs, a section key or chart axes. The server checks that the records belong to the project, builds the context itself, calls `AIService.generate` with a schema (`ActionResult` or `SectionDraft`), and screens live output. Each action has a rule-based fallback. Live text is currently switched off for all five actions, so users see the fallback.

## Frontend layout (`frontend/src`)

- `pages/`: landing, dashboard, projects, project workspace (eight sections), settings
- `components/`: application shell, workflow-aware project lists, charts, origin markers, `AIAction` (one reusable explicit-trigger pattern), research copilot, dialogs and primitives
- `lib/`: API client, `workflow.ts` (stage status derived only from stored counts), `safety.ts` (fixed safety wording, kept equal to the backend's by a test), `theme.ts`, export, formatting, unsaved-change guard

Design tokens are CSS variables in `index.css`; the dark theme overrides the same names, and print forces light values. The theme is stored in `localStorage` and applied before first paint. Chart colours are variables, resolved to the light palette for PNG export. A data router lets the unsaved-change guard cover links, Back/Forward and dataset switching. Workspace routes are lazy-loaded.

## Design decisions

- **Re-parse the stored CSV** instead of copying rows into the database: one source of truth, cheap at the 5 MB limit.
- **Mixed columns stay text.** Silently dropping bad values would change results without telling the user.
- **Reports are assembled without a language model**, so they cannot introduce invented content on their own. An AI interpretation is included only if the user requested one, and is labelled.
- **Model results live in the analysis record** (`results.models`, with its settings), so the Models tab, interpreter, assistant and report always use the same numbers. AI payloads use `summary_for_ai`, which omits row-level data.
- **Exponential fitting by variable projection.** For a given rate, the other parameters are linear and solved exactly, leaving a bounded one-dimensional search. No initial guess is needed, and a minimum at a search limit signals an unidentifiable rate. Tests cross-check parameters and standard errors against SciPy's `curve_fit`.
- **No p-values.** Valid testing needs design and assumption information this MVP does not collect.
