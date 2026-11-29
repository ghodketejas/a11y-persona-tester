# Synth A11y

**AI-Driven Synthetic User Testing Platform**

Senior Design project that helps UX and accessibility teams find potential usability barriers early by evaluating websites through synthetic accessibility needs (keyboard, screen-reader compatibility heuristics, low-vision reflow) and turning evidence into actionable reports.

> **Scope:** Version **0.4.0** adds a **Scope Guard** and a **deterministic, persona-constrained task runner** that operates on offline synthetic fixtures only. It is **not** an autonomous AI browser agent (AI action selection is a later checkpoint), not a real screen reader, not WCAG certification, and not a simulation of people with disabilities — it is an accessibility-testing approximation. Generic scans are separate from task runs and only record persona selection as **configuration metadata**.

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

Tests stay offline: empty Gemini key, temp SQLite DB, temp evidence dir, controlled HTML fixtures only. No live Gemini or external-site calls. URL/DNS safety tests use mocked resolvers (no live DNS).

Reference result (Windows 10.0.26300, Python 3.13): **452 passed, 1 skipped** (the skip is a directory-symlink test that needs a privilege Windows may not grant). One third-party deprecation warning from Starlette's `TestClient` is expected.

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

## Persona library & policy (since 0.3.0)

Built-in stable ids: `keyboard`, `screen_reader`, `low_vision`.

| Concern | Behavior |
|---|---|
| Profile schema | Pydantic-validated capabilities separate from explanatory text |
| Policy evaluator | Pure allow/deny with stable reason codes (`POST /api/policy/evaluate`) |
| Custom profiles | Narrow a built-in base only (monotonic; no capability escalation) |
| AI drafts | Opt-in JSON generation → local validation → draft → user accept/discard |
| Scan selection | Optional `persona_ids`; stored as metadata; **does not** change generic scan execution |
| Task runner | Every task-run action/observation is checked by this evaluator **and** the Scope Guard (see below) |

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

## Task runs & Scope Guard (0.4.0)

A **task run** executes one catalog task as one persona against an offline synthetic fixture and records a trace. Planning is **scripted and deterministic** (no AI, no network). The browser is a contained Chromium page; the fixtures are served from memory at the synthetic origin `https://task-fixtures.invalid`.

### How a proposal is authorized

Every proposed action or observation goes through one executor path, in this order:

1. Re-validate a frozen copy of the proposal (strict schema).
2. Reject stale proposals (wrong run id / sequence).
3. Budget gate (steps, interactions, observations, denied attempts, elapsed time).
4. **Persona decision** (persona policy evaluator, with a snapshot-digest tamper check).
5. **Scope Guard decision** (approved fixture documents only; action-class, key, text-value and viewport allowlists; external navigation and network egress always denied).
6. Evidence limit and implemented-action check.
7. Execute through the browser gateway, then verify the page is still inside scope.
8. Append to the trace.

The effective permission is the **intersection** of persona and scope: either layer can deny, and a denied proposal never reaches the browser. Success is **not** decided by the planner — a separate trusted probe re-reads the page and verifies the task's success conditions.

### Task catalog

| Task type | Task ids (accessible / inaccessible / other) | Expected on the designed fixtures |
|---|---|---|
| Navigation | `nav-contact-accessible`, `nav-contact-inaccessible` | success / accessibility_barrier |
| Synthetic form | `form-request-accessible`, `form-request-inaccessible` | success / accessibility_barrier |
| Information retrieval | `info-hours-accessible`, `info-hours-inaccessible`, `info-hours-missing-information` | success / accessibility_barrier / not_observed |

Form values are synthetic sample text only. Never enter real personal data; the Scope Guard denies text that is not on the task's approved list.

### Terminal statuses

`success`, `accessibility_barrier` (only when a probe confirms it, with evidence), `not_observed` (neither success nor a barrier could be established, for example the requested fact is absent or the keyboard evidence was insufficient), `policy_denied` (persona lacks a required capability), `scope_denied`, `timeout`, `step_limit`, `execution_error`, `cancelled`.

