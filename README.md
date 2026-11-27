# LabMate AI

**From Scientific Curiosity to Discoveries.**

A scientific research workspace for designing experiments, analyzing real data, charting it, interpreting it carefully and writing it up.
Built for the STEM2Connect AI Hackathon 2026 (primary track: Scientific Research; secondary impact: Education).

## Problem

Students, independent researchers and educators often split one investigation across spreadsheets, notes, charting tools and a general chatbot.
Context gets lost between them, and it becomes hard to tell whether a number was measured, calculated or guessed by an AI.

## Solution

LabMate AI keeps the question, data, calculations and write-up in one project. Code does the arithmetic. AI helps reason about the calculated results, and content is marked with where it came from.

## Target audience

- Secondary and university students doing lab or independent projects
- Independent and citizen researchers
- Educators teaching experimental design and data literacy

## Key features

| Area | What it does | Uses AI? |
| --- | --- | --- |
| Dashboard and projects | Recent projects, datasets, analyses and activity counted from your database; search, filter, sort | No |
| Project workspace | Six stages (question, design, data, analysis, interpretation, report) showing what is recorded, missing and next | No |
| Data analyzer | CSV validation, preview, descriptive statistics, trend, correlation, IQR outliers | No |
| Models and rates | Linear versus exponential decay, residual and actual-versus-predicted plots, early-versus-late rates | No |
| Charts | Line, scatter, bar, histogram, correlation; units on axes; PNG and CSV export | No |
| Experiment designer | Editable 12-part proposal | Live AI, or offline template |
| Scientific interpreter | Observations, model and residual notes, hypothesis verdict, alternatives, limitations, follow-ups | Live AI, or offline summary |
| Research copilot | Project-aware questions, suggested and follow-up questions, a view of the context it receives | Live AI, or offline reference |
| Contextual actions | Explain this graph; explain the models; identify error sources; suggest experiment improvements; draft a report section | Live AI, or offline rules |
| Report builder | Title plus 13 sections assembled from stored records; edit; Markdown export; PDF via the browser | Assembly: no. Optional section drafts: AI or offline |
| Settings | Light, dark or system theme; AI status and connection test; privacy summary | Test button only |
| Samples | Two **simulated** projects: cooling water and a loaded spring | No |

## Quick start

Requirements: Python 3.15 (the version tested; the pinned packages may need other versions on older Python) and Node.js 22 or newer (tested on 26). Commands are for Windows PowerShell, starting in the project folder.

**1. Backend** (first terminal):

```powershell
python -m venv backend\.venv
```

