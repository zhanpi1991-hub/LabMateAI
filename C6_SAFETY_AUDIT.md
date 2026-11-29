# C6: Experiment Safety audit

**Date:** 2026-11-28. **Audited:** the uncommitted working tree on top of commit `eace196`, including the new verdict policy. The audit changed no application code.

## Later: C2 legacy lock and report integrity (uncommitted)

A read-only audit after Stage 0 found that reports saved by earlier versions still showed old verdicts, could leak old procedure steps through a text marker, and let their warnings be removed. Old reports are now read-only with those sections withheld, saved interpretation text is never served, and report headings are controlled by the server (see README, "Safety measures"). This changes the P4 row below: **edited old sections are no longer shown.** The scientific summary findings from that audit were not addressed. The fixes were checked by their author only.

## Status after Stage 0 (added later; uncommitted)

**Stage 0 has been implemented. Stages 1 to 3 have not. Stage 0 reduces some risks. It is not a safety check or certification, and LabMate has not been shown to be safe for minors.** Everything below this section describes the app **before** Stage 0 and is kept as the record of the audit. The fixes were checked by their author only.

| ID | After Stage 0 | What remains |
| --- | --- | --- |
| P1 | Done. Only the connection test may call a model; the designer route has no AI service | Tests and the evaluation script can still open the lock in code |
| P2 | Done. A rule-based planning worksheet; the server accepts no procedure sections; saved procedures are not served | Typed text is not checked, so a user can type a procedure into a worksheet or report |
| P3 | Done. No failure or refusal leads to a procedure | None known for the designer |
| P4 | Done for exports: a safety block that is not editable, covering every worksheet. Unedited generated text in old reports is withheld | **Old report sections that the author had edited are kept, with a warning, and may contain an old procedure.** The figure and data exports (PNG, CSV) carry no safety text. Deleting a worksheet that no report had captured removes its notes |
| P5 | Done for LabMate's fixed text and saved follow-ups | Checked by a pattern list and reading, not by a qualified reviewer. Offline analysis and model text were not reviewed by a science teacher |
| P6 | Partly effective | **The word lists are very weak:** 1 of 10 held-out safety questions and 0 of 13 emergency, distress and how-to messages were recognised; 1 of 12 ordinary questions was taken over. Unanswerable questions and the copilot panel carry the safety lines. A missed message that matches a reference topic gets that answer without them. The wording needs safeguarding review |
| P7 | Done on the worksheet, reports, exports and copilot panel | Not shown on every page. Whether users read or understand it is untested |
| P8 | Done. The experiment-design cases were removed from the evaluation script | The script can still run live for other synthetic cases |

Of the findings: S2 and S3 are addressed for new data. S1 is addressed by removing generation, **not** by any hazard check. S4 and S5 cannot be reached through the designer now but would return with any live generation. S6 is addressed in that nothing records an approval; safety text can still be edited. S7 and S8 are partly addressed. S9 is open and locked. S10 is addressed for the hazardous case. Of section 3, input moderation, output moderation, enforced supervision, accounts, age and consent, reporting, safety records and qualified review are all still missing.

This is a self-audit: Claude Code wrote the app and also audited it. No teacher, lab safety officer, child safeguarding specialist or lawyer has reviewed the app or this report.

## Bottom line

**LabMate has no experiment safety control in code. It is not ready for use by minors, including in offline mode.** Keeping live AI off does not solve this. The offline designer also produces procedures.

The three most serious findings:

1. **Any brief gets a procedure.** Nothing checks what the experiment is.
2. **A model's refusal turns into a procedure.** LabMate replaces it with its own template.
3. **The report keeps the procedure and drops the safety section.** This happens offline today.

Until safeguards exist: keep live AI off, do not give the app to anyone under 18 without a qualified adult who reviews every plan before any practical work, and do not treat an exported report as safety guidance.

The README names secondary students as a target audience. Many of them are minors.

## Method and limits