A persona that merely lacks a capability yields `policy_denied` — it is **never** reported as a site barrier or as success.

Keyboard barriers need evidence that does not depend on how the planner sequenced its actions:

- **Not keyboard reachable:** one unbroken, fully observed Tab cycle. Every Tab press is followed by a focus reading, nothing that can move focus (other keys, typing) happens in between, and the cycle ends on a stop it already recorded. Stops are identified by their position in the document, not by their label, so re-reading focus or two controls with the same name cannot fake a finished traversal. A viewport change restarts the cycle.
- **Not keyboard operable:** Enter and Space were each delivered while the trusted pre-flight read showed the probed control itself had focus, and the page state did not change.

Anything short of that ends as `not_observed`.

### Actions: implemented vs unsupported

| Implemented | Return `UNSUPPORTED` today |
|---|---|
| `key_press`, `text_entry`, `viewport_configure` (width), `observe_aria_snapshot`, `observe_focus_state`, `observe_screenshot` | pointer actions, DOM focus/click, scroll, zoom, `observe_semantic`, `observe_visual_layout` |

### API

| Method | Path | Notes |
|---|---|---|
| GET | `/api/tasks` | Catalog with scope, limits and limitations |
| POST | `/api/task-runs` | Body `{"task_id": "...", "persona_id": "..."}` only; 1 KiB cap; strict validation; one run at a time (429 if busy) |
| GET | `/api/task-runs?limit=` | Recent runs (1–50) |
| GET | `/api/task-runs/{run_id}` | Full record: outcome, counts, trace, evidence links |
| GET | `/api/task-runs/{run_id}/evidence/{evidence_id}` | Screenshot PNG (`no-store`); requires the persona **and** scope to have permitted screenshots |

Example:

```json
POST /api/task-runs
{ "task_id": "form-request-accessible", "persona_id": "keyboard" }
```

Expected: `success` after 10 trace steps (6 interactions, 4 observations, 0 denials). The same task as a `keyboard` persona without `text_entry` ends `policy_denied` with the denied attempt in the trace. In the dashboard use section **03 / TASK RUNS**.

### Evidence and retention

What is stored, where, and for how long:

