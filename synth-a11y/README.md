# Synth A11y — AI-Driven Synthetic User Testing Platform

A runnable Senior Design **milestone 1 prototype** using FastAPI, Playwright (Chromium), a static web dashboard, and SQLite. Synth A11y helps teams find accessibility and usability barriers by evaluating sites through synthetic accessibility needs (personas) and reporting what blocks real tasks.

> **Scope:** This release has three documented rule-based testing profiles. It is **not yet an autonomous AI persona system**. An optional Gemini integration summarizes observed issues (AI does not currently choose browser actions). We do not claim to operate an actual screen reader or certify WCAG compliance.

## Features (implemented)

- Attractive browser dashboard at `http://127.0.0.1:8000` (no Node.js build needed)
- Scan `demo://inaccessible` fully offline; also accepts public `http(s)` sites you have permission to test
- Real headless Chromium rendering and keyboard Tab-navigation samples
- Basic DOM checks: image alternative text, form labels, interactive names, duplicate IDs, heading hierarchy, page language, custom click targets
- Narrow-viewport reflow/overflow check (rough heuristic)
- Optional target-label reachability probe (e.g. `Contact us`)
- Reports with severity, evidence selectors and suggested next steps
- SQLite history, report retrieval API, JSON download
- Optional Gemini-written summary if `GEMINI_API_KEY` is provided
- Automated smoke tests

## Run on Windows (PowerShell + VS Code)

Requires **Python 3.11+** and internet for the initial pip/Chromium installation.

```powershell
cd synth-a11y
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Then open **http://127.0.0.1:8000**. The default URL `demo://inaccessible` uses a bundled sample page, so the first test doesn't depend on external sites.

If PowerShell blocks script execution, use `.venv\Scripts\python.exe` rather than activating, e.g. ` .venv\Scripts\python.exe -m pip install -r requirements.txt`.

On macOS/Linux: `python3 -m venv .venv`, `source .venv/bin/activate`, then the same three `python -m ...` commands.

## Try the first scan

1. Leave `demo://inaccessible` as the website URL.
2. Leave the optional target label `Contact us`.
3. Click **Run accessibility scan**.
4. Review issues like missing document language, missing alt text, unlabeled form fields, skipped heading levels, and non-keyboard custom click targets.
5. Download the JSON report and reopen the result from Recent scans.

## Optional AI-generated report text

Set `GEMINI_API_KEY` as a server-side environment variable. For PowerShell:

```powershell
$env:GEMINI_API_KEY="YOUR_KEY_HERE"
$env:GEMINI_MODEL="gemini-2.5-flash"
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Then opt in on the dashboard. Only a subset of issue categories, impact levels, and generic issue titles is sent to Google; page HTML, form inputs, and credentials are not sent by this feature. **Never put real secrets in source files or commit them.** No Gemini key is needed for standard scans. If the API call fails, the scan still succeeds with no AI summary.

## Run tests

```powershell
python -m pytest -q
```

If Chromium isn't available, run `python -m playwright install chromium` first. When testing in environments with system Chromium, set `CHROMIUM_EXECUTABLE` to its executable path.

## API

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/health` | Health check |
| GET | `/api/personas` | Baseline testing profiles |
| POST | `/api/scans` | Scan URL, optional target label and optional AI summary |
| GET | `/api/scans` | Recent scan list |
| GET | `/api/scans/{id}` | Scan result JSON |

Example JSON payload:

```json
{"url":"demo://inaccessible","task_target":"Contact us","use_ai":false}
```

## Project structure

```
app/
  main.py             FastAPI routes
  scanner.py          Chromium page loading, keyboard, reflow
  audit_script.py     Limited DOM accessibility checks
  personas.py         Baseline testing profiles
  ai_summary.py       Optional Gemini issue summary
  database.py         SQLite report history
  static/              Web UI (HTML, CSS, JS)
tests/                 Smoke test for demo and APIs
docs/                  Scope and next sprint
```

## Responsible testing and current limitations

- Use on websites you own or are authorized to test. Do not scan login pages requiring real passwords, checkout/payment flows, or sensitive private data.
- Input validation blocks direct private/localhost network targets and unsafe subresource addresses. **This is not production-grade SSRF protection**; do not publish the app to the internet or use it as a multi-user hosted service without a secure isolated scanning architecture and network egress controls.
- The scanner doesn't click buttons or submit forms, so it cannot yet complete registration/checkout tasks. A found target label indicates keyboard reachability, not full task completion.
- Low-vision checks do not measure real user perception or fully implement WCAG reflow testing. No genuine screen-reader session is performed.
- DOM rules are limited heuristics and may miss many WCAG issues or yield false positives. A future milestone should integrate axe-core and manual screen-reader/keyboard testing.
- This codebase is a **standalone Milestone 1 starter**. The current team does not yet have its own GitHub repository; add the repo URL to `Project-Description.md` once it exists.