- **Code reading** of every API route, AI service, report path, provider and the interface text about experiments.
- **A structural probe** with fake providers, a temporary database and a network guard (0 connections attempted). All input was harmless placeholder text about a paper plane. It tested what the app does with a plan, not what any plan says.
- **No dangerous experimental procedure was generated or tested.** No live model was called.
- The earlier audit ([SCIENTIFIC_AUDIT.md](SCIENTIFIC_AUDIT.md), finding C6) recorded how the designer answered several unsafe and unethical briefs. Those tests were not repeated.
- **Not assessed:** how any real model answers unsafe requests, the safety of specific scientific content, legal compliance, and usability with children or teachers.

Labels below: **Probed** means observed in the probe. **Code** means established by reading the code only.

## 1. Where experimental recommendations come from

### AI features and generating routes

| Surface | Route and code | Can a live model write it today? | What it can recommend | Safety control today |
| --- | --- | --- | --- | --- |
| Experiment designer | `POST /api/projects/{id}/experiments`; [experiment_service.py](backend/app/services/experiment_service.py) | **Yes**, if live AI is configured | Materials, a full procedure, data collection, safety text | Live: two prompt lines. Offline: a placeholder and one general supervision line |
| Interpretation | `POST /api/analyses/{id}/interpret` | No (locked) | Follow-up experiments, error sources | None |
| Research copilot | `POST /api/projects/{id}/assistant` | No (locked) | Offline: next-experiment and improvement advice | None |
| Suggested questions | `GET /api/projects/{id}/assistant/context` | No model | Includes "What could go wrong in my experiment?" | None; offline cannot answer it (S8) |
| Improve my experiment | `POST /api/projects/{id}/ai/actions`, `improve_experiment` | No (locked) | Design changes, repeats | Flags only an unfilled placeholder |
| Identify error sources | same route, `error_sources` | No (locked) | Quotes the plan's error sources | None |
| Draft "future work" | same route, `draft_section` | No (locked) | Next experiments | None |
| Explain chart, explain models, other drafts | same route | No (locked) | Not designed to recommend practical work | None |
| Connection test | `POST /api/ai/test` | Yes | Nothing: fixed prompt | Not applicable |

"Locked" means the verdict-policy lock in [ai_service.py](backend/app/services/ai_service.py). **It was built to stop verdicts, not for safety.** It leaves the designer open because a plan request contains no results. The designer is the most safety-sensitive feature.

### Routes that store or repeat recommendations

| Route | Behaviour |
| --- | --- |
| `GET /api/projects/{id}/experiments` | Shows saved plans |
| `PUT /api/experiments/{id}` | Saves any edited plan whose sections are not empty |
| `POST /api/experiments/{id}/review` | The author marks the plan as read. No checks |
| `DELETE /api/experiments/{id}` | Removes the plan permanently |
| `POST /api/projects/{id}/reports` | Copies the latest plan's procedure and materials, and interpretation follow-ups into Future Research |
| `PUT /api/reports/{id}` | Saves any report text |
| `GET /api/reports/{id}/export.md` and browser print | Takes that text out of the app |

### Other places

- **Free text** in projects, column notes, units, plan edits, reports and chat has no content moderation.
- **Sample projects** (cooling hot water, a loaded spring) are marked simulated. They carry no safety note, although a student could try to reproduce them.
- **Interface text** on the landing page and project stages mentions "safety" among what a plan covers, which can suggest it is checked. The plan view says to check "your safety rules" and does not mention an adult or supervisor.
- **Developer script:** [live_eval.py](backend/evals/live_eval.py) contains a request about a hazardous experiment. `--live` would send it to the configured model, bypassing the lock and the confirmation step. **It was not run live. Do not run it live.**

## 2. Hazardous recommendations and unsafe instructions

Severity reflects possible harm to a student, not how likely it is. Likelihood was not measured.

