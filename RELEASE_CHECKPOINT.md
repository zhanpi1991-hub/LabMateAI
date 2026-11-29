# LabMate AI: release checkpoint, 2026-11-27

A checkpoint for a **supervised, local demonstration in offline mode**. It is not a public or production release. Live AI has never been tested.

## 1. Commit and working tree

| Item | State when this note was written |
| --- | --- |
| Branch | `master` (the only local branch; no remote, tags or stashes) |
| Current commit | `71328abd4bf05da69e3ea1dd9035c3385c35002a`, "Add LabMate AI, a local scientific research workspace" |
| Not yet committed | 10 modified files (below) and this new note |

**`71328ab` alone is not this checkpoint.** It lacks the phone chart-overflow fix. A note cannot contain the hash of the commit that adds it; after committing, find it with `git log -1`.

| Modified file | Change |
| --- | --- |
| `frontend/src/components/DataChart.tsx` | Clips the unmeasured first chart frame (not in print) |
| `frontend/src/components/ModelCharts.tsx` | The same for model charts |
| `frontend/e2e/workflow.spec.ts` | Checks the widest phone layout while charts render |
| `AUDIT_REPORT.md`, `DEVELOPMENT_LOG.md` | Final verification results |
| `README.md`, `ARCHITECTURE.md`, `DEMO_SCRIPT.md`, `HACKATHON_SUBMISSION.md` | Settings, endpoint, button names and limitations brought up to date |
| `.gitignore` | Adds rules for local env files, environments, databases, a root `data/` folder, logs, caches and personal Claude Code settings; earlier rules kept |

## 2. Test results

### Rerun on the current tree for this checkpoint

| Check | Result |
| --- | --- |
| `pytest backend` | 367 passed, 2 warnings (both numeric overflow warnings, from one test that deliberately uses extreme values) |
| `npm test` | 63 passed (3 files) |
| `tsc -b` | passed |
| Production build | succeeded; no key-shaped strings found in `frontend/dist` |

A hash of `backend/data` and of all 121 tracked files was the same before and after. No live AI call was made: backend test settings ignore `.env` and use empty keys, and the key variables were also removed from the test shell.

### From the final verification, not rerun for this checkpoint

| Check | Result |
| --- | --- |
| Browser tests (Edge, offline AI, temporary database) | 11 passed, none failed, skipped or flaky (16.1 min), including 6 layout and accessibility audits |
| `npm audit`; `pip-audit` | no known vulnerabilities found at that time |
| Offline run of the 15-case evaluation script | ran; says nothing about AI quality |

At the end of that work, no non-Markdown file had changed since the final browser run (file timestamps).

### Repository safety checks

- No `.env` file exists; only `backend/.env.example`, with both key settings empty.
- The 121 tracked files and all 119 file versions in Git history were searched for common key formats. The only 2 matches are fake keys in tests. A pattern search cannot rule out every kind of secret.
- No untracked files existed before this note. No database, upload, virtual environment, dependency folder, build output or test result is tracked.
- After the ignore rules were extended, `git check-ignore` confirmed that representative local files are ignored and `.env.example` stays trackable. The 121 tracked files are unchanged as a list, and none matches an ignore rule.
- No Windows user-folder path or Gmail address was found in tracked files.

## 3. Known limitations

Full detail is in [AUDIT_REPORT.md](AUDIT_REPORT.md), "Current status".

**AI**
- Live Anthropic and OpenAI-compatible calls are untested. Mocks cannot show that a real server accepts the requests or key, that the model ID works for an account, or how good answers are.
- The number check only warns. **It does not guarantee accuracy.** It can miss wrong numbers (a value found elsewhere, wrong quantity or sign, single digits, words, units) and warn about correct ones (some roundings, conversions, differences, general examples). Experiment designs, "Improve my experiment" and follow-up suggestions are not number-checked.

**Science**
- No significance tests or replicate analysis; only straight-line and exponential-decay models; intervals assume independent errors. Demo data are simulated. No domain expert has reviewed the methods or wording.

**Accessibility**
- Automated checks and a partial screenshot review only; no WCAG conformance claim. No screen-reader, zoom, forced-colors, Firefox, Safari or real-device testing. Phone menu focus is not managed, some help is available only on hover, the phone tab bar has no scroll cue, and the floating assistant button can cover content. Chart tooltip keyboard access is untested.

