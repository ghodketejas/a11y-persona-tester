# Synth A11y

**AI-Driven Synthetic User Testing Platform**

Senior Design project that helps UX and accessibility teams find potential usability barriers early by evaluating websites through synthetic accessibility needs (keyboard, screen-reader compatibility heuristics, low-vision reflow) and turning evidence into actionable reports.

> **Scope:** Milestone 1 is a runnable local prototype with rule-based profiles. It is **not** an autonomous AI persona system, a real screen reader, or WCAG certification.

**Links**
- Landing page: [ghodketejas.github.io/a11y-persona-tester](https://ghodketejas.github.io/a11y-persona-tester/)
- Repository: [github.com/ghodketejas/a11y-persona-tester](https://github.com/ghodketejas/a11y-persona-tester)

## Team

- Tejas Ghodke
- Sarvesh Pol

## Quick start (local app)

The scanner uses FastAPI + Playwright and must run on your machine (GitHub Pages only hosts the static landing page).

Requires **Python 3.11+**.

```powershell
cd synth-a11y
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000** and try `demo://inaccessible`.

Optional AI summary: set `GEMINI_API_KEY` in the environment before starting the server.

## What’s in this repo

```
README.md              Project overview (this file)
.gitignore             Ignore rules for local/private files
docs/                  GitHub Pages landing site
synth-a11y/            Milestone 1 app (FastAPI, Playwright, dashboard, tests)
```

## Current capabilities

- Real Chromium page load and DOM accessibility heuristics
- Keyboard Tab-focus probe and optional target-label reachability
- Narrow-viewport overflow check
- SQLite scan history + JSON download
- Optional Gemini summary of issue categories (if `GEMINI_API_KEY` is set)

## Responsible use

Only scan sites you own or are authorized to test. Do not use real credentials, payment flows, or sensitive private data. Findings are limited automated heuristics for further investigation.

## Course note

University of Cincinnati Senior Design · Synth A11y. Add teammates as GitHub collaborators on this repository.