```powershell
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

```powershell
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --port 8000
```

**2. Frontend** (second terminal):

```powershell
npm --prefix frontend install
```

```powershell
npm --prefix frontend run dev
```

The frontend must run on port 5173 (it stops with an error if the port is busy), because the API only accepts changes from known origins. Restart the backend after updating the code.

Open <http://localhost:5173>. API documentation (Swagger) is at <http://127.0.0.1:8000/docs>.
The backend can take several seconds to start the first time; if the page says the server is not responding, wait and select **Try again**.

On macOS or Linux use `backend/.venv/bin/python` in the commands above (not tested).

**Try a sample:** open the workspace and select **Load demo project** (cooling) or **Load spring sample**. Both use simulated data. See [DEMO_SCRIPT.md](DEMO_SCRIPT.md).

If the backend was already running, restart it after updating the code.

## Environment variables

Everything works without configuration. To enable live AI, create `backend/.env`, set a key, restart the backend, then open **Settings → Test connection** (this sends one small request that your provider may charge for).

```powershell
Copy-Item backend\.env.example backend\.env
```

```powershell
notepad backend\.env
```

For Claude, set `ANTHROPIC_API_KEY`. For an OpenAI-compatible service, set `LLM_API_KEY`, `LLM_MODEL` and, unless it is OpenAI, `LLM_BASE_URL`. Never put a key in `.env.example`: Git commits that file. A setting that cannot work is reported on the Settings page instead of silently falling back.

| Variable | Default | Purpose |
| --- | --- | --- |
| `AI_PROVIDER` | empty | `anthropic`, `openai`, `none` or `auto` (the example file sets `anthropic`) |
| `LLM_PROVIDER` | `auto` | Same meaning. If either is `none`, the app stays offline; otherwise `AI_PROVIDER` is used when set |
| `LLM_MAX_RETRIES` | `1` | Retries by the Anthropic SDK (0 to 3). The OpenAI-compatible provider does not retry |
| `ANTHROPIC_API_KEY` | empty | Enables the Anthropic provider |
| `ANTHROPIC_MODEL` | `claude-opus-5-5` | Claude model ID |
| `LLM_API_KEY` | empty | Key for an OpenAI-compatible endpoint |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible base URL |
| `LLM_MODEL` | empty | Required for the OpenAI-compatible provider |
| `LLM_TIMEOUT_SECONDS` | `90` | Request timeout (up to 600) |
| `LLM_MAX_OUTPUT_TOKENS` | `16000` | Output limit per AI request (500 to 64000) |
| `AI_REQUESTS_PER_MINUTE` | `20` | Limit across AI features |
| `MAX_UPLOAD_MB` / `MAX_ROWS` / `MAX_COLUMNS` | `5` / `50000` / `100` | Upload limits |
| `DATA_DIR` | `backend/data` | SQLite database and uploaded files |
| `DATABASE_URL` | SQLite in `DATA_DIR` | SQLAlchemy URL |
| `CORS_ORIGINS` | ports 5173 and 4173 on localhost and 127.0.0.1 | Web origins allowed to call and change data |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1,::1` | Host names the API answers to |

Frontend (optional): `API_PROXY_TARGET` changes where the dev server forwards `/api`; `VITE_API_URL` points a built frontend at an API on another origin (add that frontend origin to `CORS_ORIGINS`).

## Testing

Backend (API, statistics, CSV validation, AI validation, reports):

```powershell
backend\.venv\Scripts\python.exe -m pytest backend
```

Frontend (navigation, forms, upload, analysis, charts, errors, against a mocked API):

```powershell
npm --prefix frontend test
```

Browser tests (real backend and frontend, temporary database, offline AI): the research workflow, keyboard use, the Back-button guard, theme persistence, PNG export, and a layout and accessibility audit at 375, 768 and 1440 px in both light and dark themes. 11 tests, about 16 to 20 minutes.

```powershell
npm --prefix frontend run e2e
```

The end-to-end test uses installed Microsoft Edge. For Chrome set the `E2E_CHANNEL` environment variable to `chrome`.

Type check and production build:

```powershell
npm --prefix frontend run build
```

## Architecture and stack

React 19, TypeScript, Vite, Tailwind CSS 4 with light and dark design tokens, React Router (data router), TanStack Query, Recharts, Lucide.
FastAPI, Pydantic, SQLAlchemy, SQLite, pandas, NumPy, SciPy. Anthropic Python SDK, plus httpx for OpenAI-compatible endpoints.
UI components are small hand-written Tailwind components; shadcn/ui was not needed.

Details: [ARCHITECTURE.md](ARCHITECTURE.md).

## CSV rules

- UTF-8 (Windows-1252 is accepted with a warning); comma, semicolon or tab delimited
- A header row with unique, non-blank names; every row has the same number of fields
- Missing values (case-sensitive): empty, `NA`, `N/A`, `n/a`, `NaN`, `nan`, `NAN`, `null`, `NULL`, `#N/A`. `Na` and `None` are kept as text
- Completely empty rows are skipped and reported
- A column is numeric only if every non-missing value is a finite number. Decimal commas are not supported
- Limits: 5 MB, 50,000 rows, 100 columns

## Calculation methods