| Data | Location | Contents | Limits | Retention |
|---|---|---|---|---|
| Task-run record | `task_runs` table in the SQLite file named by `DATABASE_PATH` (default `./scan_results.db`) | Task, persona snapshot, effective scope, decisions, trace, outcome, counts. Typed text is stored only as a length (plus the value when it is one of the task's synthetic samples). No page HTML; observation summaries hold at most 300 characters of accessibility-tree text from the fixture. | 256 KiB per record; 200 trace events; ≤ 60 steps per run | **Kept until you delete it** |
| Screenshots | `EVIDENCE_DIR/<run_id>/<evidence_id>.png` (default `./evidence`) | Bounded PNG of the fixture page, only when the persona and the task scope both permit screenshots | ≤ 6 per run, ≤ 2.5 MB each | **Kept until you delete it** |

There is **no automatic pruning or expiry**, and no API to delete a run. To remove stored task runs, stop the app and delete the database file and the evidence folder (or delete individual run folders). Both locations are gitignored and must never be committed. The evidence endpoint serves a screenshot only while the stored record shows that the persona *and* the scope permitted it, and only for ids that exist in that run's own record.

Stored records are re-validated every time they are read. A row whose trace, counts, decisions or evidence disagree with each other (for example, tampered counts or a gap in the trace sequence) is treated as absent rather than shown. This is an integrity check against accidental corruption or casual edits, not protection against someone who can already modify the database and the code.

Generic scans keep their own evidence policy (see `retention_policy` in a scan report).

### Security limitations (read before extending)

Task runs and the legacy scanner are for **local, single-user use** on `127.0.0.1`. The API has no authentication and must not be exposed to a network.

- **No OS-level sandbox.** Containment relies on Chromium + Playwright request/WebSocket interception, a CSP, a trusted init script, blocked service workers/downloads/popups, a `MAP * ~NOTFOUND` host-resolver backstop for redirect hops, and `--force-webrtc-ip-handling-policy=disable_non_proxied_udp` (without it a page script could send UDP to an arbitrary address through WebRTC; this was reproduced against a loopback listener and the flag stops it). A Chromium vulnerability is outside what these controls address.
- **Only reviewed fixtures are supported.** The Scope Guard decides from exact URLs and typed actions, but the trusted probes (focused-element facts, success checks) read the page's own DOM. A deliberately hostile fixture could try to mislead them, so never add fixtures from untrusted sources.
- **Task runs are offline-only.** External targets are refused, not discouraged. Authorized external-site runs would need a separate scope-approval design.
- **Unimplemented actions** (pointer, DOM focus/click, scroll, zoom, semantic and visual-layout observations) are denied as `UNSUPPORTED`, never partially performed.
- **Legacy scanner (generic scans of public URLs).** Public-URL validation is stricter in 0.4.0 (IPv6 embeddings, numeric hosts, ports, userinfo, mixed DNS answers) but still has a DNS-rebinding time-of-check window, and page scripts on public sites are untrusted. Scan only sites you own or are authorized to test.
- **Teardown is not time-bounded.** Browser and driver shutdown is shielded from cancellation (both task runs and the legacy scanner) but has no timeout, so a hung browser could keep a request open.
- **One task run at a time.** A second request while a run is active gets HTTP 429.

### Extending toward AI action selection (Checkpoint 6)

A future planner should receive only a `PlannerHandle` and submit typed `ActionProposal`s to the same `TaskExecutor`. Audited properties of the current design:

- The handle's public surface is exactly `act`, `persona_allows`, `task` and `persona`; `task` is a `PlannerTaskView` (id, type, objective, scope, strategy) without success conditions, barrier rules, fixture expectations, probe selectors or limits.
- Nothing reachable through the public attributes of the handle, its results or its observations is a page, context, browser, gateway, executor, sandbox, probe or fixture-site object (tested).
- `act` supplies the run id and sequence itself, and any unknown parameter (a URL, script or selector) makes the proposal invalid before any decision layer runs.
- Success, barrier and denial outcomes come from the trusted verifier and the executor's own trace. A planner's claim that a step was blocked only counts when the trace holds a matching denial, and a claimed answer must match both the reviewed expected value and a permitted observation.
- Keyboard barriers are judged from the executed trace and trusted element identity, so an arbitrary action sequence cannot manufacture one (adversarial sequences are tested). The element identity used for this is kept by the executor and is not part of the observations a planner receives.

Limits of this boundary: it is an API boundary inside one Python process, not memory isolation. Planner *code* could still reach private attributes (for example `handle._executor`). Therefore AI model output must be treated purely as data (parse it into proposals; never `eval`/`exec` it or let it name code to run), and planners must stay in code that is reviewed like the rest of the app. Running the model client in a separate process would be a stronger boundary if Checkpoint 6 needs one.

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
synth-a11y/               App (FastAPI, Playwright, personas, task runner + Scope Guard, axe vendor, dashboard, tests)
synth-a11y/THIRD_PARTY_NOTICES.txt
```

## Current capabilities

- Real Chromium page load with legacy heuristics + vendored axe-core
- Structured persona library with policy validation
- Optional constrained AI persona **drafts** (review before use)
- Deterministic persona-constrained task runs on offline fixtures (navigation, synthetic form, information retrieval) with Scope Guard, independent verification, and stored traces
- Keyboard Tab/Shift+Tab probes and fixture activation checks
- Narrow-viewport overflow checks (640px and 320px)
- SQLite scan history + persona library + task-run persistence + JSON download + local evidence
- Optional Gemini summary of issue categories (if `GEMINI_API_KEY` is set)

## Responsible use

Only scan sites you own or are authorized to test. Do not use real credentials, payment flows, or sensitive private data. Findings are limited automated heuristics for further investigation — **not** WCAG certification. Do not treat synthetic personas as simulations of real people with disabilities.

## Course note

University of Cincinnati Senior Design · Synth A11y. Add teammates as GitHub collaborators on this repository.
