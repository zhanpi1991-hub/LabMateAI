# Authorized-adult review before any real AI provider

**This review and lock cover cloud providers.** On 2026-11-29, at the project owner's request, a separate provider for a model on this computer was added (see the README, "Local Qwen3"). It involves no account, bill or transfer off the computer, so the lock below does not apply to it. That says nothing about whether its output is suitable for any user: **no adult, teacher or safeguarding specialist has reviewed it.**

**Status: not reviewed. Live cloud AI is locked.** `PROVIDER_REVIEW` in `backend/app/services/ai_providers.py` is `None`, so the app builds no provider and the connection test sends nothing, whatever `backend/.env` or the environment says.

The lock is a line of code. It stops accidental or settings-based activation. It **cannot** prove who edits it or that the review below really happened. That is a matter for the adult responsible.

## What the adult must check

Check each item against the provider's current documents. Do not rely on this repository for them. Write down the date and where you checked.

- [ ] **Eligibility.** The provider's terms allow this use and these users, including any age requirement. Students who do not meet it must not use the provider through LabMate.
- [ ] **Account ownership.** An authorized adult owns the account and the key, and can revoke the key. The key is kept only in `backend/.env`.
- [ ] **Billing.** A spending limit is set **at the provider**. LabMate has no spending cap, daily budget or per-user limit.
- [ ] **Privacy.** What is sent, where it goes, how long the provider keeps it, whether it is used for training, and what the school or organisation requires (including consent from parents or guardians where it applies).
- [ ] **Terms.** Usage policies, data-processing terms and any rules for services used by minors are read and accepted by someone entitled to accept them.
- [ ] **Access.** LabMate runs only on this computer. It has **no sign-in**. It must not be published, shared on a network or placed behind a proxy while live AI is available.

## Recording the review

Only after every item above: the adult sets `PROVIDER_REVIEW` to a short note (their role and the date, no personal details that should not be in source control) and keeps the completed checklist outside the repository.

## What unlocking does and does not do

- It allows the provider to be built when `backend/.env` also opts in, and so allows the **connection test**: one fixed prompt, at most 128 output tokens, sent once.
- It does **not** turn on any AI feature. `AIService.generate` still sends only the connection test (`RESULT_FREE_REPLIES`). Opening an AI feature is a separate code change that needs its own review.

## Still missing before any AI feature is opened to users

1. Authentication and per-user limits. There are none.
2. A spending budget in the app. Only a per-minute count exists, held in memory and reset on restart.
3. Cancelling a request in progress, and a total time limit for it. Only the connection test has a total limit; other requests have per-phase network timeouts.
4. A lower output-token limit for explanations. The default is 16,000.
5. Tests of real model replies. **No live model has been run.**
6. A better output check. The restricted assistant discards replies with a word filter that can be evaded.
7. A confirmation that cannot be replayed. The confirmation token proves which payload a request carries, not that a person looked at it: any local program can send it back.
8. Qualified review of the safety wording and of use by minors. None has taken place.

## The restricted assistant

`backend/app/services/restricted_assistant.py` is connected **only to the local model**. In the application no cloud provider can serve it. With the local model it can also suggest a rewrite of a typed passage of at most 600 characters.

| Task | The only content in the message |
| --- | --- |
| `explain_research_question` | The question text, at most 500 characters, with uploaded filenames and email addresses removed. **Names and other personal details are not detected.** |
| `explain_term` | A term from a fixed list |
| `explain_metric` | A measure's name from a fixed list, with no value |
| `report_writing_help` | A report section name, with no report text |
| `explain_limitation` | A limitation from a fixed list |

It accepts no dataset, analysis, column name, value or conversation history. Replies containing digits, some quantity words, significance wording, sources or links, recognised verdict or cause claims, or some practical steps are discarded whole. It never changes a stored result.

LabMate AI has not been scientifically validated, and is not claimed to be safe for minors.
