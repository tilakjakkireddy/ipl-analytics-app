# AGENTS.md

Guidance for AI agents working in this repository.

## Who I am

- I am a **beginner Data Analyst**.
- We are building an **IPL analytics app** for my resume, targeting a
  **sports data analyst** role.
- **Current priority: BUILD FAST AND CORRECTLY.** I will study the code
  afterwards, so optimize for working results first and explanations second.

## Environment

- OS: **Windows** (use **PowerShell** commands, not bash).
- Python: **3.10**.
- Every command you give me must work in PowerShell on Windows.
- Examples:
  - Create venv: `py -3.10 -m venv .venv`
  - Activate venv: `.\.venv\Scripts\Activate.ps1`
  - Install deps: `python -m pip install -r requirements.txt`
  - Run tests: `python -m pytest`

## How to work

### Phases

- Work in **phases**.
- Finish a **whole phase without stopping to ask questions**, unless
  something is **blocked** or **risky** (then stop and explain).
- At the end of each phase, give a **short summary**: what was built,
  what changed, and what is next.

### After every phase

1. **Append to `LEARNING_NOTES.md`**:
   - What was built
   - Why it was built that way
   - Key concepts used
   - **3 interview questions with short answers**
2. **Commit locally** with a clear message describing the phase.
   - Never `git push`.

## Code standards

- Write **clean, commented code**.
- Use **small functions** with a single clear purpose.
- Keep a clear folder structure:

```
src/        # reusable Python source code
app/        # application / UI entry points
sql/        # SQL queries and schema
notebooks/  # exploratory analysis
tests/       # automated tests
docs/        # documentation
data/        # datasets (raw / processed)
```

- Prefer readability over cleverness — I am learning from this code.

## Secrets

- **Never hardcode secrets** (API keys, tokens, passwords, connection strings).
- Use a **`.env`** file for secrets.
- **Never read, print, or commit `.env`.**

## Git hygiene

- Keep **`.gitignore`** updated with at least:
  - `.env`
  - `__pycache__/`
  - `venv/` / `.venv/`
  - `desktop.ini`
- **Do not remove existing `.gitignore` entries.**
- **Do not run destructive commands**: no deletes, no `git push --force`,
  no `git reset --hard`.

## Dependencies

- **Install only packages listed in `requirements.txt`.**
- If a new package is needed, add it to `requirements.txt` first, then install.
