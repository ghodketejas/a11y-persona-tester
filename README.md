# Synth A11y

**AI-Driven Synthetic User Testing Platform**

Senior Design project that helps UX and accessibility teams find potential usability barriers early by evaluating websites through synthetic accessibility needs (keyboard, screen-reader compatibility heuristics, low-vision reflow) and turning evidence into actionable reports.

> **Scope:** Version **0.3.0** adds a structured persona library and a centralized allow/deny policy evaluator. It is **not** an autonomous AI browser agent, a real screen reader, WCAG certification, or a persona-constrained task runner (that starts in Checkpoint 5). Generic scans remain unchanged unless you deliberately record persona selection as **configuration metadata**.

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

Tests stay offline: empty Gemini key, temp SQLite DB, temp evidence dir, controlled HTML fixtures only. No live Gemini or external-site calls.

### Optional Gemini (summary + persona drafts)

1. Copy `synth-a11y/.env.example` to `synth-a11y/.env`.
2. Set `GEMINI_API_KEY` in that file (never commit `.env`).
3. Restart the server. The app loads `.env` on startup and does **not** override variables already set in your shell.

Without a key:
- Scans still work
- AI summary returns `not_configured`
- Persona generation returns `not_configured` (HTTP 503)

Evidence screenshots and page HTML are **not** sent to Gemini. Persona generation sends only a bounded requirements string plus the supported base-profile schema/vocabulary. Set `PERSONA_AI_DISABLED=1` to force-disable generation even if a key exists.

AI persona drafts are **never auto-activated** — accept them in the UI/API after review, or discard them.

### Troubleshooting

| Problem | What to try |
|---|---|
| `Chromium is not installed` | `python -m playwright install chromium` |
| PowerShell blocks `Activate.ps1` | Use `.\.venv\Scripts\python.exe ...` or `RUN_WINDOWS.bat` |
| Port 8000 in use | Stop the other process or choose another `--port` |
| Private / localhost URL rejected | Expected — only public http(s) URLs or `demo://` fixtures |
| AI summary / persona draft unavailable | Confirm `.env` under `synth-a11y/` and restart; or leave AI off |
| axe engine error | Ensure `synth-a11y/app/vendor/axe-core/axe.min.js` is present (vendored; no CDN) |

## Persona library & policy (0.3.0)

Built-in stable ids: `keyboard`, `screen_reader`, `low_vision`.

| Concern | Behavior in 0.3.0 |
|---|---|
| Profile schema | Pydantic-validated capabilities separate from explanatory text |
| Policy evaluator | Pure allow/deny with stable reason codes (`POST /api/policy/evaluate`) |
| Custom profiles | Narrow a built-in base only (monotonic; no capability escalation) |
| AI drafts | Opt-in JSON generation → local validation → draft → user accept/discard |
| Scan selection | Optional `persona_ids`; stored as metadata; **does not** change scan execution yet |
| Future runner | Checkpoint 5+ must call the evaluator (and Scope Guard) before every action |

### Useful API routes

| Method | Path | Notes |
|---|---|---|
| GET | `/api/personas` | Built-ins only (legacy-compatible + additive fields) |
| GET | `/api/personas/library` | Built-ins + custom/AI profiles |
| GET | `/api/personas/{id}` | Detail + limitations + capabilities |
| POST | `/api/personas/custom` | Create narrowed user-configured profile |
| POST | `/api/personas/generate` | Opt-in AI draft (review required) |
| POST | `/api/personas/{id}/accept` | Accept draft |
| DELETE | `/api/personas/{id}` | Discard custom/AI profile (built-ins immutable) |
| POST | `/api/policy/evaluate` | Allow/deny a proposed action for a persona |
| POST | `/api/scans` | Optional `persona_ids` for metadata snapshot |

Example policy check:

```json
POST /api/policy/evaluate
{
  "persona_id": "keyboard",
  "action": "pointer_click"
}
```

Expected: denied (`DENIED_ACTION_NOT_IN_PROFILE` / pointer forbidden).  
`key_press` + `"key": "Tab"` on the same persona: allowed.

## Accessibility engine (unchanged core from 0.2.0)

- **Legacy DOM heuristics** — labels, alt text, headings, custom controls
- **axe-core 4.14.1** — vendored offline (MPL-2.0); see `synth-a11y/THIRD_PARTY_NOTICES.txt`
- **WCAG mapping** — conservative tag mapping; **not** certification
- **Keyboard / semantics / reflow / evidence** — same Checkpoint 3 probes
- **Report schema** — still **2.0** (additive `persona_selection` field only)

## What’s in this repo

```
README.md                 Project overview (this file)
.gitignore                Ignore rules for local/private files
docs/                     GitHub Pages landing site
synth-a11y/               App (FastAPI, Playwright, personas, axe vendor, dashboard, tests)
synth-a11y/THIRD_PARTY_NOTICES.txt
```

## Current capabilities

- Real Chromium page load with legacy heuristics + vendored axe-core
- Structured persona library with policy validation
- Optional constrained AI persona **drafts** (review before use)
- Keyboard Tab/Shift+Tab probes and fixture activation checks
- Narrow-viewport overflow checks (640px and 320px)
- SQLite scan history + persona library persistence + JSON download + local evidence
- Optional Gemini summary of issue categories (if `GEMINI_API_KEY` is set)

## Responsible use

Only scan sites you own or are authorized to test. Do not use real credentials, payment flows, or sensitive private data. Findings are limited automated heuristics for further investigation — **not** WCAG certification. Do not treat synthetic personas as simulations of real people with disabilities.

## Course note

University of Cincinnati Senior Design · Synth A11y. Add teammates as GitHub collaborators on this repository.
