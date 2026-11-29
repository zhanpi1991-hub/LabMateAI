# Hackathon submission draft

> Draft. Complete the bracketed fields and check every statement against the submission rules.

**Project:** LabMate AI. *From Scientific Curiosity to Discoveries.*
**Track:** Scientific Research (secondary impact: Education)
**Team:** [team member names and roles]
**Repository / video:** [links]

## The problem

A student investigating something real usually works across a spreadsheet, a notes file, a charting tool and a chatbot. The pieces lose context, and a fluent AI answer can blur the line between what was measured and what was guessed.

## Our solution

A research workspace where one project holds the question, hypothesis, planning worksheet, dataset, calculations, charts, interpretation and report. Statistics are computed from the uploaded file. AI works on top of those results, and its output is labelled and checked.

## How AI contributes

> **In the current build no AI feature calls a live model; only a connection test can, and no live model has been run.** The AI features below are built and tested with fake providers, but switched off: users see labelled rule-based output. Do not describe them as working AI features.

- (Removed) AI experiment proposals. LabMate now offers a rule-based planning worksheet and generates no practical procedures
- (Switched off) Interpret calculated statistics, model fits, residual flags and rates
- (Switched off) A project-aware research copilot with suggested and follow-up questions
- (Switched off) Contextual actions: explain a graph or the models, find error sources, check a planning worksheet, draft a report section for the author to review

AI is used only when the user asks. It receives capped summaries, must answer in a validated structure, has no tools, and cannot change data or calculations. When no provider is configured or a request fails, the app shows clearly labelled rule-based output.

AI text is screened by pattern-based warnings, including a number check. The warnings can miss errors and do not guarantee accuracy.

**Verification status:** the AI integration has been tested with mocked providers only. A 13-case evaluation script is ready but has not been run against a live model. [Update after running it; report what you observed, including failures.]

## What is innovative

- **A research workflow, not a chat box:** each project shows what is recorded, what is missing and what to do next
- **Visible provenance:** the same markers for observed, calculated, AI, offline, hypothesis and limitation content
- **Guard rails in code:** no hypothesis verdict is ever given, because there is no validated method for it here; out-of-date interpretations are flagged and excluded from reports; warnings for certainty, significance and causal claims, citation-like text and unmatched numbers (heuristics, not guarantees)
- **Honest reporting:** gaps are marked for the author
- **A real teaching moment:** on the demo data a straight line scores R² ≈ 0.97, yet its residuals form a clear U shape, so LabMate describes no overall direction for it. An exponential fit on the same rows lowers RMSE from 2.19 to 0.156 °C. LabMate lists the early and late rate estimates but does not rank them or claim a real difference. The demo data are **simulated from an exponential model**, so this illustrates the method and is not a finding about real cooling. The app does not call either model correct

## Demonstrated functionality

Project management; strict CSV validation; preview; descriptive statistics, trend, correlation and outlier analysis; linear versus exponential comparison with residual plots and early/late rates; five chart views with PNG and CSV export; planning worksheet editing (no practical procedures); interpretation and assistant (offline mode); editable report with Markdown export and print-to-PDF; offline contextual AI actions and copilot; light and dark themes; desktop, tablet and mobile layouts.

Automated checks: backend API and calculation tests, frontend interface tests, and browser tests covering the full workflow and every page at 375, 768 and 1440 px. See DEVELOPMENT_LOG.md for the latest results.

## Intended impact

We aim to make careful data work and scientific reasoning easier to learn. We have not yet run user studies and make no measured impact claims.

## Limitations

Single-user local prototype without authentication; CSV only; no significance testing or replicate analysis; only linear and exponential-decay models; live AI not yet verified.

## Next steps

Verify live AI with the prepared evaluation set, add replicate-aware analysis, pilot with students and teachers, then add accounts for classroom use.

## AI usage disclosure

See "AI Usage Disclosure" in README.md. The application code, tests and documentation were generated with Claude Code (Claude Sonnet 5.5) from a written specification. [Describe the team's own contributions and review.]
