# Demo script (5 minutes)

**All demo measurements are simulated. Say so in the first minute.** The cooling data was generated from an exponential model plus random noise (`backend/app/sample_data/generate_sample.py`), so a good exponential fit shows that the method works. It is not evidence about real water.

## Before presenting

1. Restart the backend, start the frontend (see README) and load the dashboard once.
2. For a clean first impression, use an empty workspace: stop the backend and remove `backend/data` (**this deletes all local projects**), or set `DATA_DIR` to a new folder instead.
3. Decide the AI mode and say it out loud. The sidebar shows it.
   - **Offline** (no key): AI panels are rule-based and labelled. Present them as the guard-railed fallback, not as AI.
   - **Live: do not present with live AI.** It has never been run and every live AI feature is switched off. LabMate does not generate practical procedures and does not judge safety (see [C6_SAFETY_AUDIT.md](C6_SAFETY_AUDIT.md)).
4. Set the theme you will present in (light is the default).

## Script

| Time | Action | What to say |
| --- | --- | --- |
| 0:00 | Landing page. Press **Exponential decay** in the figure, then **Straight line** again | "A straight line scores R² 0.97 on this simulated data. Look underneath: its errors form a U. Switch the model and they flatten. That is what we want students to check." |
| 0:40 | **Start Research** → **Load demo project** | "The data here is simulated and says so everywhere." Point at the six stages: recorded, missing, next. |
| 1:10 | **Data** | Real preview of 21 rows; quality counts; column descriptions. |
| 1:30 | **Analysis** → **Run analysis** | "Code computes this, not a language model." Point to **What this fit can tell you**: no overall direction is described, because the rows curve. |
| 2:00 | **Models** | RMSE 2.19 °C (line) against 0.156 °C (exponential). AICc 40.3 against −67.4. Residual plots on one scale. "The app never calls either model true." |
| 2:45 | Scroll to rates | Early (x ≤ 600 s, 11 rows) −0.0464 °C/s; late (x > 600 s, 10 rows) −0.0236 °C/s. "Two estimates from one run. LabMate does **not** compare them or say the real rates differ: it has no validated method for that." |
| 3:15 | **Compare the models** | Point at the origin label (AI or offline) and "Keep in mind". |
| 3:35 | **Interpretation** → create | What models and residuals might mean, limitations, follow-ups. "LabMate gives no verdict: the result is inconclusive."  |
| 4:00 | **Ask assistant**: open **What the copilot can see**, then click a suggested question | "Summaries only, no data table. Nothing is sent until you press." |
| 4:25 | **Report** → **Generate report** → **Draft the discussion section** → **Insert into section** | "Gaps stay marked. A draft is labelled, never inserted or saved by itself." Save. |
| 4:45 | Toggle the theme, then **Export Markdown** | "A student leaves with a record they can check." |

**If short of time (3 minutes):** landing figure → load sample → run analysis → Models → rates → report.

## Optional extras

- **Spring sample:** a rising, nearly straight relationship. The app refuses the decay model instead of forcing it.
- Change the hypothesis, then reopen **Interpretation**: the old one is flagged as out of date.
- Upload a CSV row with an extra field to show the specific error.

## Likely questions

- **Where is the AI?** One optional panel, **Settings → AI on this computer**, can ask a small local model (Qwen3-0.6B) to explain listed terms or reword a typed passage. It is often wrong, so say so, and do not present its text as fact (README, "Local Qwen3"). No cloud AI feature is on in this build. The interpreter, copilot, contextual actions and section drafts show rule-based offline output, and the planning worksheet is fixed rules. All numbers come from code.
- **Have you tested the AI?** Only with mocks and fake providers. No live model has been run.
- **Is the exponential model correct?** We do not claim that. It describes these simulated rows more closely than a line.
- **Is the early rate significantly faster?** Unknown; no test was run.
- **Can injected text in a file control the AI?** Data cannot forge the data block or reach the system prompt, and the model has no tools. A model could still be influenced by text it reads, so output is validated, screened and labelled.
- **Can it prove a hypothesis?** No.
