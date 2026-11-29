# Synth A11y

**AI-Driven Synthetic User Testing Platform**

Senior Design project that helps UX and accessibility teams find potential usability barriers early by evaluating websites through synthetic accessibility needs (keyboard, screen-reader compatibility heuristics, low-vision reflow) and turning evidence into actionable reports.

> **Scope:** Version **0.2.0** is a local prototype with rule-based profiles, vendored **axe-core**, keyboard/reflow probes, and bounded evidence. It is **not** an autonomous AI persona system, a real screen reader, or WCAG certification.

**Links**
- Landing page: [ghodketejas.github.io/a11y-persona-tester](https://ghodketejas.github.io/a11y-persona-tester/)
- Repository: [github.com/ghodketejas/a11y-persona-tester](https://github.com/ghodketejas/a11y-persona-tester)

## Team

- Tejas Ghodke
- Sarvesh Pol

## Quick start (local app)

The scanner uses FastAPI + Playwright and must run on your machine. The GitHub Pages site is only a static landing page — it is not the running application.

Requires **Python 3.11+** (verified on 3.12 / 3.13).

### Windows (PowerShell)

```powershell
cd synth-a11y
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

If script activation is blocked, call the venv Python directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Or double-click `synth-a11y/RUN_WINDOWS.bat`.

### macOS / Linux

```bash
cd synth-a11y
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000** and run an offline fixture:

| URL | Purpose |
|---|---|
| `demo://inaccessible` | Intentionally broken benchmark (legacy + axe findings) |
| `demo://accessible` | Designed to pass selected checks (not WCAG certified) |

Suggested target label: `Contact us`.

### Automated tests

```powershell
cd synth-a11y
.\.venv\Scripts\python.exe -m pytest -q
```

Tests stay offline: empty Gemini key, temp SQLite DB, temp evidence dir, controlled HTML fixtures only.

### Optional Gemini summary

1. Copy `synth-a11y/.env.example` to `synth-a11y/.env`.
2. Set `GEMINI_API_KEY` in that file (never commit `.env`).
3. Restart the server. The app loads `.env` on startup and does **not** override variables already set in your shell.

Without a key, scans still work; requesting AI returns `ai_status: not_configured`. Evidence screenshots are **not** sent to Gemini.

### Troubleshooting

| Problem | What to try |
|---|---|
| `Chromium is not installed` | `python -m playwright install chromium` |
| PowerShell blocks `Activate.ps1` | Use `.\.venv\Scripts\python.exe ...` or `RUN_WINDOWS.bat` |
| Port 8000 in use | Stop the other process or choose another `--port` |
| Private / localhost URL rejected | Expected — only public http(s) URLs or `demo://` fixtures |
| AI summary unavailable | Confirm `.env` exists under `synth-a11y/` and restart the server |
| axe engine error | Ensure `synth-a11y/app/vendor/axe-core/axe.min.js` is present (vendored; no CDN) |

## Accessibility engine (0.2.0)

- **Legacy DOM heuristics** — labels, alt text, headings, custom controls (Checkpoint 1/2 baseline)
- **axe-core 4.14.1** — vendored offline under `synth-a11y/app/vendor/axe-core/` (MPL-2.0); see `synth-a11y/THIRD_PARTY_NOTICES.txt`
- **WCAG mapping** — maps axe tags to criterion IDs/levels where the installed engine provides them; **not** exhaustive coverage or certification
- **Keyboard** — forward/reverse Tab samples, visible-focus hints, fixture-only Enter activation
- **Semantics** — Playwright `aria_snapshot` (not a real screen reader)
- **Contrast** — via axe `color-contrast` (incomplete/unassessable results reported separately when axe returns them)
- **Reflow** — historical 640px check plus 320 CSS-px overflow observation (WCAG 1.4.10-relevant heuristic)
- **Evidence** — bounded local screenshots under `evidence/` (gitignored); safe `/api/scans/{id}/evidence/{evidence_id}`

Findings from legacy and axe are counted **separately by source** so overlapping rules are not silently merged or double-collapsed.

## What’s in this repo

```
README.md                 Project overview (this file)
.gitignore                Ignore rules for local/private files
docs/                     GitHub Pages landing site
synth-a11y/               App (FastAPI, Playwright, axe vendor, dashboard, tests)
synth-a11y/THIRD_PARTY_NOTICES.txt
```

## Current capabilities

- Real Chromium page load with legacy heuristics + vendored axe-core
- Keyboard Tab/Shift+Tab probes and fixture activation checks
- Narrow-viewport overflow checks (640px and 320px)
- SQLite scan history + JSON download + local evidence images
- Optional Gemini summary of issue categories (if `GEMINI_API_KEY` is set)

## Responsible use

Only scan sites you own or are authorized to test. Do not use real credentials, payment flows, or sensitive private data. Findings are limited automated heuristics for further investigation — **not** WCAG certification.

## Course note

University of Cincinnati Senior Design · Synth A11y. Add teammates as GitHub collaborators on this repository.
