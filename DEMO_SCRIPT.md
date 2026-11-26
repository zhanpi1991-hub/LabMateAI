# Demo script (5 minutes)

**All demo measurements are simulated. Say so in the first minute.** The cooling data was generated from an exponential model plus random noise (`backend/app/sample_data/generate_sample.py`), so a good exponential fit shows that the method works. It is not evidence about real water.

## Before presenting

1. Restart the backend, start the frontend (see README) and load the dashboard once.
2. For a clean first impression, use an empty workspace: stop the backend and remove `backend/data` (**this deletes all local projects**), or set `DATA_DIR` to a new folder instead.
3. Decide the AI mode and say it out loud. The sidebar shows it.
   - **Offline** (no key): AI panels are rule-based and labelled. Present them as the guard-railed fallback, not as AI.
   - **Live** (key configured): run **Settings → Test connection** and rehearse every AI step beforehand. Live AI has **not** been verified by the build; expect to adjust. Each press may cost money and take up to a minute.
4. Set the theme you will present in (light is the default).

## Script

| Time | Action | What to say |
| --- | --- | --- |
| 0:00 | Landing page. Press **Exponential decay** in the figure, then **Straight line** again | "A straight line scores R² 0.97 on this simulated data. Look underneath: its errors form a U. Switch the model and they flatten. That is what we want students to check." |
| 0:40 | **Start Research** → **Load demo project** | "The data here is simulated and says so everywhere." Point at the six stages: recorded, missing, next. |
| 1:10 | **Data** | Real preview of 21 rows; quality counts; column descriptions. |
| 1:30 | **Analysis** → **Run analysis** | "Code computes this, not a language model." Point to the non-linear warning. |
| 2:00 | **Models** | RMSE 2.19 °C (line) against 0.156 °C (exponential). AICc 40.3 against −67.4. Residual plots on one scale. "The app never calls either model true." |
| 2:45 | Scroll to rates | Early (x ≤ 600 s, 11 rows) −0.0464 °C/s; late (x > 600 s, 10 rows) −0.0236 °C/s; about 1.97 times. "Our second claim, described. **No significance test**, one run." |
| 3:15 | **Explain the difference between these models** | Point at the origin label (AI or offline) and "Keep in mind". |
| 3:35 | **Interpretation** → create | Verdict, what models and residuals might mean, limitations, follow-ups. Offline mode says inconclusive. |
| 4:00 | **Ask assistant**: open **What the copilot can see**, then click a suggested question | "Summaries only, no data table. Nothing is sent until you press." |
| 4:25 | **Report** → **Generate report** → **Draft discussion section** → **Insert into section** | "Gaps stay marked. A draft is labelled, never inserted or saved by itself." Save. |
| 4:45 | Toggle the theme, then **Export Markdown** | "A student leaves with a record they can check." |

**If short of time (3 minutes):** landing figure → load sample → run analysis → Models → rates → report.

**If live AI fails on stage:** the result says why and shows the labelled fallback. Continue; do not present it as AI.

## Optional extras

- **Spring sample:** a rising, nearly straight relationship. The app refuses the decay model instead of forcing it.
- Change the hypothesis, then reopen **Interpretation**: the old one is flagged as out of date.
- Upload a CSV row with an extra field to show the specific error.

## Likely questions

- **Where is the AI?** Experiment proposals, interpretation, the copilot, contextual actions and section drafts, when a provider is configured. All numbers come from code.
- **Have you tested the AI?** Only with mocks so far, unless you have since run and reviewed the live evaluation. Say which.
- **Is the exponential model correct?** We do not claim that. It describes these simulated rows more closely than a line.
- **Is the early rate significantly faster?** Unknown; no test was run.
- **Can injected text in a file control the AI?** Data cannot forge the data block or reach the system prompt, and the model has no tools. A model could still be influenced by text it reads, so output is validated, screened and labelled.
- **Can it prove a hypothesis?** No.