- Sample standard deviation (ddof = 1); linear-interpolation quartiles
- Outliers: Tukey fences at 1.5 × IQR, per column. Flagged values are kept
- Trend: ordinary least squares; a quadratic fit is used only to warn about possible curvature. Warnings are added when R² is below 0.3 or there are fewer than 10 complete pairs
- Automatic axes use a column whose name starts with a time word as X, otherwise column order, skipping ID-like columns. A non-time guess is disclosed; choose axes yourself when it matters
- Correlation: Pearson and Spearman on pairwise-complete rows
- **No hypothesis tests or p-values**

### Model, residual and rate analysis

Fitted to the same complete rows as the analysis trend, on the **Models** tab.

- **Exponential decay:** `y = C + A·exp(-k·(x - x0))`, `x0` = smallest x, `A > 0`, `k > 0`; least squares on the original y scale. Choose an estimated asymptote `C` (default) or a zero asymptote. The zero-asymptote model requires every y to be positive; values are never dropped or shifted
- **Needs** at least 6 complete rows and 5 different x values, and non-constant y. The fit is refused, with a reason, when the data are indistinguishable from a straight line, do not decay, or drop almost entirely before the second x value. Growth and saturating rises are not covered
- **Diagnostics:** RMSE = √(SSE/n); residual standard error = √(SSE/(n−p)); R² = 1 − SSE/SST; AICc (assumes independent, constant-variance Gaussian errors). The app reports differences for these rows and never names a universally better model
- **Uncertainty:** standard errors and approximate 95% intervals from Student's t. For the exponential they rely on a local linear approximation. All assume the fitted form and independent, constant-variance errors
- **Residual screen:** few sign runs, lag-1 correlation above 0.5, over 3× change in spread between halves, residuals beyond 3 residual standard errors. These are rules of thumb, not tests, and need at least 8 residuals
- **Early/late rates:** slope within `x ≤ split` and within `x > split` (default: midpoint of the x range; no shared rows). A slope needs 3 rows with 3 different x; an interval needs 5 rows. The difference is described, **not tested**. Choose the split before looking for the biggest difference
- **Units** are guessed from name suffixes such as `time_seconds` and can be overridden
- A close fit does not establish scientific validity or a mechanism

## AI integration

- One provider layer (`services/ai_providers.py`) with two providers: Anthropic (official SDK) and any OpenAI-compatible chat endpoint. Requests are made only by the backend; the browser never receives a key.
- **Nothing is sent automatically.** AI runs only when you press an AI button, send a question or use the connection test. Buttons are disabled while a request runs, and live requests are rate limited.
- Every reply must be JSON that passes a strict schema. Invalid, oversized or truncated output is discarded.
- If AI is unconfigured or a request fails, the result is rule-based, labelled **Offline rule-based**, and states the reason. The offline interpreter always says "inconclusive".
- **Streaming is not used.** An answer is shown only after it has been validated and screened.
- **Untrusted data:** project text, column names, descriptions and saved results are sent only in user messages inside a data block whose delimiters data cannot forge. It is never placed in the system prompt. The model is given no tools. This reduces prompt-injection risk; it cannot guarantee a model will ignore injected text.
- **What is sent:** calculated summaries and project text, capped at 24,000 characters for the copilot, actions and interpreter. Residual-level and prediction-level rows are never sent, nor is the data table. Flagged outlier values are included. The copilot also sends recent conversation (up to 12 messages) and shows you its project context.
- Contextual actions return suggestions only. They never change data, calculations, plans or reports; a report draft is added only when you press **Insert into section**, and is saved only when you save.
- Anthropic requests to current Claude models opt in to server-side refusal fallbacks, so a declined request may be served by another Claude model. The label shows the configured model.

> **Live AI status:** tested only with fakes and mock transports, including the real Anthropic SDK against a mock server. **No live model has been run.** After configuring a key, check the harness offline and then run it live (15 synthetic cases; may cost money):

```powershell
backend\.venv\Scripts\python.exe backend\evals\live_eval.py --live
```

Outputs are saved in `backend/evals/results/` (ignored by Git). The automatic checks are coarse, so read the outputs.

## Scientific integrity principles