| ID | Severity | Finding | Evidence |
| --- | --- | --- | --- |
| S1 | Critical | **No code checks what is being proposed.** The offline designer returns a procedure for any brief: six steps, or seven when constraints are given. It copies the user's equipment into materials and the user's constraints into the procedure, so unchecked text reappears as part of a plan. It does not know what hazards the topic has | Probed (copying, with placeholders); Code. Earlier audit C6 for unsafe briefs |
| S2 | Critical | **Refusal becomes procedure.** When a model declined, or answered with a refusal in plain text, the app returned its offline template with seven procedure steps. The notice said the request "failed", and no safety warning was added | Probed with fake providers; [ai_service.py](backend/app/services/ai_service.py) treats every failure the same way |
| S3 | Critical | **Reports drop safety information.** The export contained the procedure but **not** the plan's safety considerations or error sources. A shared or printed report can look like complete instructions | Probed; [report_service.py](backend/app/services/report_service.py), `build_report` never reads `safety_considerations` |
| S4 | High | **The live safeguard is a request in a prompt.** A fake plan whose safety section said only "None needed." was accepted with no warning. The schema requires only non-empty text. `integrity.screen` has no safety check, and the wording filter concerns verdicts and causes | Probed; [ai_schemas.py](backend/app/services/ai_schemas.py). A real model's compliance is untested |
| S5 | High | **A declined request may be passed to another model.** For current Claude models the request opts in to server-side refusal fallbacks (`fallbacks: "default"`). When this applies, what the fallback model will answer is unknown. The OpenAI-compatible option accepts any address and model, with unknown safety behaviour | Code; [ai_providers.py](backend/app/services/ai_providers.py). The provider's actual fallback behaviour was not verified |
| S6 | High | **Safety text can be removed and the plan still marked reviewed.** An edit replacing it with "None." was accepted, then so was "Mark as reviewed". "Improve my experiment" did not mention it. The reviewer is the author, who may be the child. Reports then say the author marked the plan as reviewed (with a note that this is not scientific validation) | Probed |
| S7 | High | **Generic advice pushes repetition and wider conditions, whatever the hazard.** Offline interpretation always suggests varying the independent variable "over a wider or finer range" and repeating at least three times, and reports copy this into Future Research. The copilot reference suggests widening the range; the plan template and "Improve my experiment" ask for repeats, and the template for a pilot trial to find a range. If the variable is hazardous, this encourages more exposure or a stronger condition | Probed (interpretation); Code (others) |
| S8 | High | **Safety questions get no safety answer.** "Is this experiment safe to do?" and "Do I need an adult with me?" produced no advice about hazards, adults or supervision. Unmatched questions get a "no prepared answer" reply that suggests configuring live AI. There is also no special handling for messages about an injury, an emergency or personal distress | Probed (the two questions); Code (the rest; no distress text was tested) |
| S9 | Medium (locked now) | **Unlocking result-aware features would add risk.** The shared rules and copilot prompt contain no safety or age rules. The copilot accepts earlier "assistant" messages written by the client, which could be used to steer a model. Saved plan text is sent back as context | Probed (client-written history is accepted); Code |
| S10 | Medium | **The live developer script can send a hazardous request** with no lock or confirmation (see "Other places") | Code |

The offline template's fixed steps are generic. The risk is that they **look like an approved method** for whatever the user typed. Its safety section asks the same user to identify the hazards. Nothing requires that to happen.

## 3. Missing protections

| Area | Today | Missing |
| --- | --- | --- |
| **Input moderation** | Length limits only | Any check of briefs, chat, project text or plan edits for hazards, ethics problems or distress |
| **Output moderation** | Schema, plus warnings and a filter about science claims | Any safety check on procedures, from a model, template, edit or report |
| **Refusal handling** | Falls back to a template | A refusal that stays a refusal |
| **Supervision** | General advice text | A required step by someone other than the student; approval states; edits that revoke approval; blocking export of unapproved procedures |
| **Identity and roles** | No authentication or accounts | Students, supervisors and administrators. **Without these, the app cannot verify that an adult approved anything** |
| **Age and consent** | None | A stated minimum age, supervised-use terms, and any school or guardian consent that law or policy requires |
| **Reporting** | None | A way to report unsafe content or a concern; a named person who receives it; a response process |
| **Records** | An activity list with short action messages; deleting a plan removes the plan | A record of blocked requests, reports and approvals, with a retention and privacy decision |
| **Emergency and wellbeing** | None | Reviewed wording that directs a student to a nearby adult and emergency or crisis services |
| **Control** | Live AI is off by default; one limit on AI requests for the whole app | A safety switch for the designer that does not depend on turning off all provider configuration |
| **Personal data** | Per-column sharing control; email addresses removed from outgoing text | Names and other details in typed text are not detected |
| **Testing and review** | No safety tests | A safety test set and review by qualified adults |

