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
   └── experiment / interpretation / assistant / ai_actions services
             └── ai_service ── rate limit, schema validation, provenance, fallback
                    ├── ai_providers: Anthropic SDK | OpenAI-compatible (httpx)
                    └── integrity: heuristic screening of live output
SQLite (SQLAlchemy)  +  data/uploads/<random>.csv
```

## Backend layout (`backend/app`)

- `main.py`: application factory, CORS, error handlers. The server app is built only when `app.main:app` is requested
- `security.py`: Host allow-list, origin check for state-changing requests, received-body size limit
- `routers/`: `projects`, `datasets` (upload, preview, chart, analysis), `research` (experiments, interpretation, assistant, reports)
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
| `PATCH /api/datasets/{id}/columns`, `DELETE /api/datasets/{id}` | Describe columns; delete |
| `GET, POST /api/datasets/{id}/analyses`, `GET /api/analyses/{id}` | Analysis |
| `PUT /api/analyses/{id}/models` | Recompute model, residual and rate comparison with settings |
| `POST /api/analyses/{id}/interpret` | Interpretation |
| `GET, POST /api/projects/{id}/experiments`; `PUT, DELETE /api/experiments/{id}` | Experiment plans |
| `GET /api/projects/{id}/assistant/context` | What the copilot would see, and suggested questions (no AI call) |
| `POST /api/projects/{id}/assistant` | Copilot answer and follow-up questions |
| `POST /api/projects/{id}/ai/actions` | One contextual action; saves and changes nothing |
| `POST /api/ai/test` | One small provider request, on user request |
| `GET /api/demo/samples` | The simulated samples (`POST /api/demo?sample=` creates one) |
| `POST /api/experiments/{id}/review` | The author marks a plan as read (not scientific validation) |
| `GET, POST /api/projects/{id}/reports`; `PUT, DELETE /api/reports/{id}`; `GET /api/reports/{id}/export.md` | Reports |

Errors have the form `{"error": {"code", "message", "details"}}`.

## AI request lifecycle

1. A feature builds context from stored records and calculated results.
2. `AIService.generate` applies the rate limit and calls the provider.
3. The reply is parsed and validated against a strict Pydantic schema.
4. Live output is screened; deterministic verdict rules are applied to interpretations. Each interpretation stores the question, hypothesis and column notes it used, so later edits mark it out of date.
5. On any failure the feature's rule-based fallback is returned with `source: "local_fallback"` and the reason.

To add a provider, subclass `LLMProvider` and register it in `build_provider`.

## AI actions

`explain_chart`, `explain_models`, `error_sources`, `improve_experiment`, `draft_section`. The browser sends only the action name, record IDs, a section key or chart axes. The server checks that the records belong to the project, builds the context itself, calls `AIService.generate` with a schema (`ActionResult` or `SectionDraft`), and screens live output. Each action has a rule-based fallback.

## Frontend layout (`frontend/src`)

- `pages/`: landing, dashboard, projects, project workspace (eight sections), settings
- `components/`: application shell, workflow-aware project lists, charts, origin markers, `AIAction` (one reusable explicit-trigger pattern), research copilot, dialogs and primitives
- `lib/`: API client, `workflow.ts` (stage status derived only from stored counts), `theme.ts`, units, export, formatting, unsaved-change guard

Design tokens are CSS variables in `index.css`; the dark theme overrides the same names, and print forces light values. The theme is stored in `localStorage` and applied before first paint. Chart colours are variables, resolved to the light palette for PNG export. A data router lets the unsaved-change guard cover links, Back/Forward and dataset switching. Workspace routes are lazy-loaded.

## Design decisions

- **Re-parse the stored CSV** instead of copying rows into the database: one source of truth, cheap at the 5 MB limit.
- **Mixed columns stay text.** Silently dropping bad values would change results without telling the user.
- **Reports are assembled without a language model**, so they cannot introduce invented content on their own. An AI interpretation is included only if the user requested one, and is labelled.
- **Model results live in the analysis record** (`results.models`, with its settings), so the Models tab, interpreter, assistant and report always use the same numbers. AI payloads use `summary_for_ai`, which omits row-level data.
- **Exponential fitting by variable projection.** For a given rate, the other parameters are linear and solved exactly, leaving a bounded one-dimensional search. No initial guess is needed, and a minimum at a search limit signals an unidentifiable rate. Tests cross-check parameters and standard errors against SciPy's `curve_fit`.
- **No p-values.** Valid testing needs design and assumption information this MVP does not collect.