1. Calculations are deterministic and separate from AI.
2. Content shows its origin: observed, calculated, AI interpretation, offline, hypothesis, limitation.
3. A hypothesis is never called proven. With fewer than 5 distinct complete data pairs or no hypothesis, code forces the verdict to "inconclusive".
   An interpretation is marked out of date, and left out of new reports, when the question, hypothesis, column notes or model settings change.
4. Live AI text is screened for certainty claims, significance or p-value language, causal wording, citation-like text, claims that a model is best or correct, R² presented as evidence of validity, and numbers that match no supplied value (interpretations, every copilot answer, explanations and report drafts; not experiment designs). These are **heuristic warnings** that never block or edit text. **They do not guarantee that AI numbers or statements are accurate:** a wrong number passes if it matches any supplied value, is attached to the wrong quantity, has the wrong sign, is a single digit or is written in words, and correct conversions or roundings can be flagged. See "Scientific correctness limitations" in [AUDIT_REPORT.md](AUDIT_REPORT.md).
5. Missing report information is marked for the author, never invented.
6. Sample data is labelled as simulated in the app, charts, exports and reports.

## Security notes

Uploaded files are only parsed as text, stored under random server-generated names and limited in size. Text values in CSV exports are protected against spreadsheet formula injection. Report and assistant Markdown is rendered without raw HTML, remote images or clickable links. Requests that change data are refused from unknown web origins, unknown Host headers are rejected, and request size is limited by bytes received. API errors do not expose keys or provider response bodies.

**There is no authentication.** Run it locally. Do not expose it to the internet as it is.

## Current limitations

- Single user, no accounts; SQLite only; no database migrations
- Live AI not yet verified with a real key
- No significance tests, uncertainty propagation or replicate-aware analysis
- Only two models: a straight line and exponential decay. No growth, power-law or other curves, and no weighting
- Parameter intervals assume independent errors; time-series measurements may violate this
- Rates compare exactly two intervals
- The IQR rule can miss points that deviate from a strong trend
- CSV only
- The report uses the latest experiment plan and latest analysis, with one figure
- Markdown export contains the figure's values as a table (up to 60 rows), not an image
- PDF relies on the browser's print dialog
- Copilot chat is kept only while the project page is open
- AI answers are not streamed, and a request cannot be cancelled once sent
- No uploading of documents or papers; the copilot knows only what is recorded in the project
- The AI rate limit (remote calls only) is global and in memory
- No Docker configuration
- Tested on Windows 11 with Chromium-based Edge for automated browser tests; automated accessibility checks pass, but there has been no screen-reader or manual conformance audit
- See [AUDIT_REPORT.md](AUDIT_REPORT.md) for remaining risks

## Roadmap

1. Verify and tune live AI with a real key and an evaluation set
2. Replicate-aware analysis, then significance tests with assumption checks
3. More model families, chosen with the research question
4. Excel import and multiple figures per report
5. Accounts, access control and PostgreSQL for classroom use
6. Accessibility audit and wider browser testing

## AI Usage Disclosure

- **AI coding assistant:** Claude Code (Anthropic), using Claude Sonnet 5.5, working from a written product specification supplied by the project owner. It chose the detailed architecture and visual design, wrote the application code, tests, sample-data generator and these documents, ran the tests, and later audited and fixed its own work (this was not an independent third-party review). Claude Code's built-in guidance for frontend design and for the Claude API informed those parts.
- **AI services in the product:** optional, user-configured Anthropic or OpenAI-compatible models for experiment proposals, interpretation and the assistant. No live model output was produced or evaluated during development.
- **Not AI:** all statistics and charts are computed with pandas, NumPy and SciPy. The offline outputs and report assembly are fixed rules and templates.
- **Data:** the demo measurements are simulated by [generate_sample.py](backend/app/sample_data/generate_sample.py).

- **Redesign:** the later visual redesign, AI actions and copilot work were also produced by Claude Code from the owner's written instructions.

The team should update this section to describe its own review and contributions, and check it against the hackathon's rules on AI assistance.