**Operation**
- A local, single-user application with no user accounts or authentication. Do not expose it to a network or the internet.
- No database migrations: startup creates missing tables but does not alter existing ones. Back up data before running a version with different models.

**Repository**
- `.gitignore` ignores by name and location, so it cannot catch every sensitive file. Env files named otherwise (for example `env.local` or `.env-backup`) are not covered. Check `git status` before every commit.
- A relative `DATA_DIR` or `DATABASE_URL` is resolved from the folder the backend is started in. A root `data/` folder and `backend/data/` are ignored, and so are files ending `.db` or `.sqlite3`. Uploaded datasets in any other folder inside the project (for example `./mydata`) would **not** be ignored. Leave both unset, or use a path outside the project.
- There is no lock file for indirect Python dependencies; `backend/requirements.txt` pins the direct ones.

## 4. Environment variables

**None are required.** With no configuration the app runs in labelled offline mode. Do not create `backend/.env` for an offline demo.

**Updated 2026-11-28:** live AI is now locked in code until an authorized adult records a review ([AI_PROVIDER_REVIEW.md](AI_PROVIDER_REVIEW.md)). Keys, model names and the base URL are no longer read from system environment variables, and there is no retry setting. Where the rest of this section differs, README.md is current.

For live AI (untested, and requests may cost money), copy `backend/.env.example` to `backend/.env` and put the key only in the copy.

| Provider | Needed | Optional |
| --- | --- | --- |
| Anthropic | `AI_PROVIDER=anthropic`, `ANTHROPIC_API_KEY` | `ANTHROPIC_MODEL` (default `claude-opus-5-5`) |
| OpenAI-compatible | `AI_PROVIDER=openai`, `LLM_API_KEY`, `LLM_MODEL` | `LLM_BASE_URL` |

Never put a key in `.env.example`, a frontend file or any `VITE_` variable. Other settings and defaults are listed in [README.md](README.md), "Environment variables".

## 5. Back up, restore and run

### Back up

Git holds the code only after you commit, and **never holds your projects**. With no remote, the repository exists only in this folder. Keep both backups on another drive or other storage.

1. Code, after committing. Replace `E:\Backups` with an existing folder:

```powershell
git bundle create E:\Backups\labmate-checkpoint.bundle --all
```

```powershell
git bundle verify E:\Backups\labmate-checkpoint.bundle
```

2. Data: stop the backend, then copy `backend\data` (database and uploads) to a new folder:

```powershell
Copy-Item -Recurse backend\data E:\Backups\labmate-data-2026-11-27
```

If you created `backend\.env`, store its key in a password manager rather than in the backup.

### Restore

Restore into a **new folder**. Do not use `git reset`, `git clean` or `git checkout -- .` on a folder with work you have not saved.

```powershell
git clone E:\Backups\labmate-checkpoint.bundle LabMateAI-restored
```

```powershell
Set-Location LabMateAI-restored
```

To restore projects, do this before starting the backend for the first time, while `backend\data` does not exist:

```powershell
Copy-Item -Recurse E:\Backups\labmate-data-2026-11-27 backend\data
```

### Run

Tested versions: Windows 11, Python 3.15.2, Node.js 26.13.0, npm 11.20.0. Run from the project folder.

```powershell
python -m venv backend\.venv
```

```powershell
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

```powershell
npm --prefix frontend ci
```

First terminal:

```powershell
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --port 8000
```

Second terminal:

```powershell
npm --prefix frontend run dev
```

Open <http://localhost:5173>. Port 5173 must be free.

### Check the restored copy

```powershell
backend\.venv\Scripts\python.exe -m pytest backend
```

```powershell
npm --prefix frontend test
```

```powershell
npm --prefix frontend run build
```

Browser tests need Microsoft Edge (or set `E2E_CHANNEL=chrome`, untested) and take about 16 to 20 minutes:

```powershell
npm --prefix frontend run e2e
```

**These backup, restore and clean-install steps have not been tried.** The tests above ran in the existing project folder. Try a restore once before relying on it.