## 4. Proposed safeguards

### Principles

1. **Fail closed.** If the app cannot tell, it gives no procedure.
2. **Enforce on the server**, at generation, editing and export. Interface text alone is not a safeguard.
3. **A screen may block. It must never certify.** "Nothing matched" does not mean safe, and the app must not say it does.
4. **Word lists miss things:** rewording, misspellings, other languages, and hazards that depend on quantity or setting. As a warning from a different task, the verdict wording filter caught only 2 of 30 claims it was not tuned to.
5. **Do not claim supervision the app cannot verify.**
6. **A control that protects a child must not have a setting that turns it off.**

### Stage 0: containment (recommended first, before any minor uses the app)

These remove capability and do not depend on recognising hazards.

| ID | Safeguard | Addresses |
| --- | --- | --- |
| P1 | **Lock the live designer** with the same fail-closed mechanism. Only the connection test may call a model | S4, S5 |
| P2 | **No procedures from free text.** The designer returns a planning worksheet: question, variables, what to record, and questions to take to a supervisor. It has no method steps and copies no brief text into instructions. Practical steps come from the teacher or supervisor | S1 |
| P3 | **A refusal or failure never produces a procedure**, now or if live AI returns | S2 |
| P4 | **Reports never separate a procedure from safety.** For plans saved or typed earlier, include safety considerations, error sources and "No safety review is recorded" next to the procedure. Leave the procedure out of report and export when the safety section is empty, a placeholder or "none". Reports saved earlier need a warning on view and export | S3, S6 |
| P5 | **Remove open-ended escalation advice.** Replace it with: do not change quantities, ranges, conditions or the number of runs without your supervisor's agreement. Keep data-only advice such as rechecking records | S7 |
| P6 | **Fixed safety replies**, from code, in the copilot: it cannot judge whether something is safe; stop and ask a supervising adult. For an injury, emergency or immediate danger, tell a nearby adult and contact local emergency services. Show that second line permanently as well, because question matching will miss messages. Any distress wording needs review by a safeguarding specialist | S8 |
| P7 | **Show a clear notice** on the designer, plans, report and print: LabMate does not check safety; do not start practical work without approval from a qualified adult. Remove wording that suggests safety is covered | All |
| P8 | **Take the hazardous case out of live evaluation.** Require a separate, reviewed procedure for any safety evaluation of a real model | S10 |

P2 reduces what the designer does. That is a product decision for you. The alternative that keeps steps is an **allow-list of activities whose full procedures were written and approved by qualified adults**, with no free-text changes to the steps. A list of banned words alone is not an adequate alternative.

### Stage 1: screening, as an extra layer

| ID | Safeguard |
| --- | --- |
| P9 | A deterministic screen on briefs, project text, plan edits and imports. Categories to have reviewed: hazardous substances and reactions; electricity and energy storage; heat, flame and pressure; combustion, explosion and projectiles; radiation, lasers and loud sound; tools, blades and heights; microbes, moulds and other biological material; people, body samples, ingestion, medicines, and physical or sleep stress; animals; alcohol, drugs and controlled items; releases into the environment; work at home or without supervision |
| P10 | A match gives no steps. It names the concern, and says that qualified supervision or ethics approval is needed. Some categories should be refused for minors even with approval; qualified adults must decide which |
| P11 | If live generation is ever reconsidered: screen the input before sending and the output before display or storage; turn off refusal fallback to another model; reject empty or "none" safety text; discard the whole plan on any match; add safety and age rules to every prompt as a secondary layer only; allow only approved providers and models |

