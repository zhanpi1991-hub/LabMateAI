# LabMate AI: project overview

**Tagline:** From Scientific Curiosity to Discoveries.
**Event:** STEM2Connect AI Hackathon 2026. Scientific Research track, with an education impact.

## What it is

A local web application that carries one investigation from question to report:

question → experiment proposal → CSV upload → quality checks → statistics → models, residuals and rates → charts → interpretation → report

## What makes it different from a chatbot

- It processes the user's real file. Statistics come from code.
- AI receives calculated results and project context, and must answer in a validated structure.
- The origin of content is visible: observed, calculated, AI, offline rule, hypothesis or limitation.
- Integrity rules exist in code as well as prompts: small-data verdicts are forced to "inconclusive", and risky wording in live output is flagged.
- It stays useful without an AI key and says so plainly.
- Every AI request is started by the user; suggestions are never applied automatically.

## Status

| Capability | State |
| --- | --- |
| Projects, upload, validation, statistics, charts, reports, export | Working; covered by automated tests |
| Linear/exponential comparison, residual analysis, early/late rates | Working; covered by automated tests |
| Redesigned workspace, light/dark themes, workflow guidance, two simulated samples | Working; covered by automated tests |
| Copilot, contextual AI actions, report section drafts | Offline mode tested; live mode tested with mocks only |
| Offline experiment template, summary and assistant reference | Working; covered by automated tests |
| Live AI (Anthropic and OpenAI-compatible) | Implemented; tested with mocks only |
| Accounts, cloud deployment, Docker | Not built |

See [AUDIT_REPORT.md](AUDIT_REPORT.md) for confirmed defects, fixes and remaining risks.