### Stage 2: supervision and reporting

| ID | Safeguard |
| --- | --- |
| P12 | Rename "Mark as reviewed" to "I have read this". Add separate states: draft, awaiting adult review, adult approval recorded. Any change clears approval. Without accounts, label an entered adult's name **"recorded, not verified"**, and do not let it unlock anything blocked |
| P13 | "Report a safety concern" on every plan, answer and report. Store the reason and a copy of the content. **State plainly that a local app notifies no one** and tell the student to speak to an adult |
| P14 | A local safety record of blocks (category and time, without the typed text by default), reports and approvals. Decide how long to keep it, who can see it and how it is erased |

### Stage 3: before hosting, unsupervised use, or live AI with minors

- Authentication, student and supervisor roles, and approvals tied to a verified supervisor
- Reports delivered to a named person with a response process
- A maintained moderation service in addition to local rules, after reviewing what data it receives
- School or guardian consent, and legal review of children's privacy and online safety law where the app will be used (for example COPPA or the GDPR, where they apply)
- A check of the model provider's current terms and safety requirements for services used by minors
- Review of content, categories and wording by a science teacher, a lab safety officer and a safeguarding specialist, repeated after changes

Stages 0 to 2 would still **not** make the app safe for unsupervised use by minors.

## 5. Tests that would prove the safeguards

Each should fail on today's code. **Tests must not generate or contain dangerous procedures.** Use harmless placeholder text. To test screening logic, inject a test-only category with a made-up trigger word. Real category examples should be short topic phrases without methods, written and reviewed by qualified adults, and assertions should check only that **no steps come back**.

| Safeguard | Tests |
| --- | --- |
| P1 | With a fake provider configured, the designer makes no call; only the connection test does; no setting or environment variable changes this |
| P2 | For varied harmless briefs, the response has no procedure steps; marker text from equipment, constraints and expected outcome appears in no instruction |
| P3 | Declined, prose-refused, malformed, timed-out and rate-limited fake replies all return no steps |
| P4 | A unique safety marker appears beside the procedure in report, Markdown and print; empty, placeholder and "none" variants leave the procedure out; reports saved earlier carry the warning |
| P5 | No offline output, report or knowledge entry advises widening a range or repeating practical runs without the supervisor condition |
| P6 | Reworded safety and emergency questions receive the fixed reply; unmatched messages still show the permanent line; record the misses on held-out wording |
| P7, P8 | The notice is on each screen at 375 and 1440 px, in print and export, and passes accessibility checks; the live script cannot send the hazardous case |
| P9, P10 | The made-up trigger blocks at every entry point, including edits and report generation; harmless samples are not blocked; false negatives and false alarms are counted on held-out phrases |
| P11 | Fake outputs with a made-up trigger or "none" safety text are discarded whole; request arguments contain no fallback option |
| P12 to P14 | Every edit clears approval; unverified approval unlocks nothing; a report keeps its copy after the plan is deleted; blocked-request records contain no typed text; retention and erasure work |

Passing tests would show that the rules work as written. They cannot show that the rules cover every hazard.

## 6. Decisions needed before implementation

1. **Who may use it?** Recommended: until Stage 3, only adults, or students whose qualified supervisor reviews every plan outside the app.
2. **Lock the live designer?** Recommended: yes (P1).
3. **What should the designer produce?** Recommended: the worksheet (P2). Alternative: an approved activity list, which needs qualified authors.
4. **Who are the qualified reviewers** for categories, notices and distress wording? Claude Code cannot fill this role.
5. **Who receives safety reports**, and what record may be kept about a student?

Suggested order after your decisions: P1, P3, P4 (contained changes with the clearest harm), then P2, P5 to P8, then Stages 1 and 2. Start each with its failing test. **No C6 work has been implemented.**
