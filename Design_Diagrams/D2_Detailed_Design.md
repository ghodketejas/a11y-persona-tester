---
title: "Detailed System Design Part 2 (Design D2)"
author: "Tejas Ghodke and Sarvesh Pol"
---

**Synth A11y**

CS 5001 Senior Design, University of Cincinnati

Tejas Ghodke and Sarvesh Pol, Computer Science

# 1. Header, conventions, and D2 overview

**Project title:** Synth A11y

**System goal:** Give a local operator saved evidence of possible barriers on one authorized page, a separately verified outcome for one defined task under one constrained interaction profile, and a report that keeps verified barriers, inconclusive results, and tool failures distinct.

**Document subtitle:** Detailed System Design Part 2 (Design D2)

This document finishes the five components that Design D1 left open, and it states how those components meet the portal, the library, the scanner, and the report. It does not replace D0 or D1.

D0 named eight internal components, eighteen interfaces, and six decisions. D1 specified C3 Persona Task Runner, C4 Scope Guard, and C5 Results Store, including Algorithm 1, Algorithm 2, and structural decisions SD-01 through SD-08. D2 specifies the rest of C1 Test Setup Portal, C2 Persona Library, C6 Findings Prioritizer, C7 Report Dashboard, and C8 Accessibility Scanner. The task-run HTTP entrance and the per-step policy check stay in D1. The provider request that D1 mapped only on failure is stated here as I12, without repeating Algorithm 1.

The description matches the local prototype at software release v1.0.0, commit `022d6b7`. A later documentation commit does not change `synth-a11y/`. The application is one local Python process. It is not a hosted multi-user service. Profiles named `keyboard`, `screen_reader`, and `low_vision` approximate interaction constraints. They are not a screen reader, a person, or a WCAG certificate.

Design D0 and the task plan use the same component owners. Tejas Ghodke owns C1, C3, C4, and C8. Sarvesh Pol owns C2, C5, C6, and C7.

## Two-minute overview

An operator on the same machine opens the dashboard and asks one of two questions. A generic scan asks what a rule check can see on one authorized page or one local demo fixture. A task run, specified in D1, asks whether one reviewed fixture task finishes under one active profile. A report reads the rows the operator names. It does not launch the browser again and it does not call the model.

D0 drew the boundary and the goal. D1 specified how a task run is checked, refused, verified, and stored. D2 specifies how the page builds a request, how profiles are stored and narrowed, how a scan is probed and saved, and how stored rows become a ranked report that keeps a verified barrier, an inconclusive outcome, and a tool failure apart.

## Coverage

| ID | Component | Where the detail lives | This document adds |
|---|---|---|---|
| C1 | Test Setup Portal | D1: task-run body, lock, and I5 | Scan, persona, report, and export dispatch |
| C2 | Persona Library | D1: `evaluate_action` inside a task step | Catalog, custom profiles, drafts, accept, discard |
| C3 | Persona Task Runner | D1 Algorithm 1 | I12 request shape only |
| C4 | Scope Guard | D1 Algorithm 2 | No second algorithm |
| C5 | Results Store | D1 tables and SD-01 through SD-08 | No new table |
| C6 | Findings Prioritizer | D1: the `results_reports` row | Normalize, group, rank, compare |
| C7 | Report Dashboard | Not specified in D1 | Page flow, errors, and exports |
| C8 | Accessibility Scanner | D1: the `scans` row | Probe pipeline and URL check |

## Conventions

Identifiers C1 through C8, I1 through I18, and DL-01 through DL-06 mean the same thing as in D0. SD-01 through SD-08 mean the same thing as in D1. US-01 through US-04, UC-01, UC-02, and AC-US01-01 through AC-US04-03 come from `User_Stories.md`. This document does not add a REQ numbering. EC-01 onward and DR-01 onward are new in D2.

An HTTP status is the response on I2. A stored status such as `not_observed` or `planner_error` is a field inside a document that was returned with HTTP 200. Those are not interchangeable. A refusal before a write produces no schema 2.0 scan and no new report row. An omission is a named gap inside a report that was still built.

SQLite relationships in D1 are logical. No foreign key is declared. C6 and C8 do not own a new table. They read and write the C5 tables already specified.

JSON examples in this document are illustrative. They were assembled from the models and the tests that name those fields. They were not captured from a live server for this document. They contain no key.

## Report selection at the dashboard and API

Interface I6 distinguishes an empty dashboard selection, an empty JSON object, a missing stored record and an invalid request.

`POST /api/reports/generate` with a JSON object `{}` uses the defaults: no scan ids, no task-run ids, and `persist` false. The handler returns HTTP 200 and a schema 1.0 report. `metrics.completion.available` is false because the denominator is zero. No `task_barrier` finding is created. A missing but well-formed id is also HTTP 200, with an omission, not HTTP 422.

HTTP 422 on this route is a body the model rejects: an extra field, an id outside the safe pattern, a blank id, or more than 20 scan ids or 50 task-run ids. A body over 65,536 bytes is HTTP 413. The dashboard never sends the empty object. If no checkbox is selected, the page stops and shows that nothing was saved. See D0 Section 4, I6.

## Open technical questions

The scan URL check can still disagree with a later DNS answer. That gap is AC-US01-03. It is not closed by C4, because C8 does not call C4.

The start command binds `127.0.0.1`. The FastAPI application does not check the bind address and does not authenticate the caller. A different host argument would expose the same routes.

The dashboard has no cancel control. If the awaiting request is cancelled underneath the page, the browser process is still closed, and a scan that has not returned is not saved. There is no application audit log.

A confirmed link from a scan finding to a task barrier requires the same page key. Fixture task keys and public scan URLs usually differ, so many reports record no confirmed link. That is the rule, not a hidden merge.

A custom profile is stored as active. A model draft is not. There is no second reviewer in the process.

# 2. Finished components, the D2 diagrams

Figure 1, in Section 3, is the D2 diagram. It shows the forward path and the stops. Section 2 states the data, the steps, and the interfaces those boxes use. C3, C4, and C5 are cited, not restated.

## 2.1 C1 Test Setup Portal

C1 is the FastAPI process in `app/main.py`. It accepts a loopback HTTP request and calls C2, C3, C5, C6, or C8. It does not probe a page, rank findings, or decide task success. It owns no SQLite table. The in-memory task lock is process state, not a row.

**Data.** Scan, persona, report, and export bodies are transient request models. They are discarded after the response. A successful scan is passed to C5 on I9. A report is passed to C5 on I16 only when `persist` is true. Task-run persistence stays on I15, specified in D1. The only durable configuration C1 reads is the optional environment file `synth-a11y/.env`, loaded without overriding variables that are already set. Names that matter are `GEMINI_API_KEY`, `GEMINI_MODEL`, `AGENT_GEMINI_MODEL`, `AGENT_AI_DISABLED`, `PERSONA_AI_DISABLED`, `CHROMIUM_EXECUTABLE`, and `EVIDENCE_DIR`. Values are not written into this design.

**Behavior.**

1. Serve `GET /` as the dashboard file, with a content security policy that allows only the same origin.
2. For `POST /api/scans`, require `url` of 6 to 2,048 characters. `task_target` defaults to empty and is at most 100 characters. `use_ai` defaults to false. `persona_ids` holds at most five ids, each 1 to 64 characters. Reject the body with HTTP 422 before any browser work.
3. Ask C2 to resolve those persona ids. An unknown id, an inactive profile, or an unsafe id is HTTP 422. Duplicate ids in the list are skipped. An empty list means no selection.
4. Call C8. `ScanError` becomes HTTP 422 and does not save a document. On success, attach the built-in persona list for schema compatibility and, when ids were resolved, a `persona_selection` object with `governs_execution` false.
5. If `use_ai` is true, call the summary on I17. A missing key or a provider failure changes `ai_status` only. The scan document is still saved.
6. Save through C5 and return the stored document with HTTP 200.
7. Persona, report, and task routes are separate. The task-run body, the 1,024 byte cap, the single-run lock, and the I5 refusals are D1. A second task request while the lock is held is HTTP 429 and does not start work.
8. Report generation and export use the 65,536 byte reader. Validation failures are HTTP 422 with a list of `field` and `message`. Oversized bodies are HTTP 413.

There is no login step and no session cookie. Any client that can reach the process can call the routes. The intended boundary is the loopback start command in the project README, not a check inside C1.

**Interfaces.** D1 specifies the task handoff on I5. The table below lists the other HTTP endpoints on I2.

| Route | Input | Success | Error |
|---|---|---|---|
| `POST /api/scans` | `url`, optional `task_target`, `use_ai`, `persona_ids` | HTTP 200, scan schema 2.0 | 422 on the model, on C2, or on `ScanError`. No schema 2.0 row |
| `GET /api/scans` | `limit` 1 to 50, default 30 | List of summaries | 422 if `limit` is outside 1 to 50 |
| `GET /api/scans/{id}` | Safe id, enforced by the store lookup | Stored document | 404 `Scan not found` |
| `GET` scan evidence | Safe scan id, safe evidence id, and a captured item | `image/png` | 400 unsafe ids, 404 missing scan, item, or file |
| `POST /api/reports/generate` | `scan_ids`, `task_run_ids`, `persist` default false | HTTP 200, report schema 1.0, including the empty object | 413 over 65,536 bytes. 422 on a rejected body or a storage error when `persist` is true |
| `POST /api/reports` | Same model. The page sends `persist` true | Same as generate | Same as generate |
| `POST /api/reports/export` | The same ids plus `format` of `json`, `html`, or `csv` | File download, not persisted by this route | 413 or 422 as above, or 422 if the export exceeds 1,048,576 bytes |
| `GET /api/reports/{id}/export` | `format`, default `json` | File for that saved report | 400 bad id, 422 bad format, 409 stale members, 404 missing |
| Persona routes | Section 2.2 | Section 2.2 | Section 2.2 |

The scan evidence route is `GET /api/scans/{scan_id}/evidence/{evidence_id}`. I3 is the in-process call `scan_site(url, task_target)` after persona resolution. I6 is `build_results_report`. I9 for a scan is `save_scan` after C8 returns. I17 runs only when `use_ai` is true, and only after the scan document exists in memory.

Illustrative blocked scan, the AC-US01-03 URL. HTTP 422. The detail string is the validator message for an IP literal:

```json
{"detail": "Private, loopback and reserved IP addresses cannot be scanned."}
```

The body has no `schema_version`. A host name such as `localhost` uses a different sentence, `Local/private network websites are blocked in this prototype.` The acceptance check is that the text states the target is private or blocked.

Illustrative empty report body. HTTP 200, not 422:

```json
{"scan_ids": [], "task_run_ids": [], "persist": false}
```

The response is a schema 1.0 report whose completion metric is unavailable and whose findings do not contain a `task_barrier`.

## 2.2 C2 Persona Library

C2 holds built-in, custom, and generated profiles and answers whether one profile is usable. The decision `evaluate_action` on a task step is I10 in D1. D2 specifies the catalog and the lifecycle around that check. C2 does not authorize a fixture URL and does not drive the browser. A profile is not a human participant.

**Data.** The three baseline profiles live in code, not in the `personas` table. Their ids are `keyboard`, `screen_reader`, and `low_vision`. Each is schema 1.0, provenance built-in, and review status active. Custom and generated profiles are rows in `personas`, the table D1 already specifies. C2 does not add a column. A profile stores id, display name, base profile id, provenance, review status, needs, method, limitations, and a capability set. Usable means review status `active`. A draft or a discarded row is not usable.

Capabilities may remove actions or keys, lower a text length, narrow viewport or zoom bounds, or turn pointer, DOM shortcuts, or visual observation off. They may not add an action the base does not have. Validation is `capabilities_are_subset` against the built-in base.

**Behavior.**

1. `GET /api/personas` returns the three built-ins only.
2. `GET /api/personas/library` returns built-ins plus stored profiles, hiding discarded rows.
3. `POST /api/personas/custom` copies a built-in base, applies the requested narrowing, and stores the profile as `user_configured` and `active`. A widening, an unknown base, or an extra field is HTTP 422. No draft step exists on this path.
4. `POST /api/personas/generate` is optional. If `PERSONA_AI_DISABLED` is set, or `GEMINI_API_KEY` is absent, the response is HTTP 503 and no profile is stored. A provider timeout or HTTP failure is also HTTP 503. Model JSON is validated locally. Unknown keys, a wider capability, or a non-object is rejected. One repair prompt is sent only for that rejection. A second rejection is HTTP 422 and stores nothing. A valid result is stored as `ai_generated` and `draft`.
5. `POST /api/personas/{id}/accept` moves a draft to `active`. Built-ins are refused. A discarded profile is refused. An already active profile is returned unchanged.
6. `DELETE /api/personas/{id}` sets `discarded` and keeps the row. Built-ins are refused. A discarded profile cannot be accepted later.
7. Scan selection uses only active profiles and records `governs_execution` false. Task runs, in D1, require an active profile and then call I10 on every proposal.

**Interfaces.** The HTTP paths are `POST /api/personas/custom`, `POST /api/personas/{id}/accept`, `DELETE /api/personas/{id}`, `POST /api/policy/evaluate`, and `POST /api/personas/generate`. Scan selection calls `resolve_selected_personas`.

| ID | Call | Input | Output | Error |
|---|---|---|---|---|
| I4 | `POST` custom | Base id, display name, optional narrowing | Public summary, status active | 422 if the base is unsupported or the set widens |
| I4 | `POST` accept, or `DELETE` | Persona id | Updated summary | 422 for a built-in, a missing row, or a discarded accept |
| I4 | resolve selected ids | Up to five ids | Profiles, or an empty list | HTTP 422 before I3 |
| I4 | `POST` policy evaluate | Persona id and one action | `allowed`, `reason_code`, `message`, `action`, `persona_id` | 404 `Persona not found` |
| I10 | `evaluate_action` on a task step | D1 | D1 | D1. A denial does not reach the browser |
| I18 | `POST` generate | Base id, requirements of 1 to 400 characters, optional name hint | Draft summary, status `generated` | 503 when status is `not_configured`, `disabled`, or `unavailable`. 422 when status is `rejected`. `persona` is null |

Illustrative I18 failure when the key is absent. HTTP 503:

```json
{"detail": {"status": "not_configured", "reason": "missing_api_key", "persona": null}}
```

The prompt sent on I18 asks for a narrower profile. It does not include evidence, page HTML, or a key in the stored result. Timeout is 20 seconds. Output is cut at 4,000 characters before local checks.

## 2.3 C6 Findings Prioritizer

C6 builds one report from explicit stored ids. It is `build_results_report` in `app/reporting/service.py`. It does not launch Chromium and it does not call the model. The `results_reports` row, the size cap, and the lack of a foreign key are D1. D2 specifies how findings are chosen.

**Data.** C6 owns no table. Inputs are scan documents schema 2.0 and task-run documents schema 1.1, loaded by id. The output is one report document, schema 1.0, generation version 1.0. Fields the builder always sets include `report_id`, `selection` (requested ids, loaded ids, omissions, truncation, non-barrier counts), `findings`, `finding_groups`, `priorities`, `associations`, `outcomes`, `metrics`, `comparisons`, `recommendations`, `limitations`, `dedup_rule`, and `priority_rule`. A new id is a 32-character hex UUID. `membership_frozen` is true in the document even when `persist` is false. The insert happens only when the caller sets `persist`. The saved JSON must be schema 1.0 and at most 1,048,576 bytes, which is the D1 cap.

**Behavior.**

1. Reject more than 20 scan ids or 50 task-run ids. Duplicate ids are kept once, in first-seen order, and the duplicate is an omission `duplicate_id_ignored`.
2. Load each scan. A missing row is `missing_or_unreadable`. A document without an `issues` list is `unsupported_or_corrupt`. A task run that will not load is `missing_corrupt_or_unsupported`. Loading continues for the other ids.
3. Turn each scan issue into a finding of kind `scan_issue`. The engine is `axe`, `reflow`, `legacy`, or a short source label. The page key is scheme, host, path, and the raw query. The fragment is dropped. The target digest is a SHA-256 of the full selector. An uncertain target stays uncertain and is not grouped by a truncated prefix.
4. Turn a task run into a finding only when `outcome.status` is `accessibility_barrier`, `barrier` is present, and `probe_confirmed` is true. The kind is `task_barrier`, the engine is `task_verifier`, and the rule id is the barrier kind. Every other stored status is counted in `non_barrier_outcome_counts` and listed in `outcomes`. It is not a finding. `not_observed` and `planner_error` stay in that count.
5. Stop adding findings at 500. Set `findings_truncated`. Do not fail the report.
6. Group findings whose kind, engine, rule id, page key, and target digest match. Title, severity, and WCAG tags do not merge rows. Engines stay separate, so a legacy row and an axe row about a related problem remain two groups. Group id is `grp_` plus the first 16 hex characters of the SHA-256 of the canonical identity JSON.
7. Associate a scan finding with a barrier only when the page keys are equal and not unknown. No shared page key yields `no_link`. A related rule on the same page can be `confirmed` or `possible`. If either stream is empty, the only association is `insufficient_evidence`. A `possible` association does not change priority.
8. Assign priority, then sort by tier and group id. `task_barrier` is P1. A scan group with a confirmed association, or a serious impact that also has a WCAG tag, is P2. Serious without WCAG, or moderate with WCAG, is P3. Another known impact is P4. Unknown impact, or an uncertain target with no impact, is PU. Text from a model is not an input to this step.
9. Compute task metrics with explicit denominators. Zero runs make `task_completion_rate.available` false and the rate null. Comparisons by persona and by planner provenance are descriptive. Repeated attempts stay a multiset. There is no best-run pick. Recommendations are fixed templates for some rule ids, plus workflow notes for `policy_denied`, `scope_denied`, and `planner_error`. Those notes are counts, not new barriers.
10. Copy the limitation list. It includes the sentence `No WCAG certification, legal compliance score, or representative disabled-user claim.` Import of outside findings is deferred and is not accepted.

**Interfaces.** The dashboard sends its HTTP request to C1 on I2. C1 calls the in-process report builder in C6 on I6. I16 is a read of the named documents and, when `persist` is true, one insert. A later `GET /api/reports/{id}` reloads that document and checks that every member still loads. If a member is gone, the response is HTTP 409 and the row is not rewritten. List responses are summaries. They omit findings.

## 2.4 C7 Report Dashboard

C7 is the page in `app/static`: `index.html`, `styles.css`, and `app.js`. The same process serves it at `GET /`. C7 does not keep the system of record. Session storage holds only the last scan persona ids, the last task id, and the last task persona id, under the keys `synth-scan-personas`, `synth-task-id`, and `synth-task-persona`. Evidence and reports are not stored there.

**Data.** Transient page state is the open scan, the open task run, the open report, the checkbox selection, and an export mode of `matched`, `snapshot`, or `stale`. No component table belongs to C7.

**Behavior.** The header moves among overview, scan, personas, tasks, results, and history. Back follows the hash. The page does not clear fields when the view changes.

1. Scan submit reads the URL, the task target, the AI checkbox, and the selected persona ids. An empty URL throws before `fetch`. The status text says validation, then that the scan was submitted and that live progress and cancellation are unavailable. The body is the I2 scan object. HTTP errors are shown from `detail` when the JSON has one, otherwise as `Request failed: HTTP` plus the status. The page does not retry. A successful body is rendered and the history lists refresh.
2. A task submit checks that the persona is active in the loaded library and that the task id is in the catalog. If AI is selected while the control is disabled, the page stops and says the run was not started. The body is only `task_id`, `persona_id`, and `planner_mode`. The rendered outcome is the server's `outcome.status`. The page does not map that word onto a different success.
3. Report generate reads the checked scan and task-run ids. If both lists are empty, the status is `Select at least one stored scan or task run. Nothing was saved.` and no request is sent. Otherwise the page `POST`s `/api/reports` with `persist` true. The status says this does not start a scan, a task, or a model call.
4. Changing a checkbox after a report is open marks the export stale and disables the export buttons. The report on screen stays the snapshot that was saved. A new file requires Generate again.
5. Export calls `GET /api/reports/{report_id}/export?format=` with `json`, `html`, or `csv`. The file is the saved report, not a fresh selection. Filenames are `synth-a11y-report.json`, `synth-a11y-report.html`, and `synth-a11y-report.csv`.
6. History opens a stored scan, task run, or report by id. Evidence images use the scan or task-run evidence routes. The page does not offer a share URL or a compliance badge.

**Interfaces.** I1 is this page. I2 is `fetch` to the routes in Sections 2.1 and 2.2. A network failure before any status is the sentence `Network connection failed before a response arrived.` C7 does not call C5 except through those HTTP routes.

## 2.5 C8 Accessibility Scanner

C8 is `scan_site` in `app/scanner`. It checks one authorized public `http` or `https` URL, or `demo://inaccessible` or `demo://accessible`. It does not run a persona task. Persona metadata attached later by C1 does not change the probes. A keyboard result of `reachable` means the named label appeared in the tab walk. It is not task success.

**Data.** The return value is one scan document, schema 2.0, `app_version` `1.0.0`. C5 stores it after C1 accepts it. C8 does not insert the row itself. Evidence PNGs live under `EVIDENCE_DIR`, default `evidence/`, which D1 already separates from the SQL row. The current capture writes an overview and, only when the 320 CSS pixel view overflows, one `reflow-320` image. The cap is six images and 2,500,000 bytes each. The function does not take six pictures. An oversized file is deleted and the item status is `skipped`. A failed shot stores a short reason and no absolute path, except the gap in the axe-file case below.

The summary counts rows. `total_issues` and `combined_finding_rows` count legacy issues, reflow issues, and axe violations together. `counts_represent_unique_violations` is false. `legacy_issue_count` is the legacy list plus a horizontal-overflow row when that reflow issue is present. Axe incomplete results are a separate list. They are not passes and they are not in the impact totals. `ai_status` starts as `not_requested`.

**Behavior.**

1. If the URL is not one of the two demo fixtures, validate it. The scheme must be `http` or `https`, with no user name or password, an ASCII host, and port 80 or 443 or none. Local suffixes, non-public IP literals, and numeric host tricks are rejected. DNS lookup runs off the event loop with a 6 second cap. Each answer must be a public unicast address. Failure becomes `ScanError` and HTTP 422. No document is saved.
2. Open headless Chromium. Demo HTML is set from memory. A public URL is loaded with `domcontentloaded` and a 20 second timeout, and every later request is checked again. WebSockets are closed. Popups are closed. This is not an operating-system sandbox. A DNS change after the check can still reach Chromium. That residual risk is stated in the validator.
3. Run the legacy DOM heuristics, then vendored axe-core 4.14.1 from `app/vendor/axe-core`, then a keyboard probe, then reflow at 640 and 320 CSS pixels, then an accessibility-tree snapshot, then screenshots. The keyboard walk records up to the first 60 distinct Tab stops. `not_observed` on that probe means the label was not in that walk. It is not a confirmed barrier.
4. If axe cannot be loaded or executed, `engines.axe.status` is `error`, violations are empty, and the rest of the document can still be built. Empty violations are not treated as passes. A missing vendor file stores the exception text, which can include a path. A failed screenshot stores a short reason and does not store a path.
5. A Playwright timeout becomes `The website did not load before the 20-second timeout.` A missing Chromium install becomes a short install instruction. Other browser failures become `Browser could not load or test this site. Check the URL and try again.` All of these are HTTP 422 from C1 and do not save schema 2.0.
6. The browser and the Playwright driver are closed on success, on failure, and if the task is cancelled during launch or teardown. Cancellation does not produce a partial row, because the save is in C1 after this function returns.
7. The document disclaimer says the result is limited automated heuristics plus axe-core rules, not WCAG certification and not a substitute for tests with people who use assistive technology.

**Interfaces.**

| ID | Call | Input | Output | Error |
|---|---|---|---|---|
| I3 | `scan_site` | URL and optional task target | Schema 2.0 document in memory | `ScanError`. C1 maps it to HTTP 422 and skips I9 |
| I7 | Playwright | Navigation, axe injection, Tab probe, viewport, snapshot, screenshots | Probe dictionaries | Timeout or browser error becomes `ScanError`. An axe error can instead be a field in a document that still returns |
| I8 | Public fetch or fixture HTML | URL that passed step 1, or a demo URL | Loaded page | Redirects and later requests are checked again. A failed check aborts that request. Demo pages do not use the network |

I8 does not apply the task-run scope rules. Network egress on a task run stays denied under D1 and DL-03.

## 2.6 Integration and glue

**Startup.** The documented command is `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`, run from `synth-a11y/`. Health at `GET /api/health` reports version `1.0.0`, the two demo URLs, evidence policy, the persona enforcement sentence, task mode `offline_fixture` with external runs `refused`, and reporting schema 1.0 with import `deferred`. Health does not prove that Chromium or a model key is installed.

**Authentication.** None is implemented. There is no account, no token, and no role check. D0 already left the identity provider out. The content security policy on the HTML response limits scripts and frames. It does not identify the operator.

**Notifications.** C7 shows status and error messages in the dashboard. Its `aria-live` region announces updates to assistive technology. Notification state lives on the page and has no database table.

**Logging.** Application modules do not call a logger. A running server may print its own access lines. Those lines are not a designed audit trail, and this design does not define a log schema.

**Concurrency.** Task runs share one asyncio lock in C1. Scans do not take that lock, so two scans can overlap. Reports are reads and optional inserts through SQLite. The connection wait is the 10 second lock timeout from D1. There is no job queue and no retry of a refused request.

**Browser lifetime.** Scan Chromium is created and closed inside C8, including on cancellation. Task Chromium is the D1 sandbox: fixture pages from memory, host resolution denied, and network egress denied. The two browsers are not one session.

**I12, the provider body D1 left open.** When a task run is already in AI mode, each planning call sends a `PlannerInput` of protocol version 1.0: a task brief, a persona brief, the permitted actions, progress, a run summary, and a bounded history. The task brief carries a goal and visible labels, not a URL and not the expected result. Observations are truncated. The session budget is 30 calls, 10 seconds each, 32,000 request bytes, and 256 output tokens. Screenshots are not part of that input. A failure before the run starts is the D1 HTTP 503 with no row. A failure after the run starts is `planner_error` or `timeout`, not `accessibility_barrier`. There is no silent switch to the deterministic planner.

**I17.** The scan summary sends at most 25 finding ids, impacts, and titles. It does not send page HTML. Timeout is 25 seconds. Missing key: `ai_status` `not_configured`, summary null, scan saved. Provider failure: `unavailable` plus the exception class name, scan saved. `use_ai` false leaves `not_requested`.

**Sequence.** A saved scan is C7, then C1, then C2 if ids were sent, then C8, then optional I17, then C5. A saved report is C7, then C1, then C6 reading C5, then C5 again only if `persist` is true. A task run stays on the D1 path: C7, C1, C3, with C2 and C4 before any browser action, then one C5 insert if the run started. Nothing in D2 adds a ninth component.

# 3. Edge cases and error handling

Figure 1 shows the stops and the stored results that are not verified barriers. The table uses the same EC ids. Decision words are the ones the implementation uses: stop, degrade, or surface. No row claims an automatic retry except EC-15, which has one repair prompt for rejected model JSON and no retry when the provider is absent.

![Figure 1. Error paths for a scan, a profile draft, and a report. Arrows connect components. Each panel names its refusal, degraded result or stored outcome.](D2_Error_Paths.png){width=9.4in}

| ID | Component | Category | Trigger | Decision | Observable outcome |
|---|---|---|---|---|---|
| EC-01 | C7 | Boundary | Scan submit with an empty URL | Stop | Page text asks for an offline example or an authorized URL. No `POST /api/scans` |
| EC-02 | C7 | Boundary | Report generate with no scan and no task run checked | Stop | `Nothing was saved.` No `POST /api/reports` |
| EC-03 | C1, C6 | Boundary | `POST /api/reports/generate` with `{}` | Surface | HTTP 200, schema 1.0, completion unavailable, no `task_barrier`. The page avoids this body by EC-02 |
| EC-04 | C1, C6 | Boundary | More than 20 scan ids, more than 50 task-run ids, or a report body over 65,536 bytes | Stop | HTTP 422 for the counts. HTTP 413 for the size. No report row |
| EC-05 | C6 | Boundary | Normalized findings reach 500 | Degrade | `findings_truncated` true. Later findings are omitted. The HTTP status stays 200 |
| EC-06 | C8 | Boundary | A screenshot is over 2,500,000 bytes | Degrade | That item is `skipped`, the file is removed, and the scan can still be saved |
| EC-07 | C8 | Timing | DNS exceeds 6 seconds, or navigation exceeds 20 seconds | Stop | HTTP 422. The timeout sentence names 20 seconds when the load times out. No schema 2.0 row |
| EC-08 | C1 | Timing and concurrency | A second `POST /api/task-runs` while the lock is held | Stop | HTTP 429, `A task run is already in progress`. No second row. Specified as D1 Algorithm 1. No queue |
| EC-09 | C7, C8 | Timing | The operator wants to cancel a scan or task that is waiting | Surface | The page says cancellation is unavailable. There is no cancel route. If the request is cancelled under the page, Chromium is closed and an unfinished scan is not saved |
| EC-10 | C8 | Bad input | `POST /api/scans` for `http://127.0.0.1` | Stop | HTTP 422. Detail says private, loopback, and reserved addresses cannot be scanned. No schema 2.0. The DNS rebinding gap on public names remains |
| EC-11 | C1 | Bad input | Scan URL shorter than 6 characters, longer than 2,048, or a body the scan model rejects | Stop | HTTP 422 from the request model. C8 is not called |
| EC-12 | C1, C6 | Bad input | A report request body includes a scan or task-run ID outside the allowed pattern | Stop | The request fails validation with HTTP 422 before C6 builds a report. A malformed saved-report ID in the GET route returns HTTP 400 |
| EC-13 | C1, C2 | Bad input | A scan names an unknown persona id, or a draft or discarded id | Stop | HTTP 422 before `scan_site`. Duplicate ids in one list are ignored rather than rejected |
| EC-14 | C6 | Bad input | A well-formed id that is not a stored scan or task run | Surface | HTTP 200. Omission `missing_or_unreadable` or `missing_corrupt_or_unsupported`. This is not EC-03 and not HTTP 422 |
| EC-15 | C2 | External dependency | Persona generate with no key, with `PERSONA_AI_DISABLED`, or with a provider timeout | Stop | HTTP 503, `persona` null, no active profile. One repair call exists only after rejected JSON, and that second failure is HTTP 422 |
| EC-16 | C1, C8 | External dependency | `use_ai` true and the key is missing, or the summary call fails | Degrade | The scan is saved. `ai_status` is `not_configured` or `unavailable` plus the exception name. Not a barrier |
| EC-17 | C8 | External dependency | Vendored axe cannot be injected or returns an error | Degrade | The scan can still be saved. Axe status is `error`. Empty violations are not passes. A missing file can leave a path in that error string |
| EC-18 | C6 | Boundary | A selected run is `not_observed`, `planner_error`, `success`, or a barrier that is not probe-confirmed | Surface | The run is an outcome and a non-barrier count. It is not a finding and not P1. Model text is not consulted |
| EC-19 | C6, C5 | External dependency | `GET` a saved report after a member row was removed | Stop | HTTP 409. The saved document is not rewritten and is not rebuilt from a new scan |
| EC-20 | C2 | Bad input | A custom profile would add an action, a key, or a wider text, viewport, or zoom range. Or accept or discard is called on a built-in | Stop | HTTP 422. No browser and no active generated profile |

EC-08 and EC-10 are included because the portal and the scanner meet the task lock and the scan URL check. The task-run field checks and the scope deny codes remain D1.

## Handlers and recovery

The entries below identify the handler for each observed code path and what an operator can do afterward. They describe release behavior. Calling a handler here does not establish a tested recovery.

| ID | Handler | Recoverability |
|---|---|---|
| EC-01 | bindScanForm | Enter a permitted target and resubmit. |
| EC-02 | bindReports | Select one or more stored records and generate again. |
| EC-03 | reports_generate / build_results_report | Valid empty result. Selecting stored evidence changes the next result. |
| EC-04 | _read_bounded_json / ReportRequest | Reduce the body or ID counts before resubmitting. |
| EC-05 | build_results_report | Read the truncation flag. A smaller selection can avoid the bound. |
| EC-06 | capture_evidence | The saved scan retains its evidence status. The skipped image is unavailable. |
| EC-07 | validate_public_url_async / open_target_page | A later request may succeed after DNS or page availability recovers. |
| EC-08 | create_task_run | Wait for the active run to finish, then submit the second request. |
| EC-09 | bindTasks / bindScanForm / open_target_page | The UI has no cancel command. A completed or disconnected request follows its own cleanup path. |
| EC-10 | validate_public_url_async | Supply an authorized, supported target. The refused scan has no stored result. |
| EC-11 | ScanRequest / create_scan | Correct the request fields before resubmitting. |
| EC-12 | ReportRequest | Supply an ID in the accepted format. |
| EC-13 | resolve_selected_personas | Select an active supported profile or remove the selection. |
| EC-14 | build_results_report / load_selection | Read the omissions and correct the selection when the intended member is available. |
| EC-15 | personas_generate | Restore provider availability for a later request. An absent provider creates no draft. |
| EC-16 | create_scan | Read the saved base scan. A subsequent request may obtain the optional summary. |
| EC-17 | scan_site | Inspect the recorded axe status. Successful probes do not establish that axe ran. |
| EC-18 | build_results_report / prioritize_groups | Read the stored outcome in its own class. A new finding requires qualifying evidence. |
| EC-19 | reports_detail | Recover the missing member if available or select valid records for a different report. |
| EC-20 | create_custom_persona / accept_persona / discard_persona | Use a supported narrowing or select a mutable draft. |

## Edge coverage by component

The four columns index the specified paths across D1 and D2. A shared failure can reach more than one component. The task runner and guard remain specified in D1.

| Component | Boundary | Timing or concurrency | Bad or missing input | External dependency |
|---|---|---|---|---|
| C1 Portal | Body and ID list caps, EC-04 | Single active task, 429, EC-08 | Request-model rejection, EC-11 | Scan summary unavailable, EC-16 |
| C2 Personas | Up to five selected profiles, resolve_selected_personas | Generator timeout, EC-15 | Inactive or widened profile, EC-13/20 | Provider unavailable, EC-15 |
| C3 Task runner | Action and run budgets, D1 Algorithm 1 | Run deadline and interrupted outcome, D1 Algorithm 1 | Unknown task or unusable profile refused by resolve_run_request | Unavailable AI selection refused by select_planner |
| C4 Scope Guard | authorize_budget checks action limits, D1 Algorithm 2 | Elapsed run budget checked before a step, authorize_budget | Unknown or disallowed action denied, authorize_action | An external navigation target is refused, authorize_navigation_target |
| C5 Store | Read and write document bounds, D1 SD-01 through SD-08 | SQLite lock wait is 10 seconds in _connect | Corrupt or unsupported selected member is omitted, EC-14 | Missing stored report member on reload, EC-19 |
| C6 Prioritizer | Finding bound and empty selection, EC-03/05 | Membership can change between save and reload, EC-19 | Invalid ID and missing member follow different paths, EC-12/14 | Member read failure is recorded, EC-14/19 |
| C7 Dashboard | Empty input or selection, EC-01/02 | In-flight operation has no UI cancel, EC-09 | Form and API errors are displayed by the submission handlers | Browser or backend failure is surfaced in the page, bindTasks / bindScanForm |
| C8 Scanner | Image bound, EC-06 | Resolution or navigation timeout, EC-07 | Unsupported address refused, EC-10 | Summary or axe unavailable, EC-16/17 |

# 4. Requirements traceability

The requirements are the four stories, two use cases, and twelve acceptance criteria in `User_Stories.md`. Design coverage is not a test run. This table does not mark any criterion passed. Where a limit remains, the gap column says so.

| Requirement | Design | How it is addressed | Gap or limit |
|---|---|---|---|
| US-01 | C7, C1, C8, C5, I1, I2, I3, I8, I9. D0 Figure 2 and D2 Figure 1 (EC-10) | A scan of an authorized page or a demo fixture can be saved as schema 2.0. The page shows that document | The scan is a rule and probe record. It does not verify that a task finished. Persona ids on the scan do not govern probes |
| US-02 | C3, C2, C4, C5 in D1. C7 sends the three-field body. D1 Figure 2 | D1 Algorithm 1 stores one verified outcome and the trace. C7 renders `outcome.status` as returned | The task path cannot open an arbitrary public page. That limit is DL-03 |
| US-03 | C6, C7, I6, I16. DL-04 and DL-06. D0 Figure 4 and D2 Figure 1 (EC-18) | A report ranks a probe-confirmed barrier as P1 and counts other outcomes without turning them into findings. Limitations include the required sentence | Priority is a fixed tier, not a judgment that a person would make. Confirmed links need matching page keys |
| US-04 | C4 and C3 in D1. C1 rejects an extra address before I5. C8 uses a different check. D1 Figure 2 | A task body with an extra URL is HTTP 422 and stores nothing. Catalog scope stays offline | The generic scanner does not inherit the fixture guard. AC-US01-03 is the remaining scan-path gap. There is no OS sandbox |
| UC-01 | C3 in D1. C7 task form. C5 read back | The main, alternate, and exception flows are Algorithm 1: deterministic success, keyboard barrier, and HTTP 503 with no row when AI is not ready | Screenshot files are outside the keyboard postcondition, as the use case already says |
| UC-02 | C4 and the catalog in D1. C1 lock. C7 | The catalog reports `offline_fixture` and `refused`. A second request is EC-08. An extra address is the D1 422 | Refusing the task request does not authenticate the operator. Loopback is the start command |
| AC-US01-01 | C8 steps 1 to 5, C1 step 6, C5 `scans` | The scan response is schema 2.0 with the summary fields the criterion names, including `ai_status` `not_requested` when AI is off. A later GET returns the stored document | This design does not record executing that demo scan. `keyboard.task_status` `reachable` is the generic probe, not a task run |
| AC-US01-02 | C2 `selection_metadata`, C1 step 4 | `governs_execution` is false and the selected id is kept. Probe counts are unchanged because C8 never reads the persona | Selecting a persona on a scan must not be described as a persona-governed run |
| AC-US01-03 | C8 step 1, EC-10. D2 Figure 1 | `http://127.0.0.1` is HTTP 422, the detail says the address is private or blocked, and schema 2.0 is absent | The check can race a later DNS answer for a public name. C4 is not applied to C8 |
| AC-US02-01 | D1 Algorithm 1, C7 step 2. D1 Figure 2 | C7 sends the two IDs and the selected planner mode. For this criterion it sends `deterministic`. The verifier sets the success fields | Covered in D1. Not re-tested for this document |
| AC-US02-02 | D1 verifier, C6 step 4 | `accessibility_barrier` with `probe_confirmed` is the only task finding C6 will rank | A barrier object without probe confirmation does not become a finding. EC-18 |
| AC-US02-03 | D1 I5, I12 in Section 2.6 | AI mode with no ready provider returns HTTP 503, code `AI_PLANNER_NOT_CONFIGURED` when the key is absent, and the message says no run was started. No row | There is no hidden deterministic fallback. A live provider call is not part of this design note |
| AC-US03-01 | D1 verifier outcome `not_observed`, C6 step 4, EC-18 | `FACT_NOT_PRESENT` stays an outcome with a null barrier. It is counted and not listed as a finding | The criterion is a task result. The report half of the separation is AC-US03-02 |
| AC-US03-02 | C6 steps 4 to 8, EC-03 and EC-18. D2 Figure 1 | Two named run ids and no scan ids produce schema 1.0. The confirmed keyboard barrier is `task_barrier` and P1. The `not_observed` run is absent from findings and present in outcomes. Generation does not open a browser | If the page keys differ, a scan issue is not promoted by sitting in the same report |
| AC-US03-03 | C6 step 10, `REPORT_LIMITATIONS` | The limitations list includes the exact sentence in the criterion | The sentence is a limit on the claim. It is not a certification workflow |
| AC-US04-01 | D1 task model, C1 task reader | An extra `url` is HTTP 422 and the run list is unchanged | The illustrative 422 body in D1 is the field-error list. It is not a stored run |
| AC-US04-02 | D1 catalog and stored scope | Catalog `mode` is `offline_fixture`, `external_runs` is `refused`, and stored scope keeps egress and external navigation denied with `local_fixture_only` | C8's public URL check is a different control and must not be cited as this criterion |
| AC-US04-03 | C1 lock, EC-08, C7. D2 Figure 1 | The second response is HTTP 429 with the stated detail and does not add a run id | The lock is in one process. A second process would not share it. DL-01 |

**Reverse check.** C1 is the entrance for US-01, US-02, US-03, and US-04. C2 supports US-01 as scan metadata and US-02 as the profile the task runner checks. C3 and C4 are US-02 and US-04 in D1. C5 stores the documents those stories read back. C6 and C7 are US-03, and C7 also presents US-01 scans. C8 is US-01. No component is only infrastructure with no story, and no story is left without a component. The glue in Section 2.6 is the bind, the missing authentication, and the browser lifetime around those components. It is not a new component.

## Later requirements cross-reference

This December 7 reconciliation retains the original story baseline above. Requirements Document v1.1 gives priorities to the functional and nonfunctional requirements. The constraints are inherited. Technical Specification v1.2, section 6 supplies the corresponding planned test IDs and design status. The functional exclusions remain out of scope.

| ID | Requirement or constraint | Priority | Design element | How it is addressed or limited |
|---|---|---|---|---|
| REQ-01 | Store scan schema 2.0 only for an accepted target | Must | C8, D2 Section 2.5, C1, D2 Section 2.1, C5, D1 SD-01, I3, I8, I9 | C8 checks the target before C5 saves a scan. Figure 1, EC-10. |
| REQ-02 | Scan persona id is metadata and does not govern probes | Should | C1 and C2, D2 Sections 2.1 and 2.2, DR-02, I4 | An accepted persona labels the scan without changing the probes. |
| REQ-03 | Verifier sets the task outcome for one catalog task | Must | C3, D1 Algorithm 1, DL-04, I5, I13 | The verifier checks the resulting page against the task criteria. D1 Figure 2. |
| REQ-04 | Extra task-run field is HTTP 422 and writes nothing | Must | C1 and C4, D1 Section 5.1 and Algorithm 2, DL-03, I5 | C1 rejects an extra URL before the runner can create a record. |
| REQ-05 | Catalog and stored scope show fixture-only denial | Should | C3 catalog, D1 Section 5.2, C4, D1 Algorithm 2, AC-US04-02 | The catalog and saved scope both show that external navigation is refused. |
| REQ-06 | Report separates barrier, not observed, and the limitation | Must | C6, D2 Section 2.3, DL-06, I6, I16 | Only a probe-confirmed barrier enters the verified tier. Figure 1, EC-18. |
| REQ-07 | AI mode with no provider stores nothing | Should | C3, D1 Section 5.1, DL-02, I5, I12 | An unavailable AI planner returns HTTP 503 before C5 writes a run. |
| REQ-08 | Second task request receives HTTP 429 | Should | C1 process lock, D2 EC-08, DL-01 | The process lock rejects a second task with HTTP 429. Figure 1, EC-08. |
| REQ-09 | Model draft stays inactive; a wider profile is rejected | Should | C2, D2 Section 2.2, DR-03, I4, I18 | A model draft stays inactive until accepted. C2 rejects wider permissions. |
| REQ-10 | Saved report exports as JSON, HTML, or CSV | Could | C6 and C7, D2 Sections 2.3 and 2.4, DL-06 | C6 serializes the selected stored evidence in the requested format. |
| REQ-11 | No accounts, identity provider, or hosted multi-user service | Won't | D0 Section 6 exclusion, DR-08, DL-01 | One operator uses loopback. Multi-user accounts are outside the design. |
| REQ-12 | No public-URL task, real credentials, or payments | Won't | D0 Section 6 exclusion, DL-03, C4, D1 Algorithm 2 | The guard admits reviewed fixture paths and catalog sample values. |
| REQ-13 | No WCAG certification, real screen reader, or participant study | Won't | C2 and C6, D2 Sections 2.2 and 2.3, CON-01, AC-US03-03 | Reports state the limits of synthetic scanning and task outcomes. |
| NFR-01 | 20-second run clock, 15-second launch allowance, 3-second step timeout | Should | C3 `TaskLimits` and runner deadline, D1 Algorithm 1, CON-08 | Launch, individual actions and total execution have separate time budgets. |
| NFR-02 | Policy and Scope Guard before the browser; 1,024-byte body cap | Must | C2 I10, C4 I11, C1 body limit, D1 Section 5.1, CON-05 | C1 caps the body. The executor checks both gates before a browser action. |
| NFR-03 | Dashboard shows scan status or error text; 5-minute target is proposed | Could | C7, D2 Section 2.4, I1 | C7 displays status or an error. Human timing against five minutes remains open. |
| NFR-04 | Scan is saved when the optional summary is off or fails | Should | C1 and C8, D2 Sections 2.1 and 2.5, DR-07, I17 | The scan is saved even if its optional summary fails. Figure 1, EC-16. |
| CON-01 | Profiles approximate constraints and do not certify or replace a study | Inherited | C2, D2 Section 2.2, C6 limitations, D2 Section 2.3 | C2 names the simulated constraints. C6 includes the limitations in reports. |
| CON-02 | Separate labels for rule findings, barriers, and inconclusive results | Inherited | C6, D2 Section 2.3, DR-04 | Rule findings, confirmed barriers and inconclusive outcomes retain distinct labels. |
| CON-03 | Seven fixture tasks and synthetic sample text only | Inherited | C3 catalog and C4, D1 Algorithm 2, DL-03 | C3 resolves one of seven task IDs and uses its reviewed fixture. |
| CON-04 | Authorized-site scan check, separate from the task guard | Inherited | C8, D2 Section 2.5, DR-06, I8 | C8 checks the target before navigation. A later DNS change remains a gap. |
| CON-05 | Both gates allow an action before the browser | Inherited | C2 I10 and C4 I11, D1 Algorithms 1 and 2 | C3 evaluates the persona policy, then scope, before sending an action. |
| CON-06 | Local free stack, not a hosted service | Inherited | D1 Section 4, DL-01, DL-05 | SQLite and Chromium run locally. The optional provider can consume quota. |
| CON-07 | Deterministic default, 30-call cap, no silent planner switch | Inherited | C3, D1 Section 5.1, DL-02, I12 | C3 keeps the requested planner and caps AI calls. D1 Figure 2. |
| CON-08 | Catalog run clock of 20 seconds | Inherited | C3 `TaskLimits`, D1 Algorithm 1, NFR-01 | In v1.0.0 the catalog supplies a 20-second task deadline. |

# 5. Design rationale

DR-01 through DR-08 record the choices and tradeoffs for v1.0.0 and refer back to DL-01 through DL-06. During our submission check we aligned D0 ownership with the A08 task plan, corrected the description of report selection on I6 and specified the fields in D1's task-run response. Those corrections came from comparing our design documents with the released software.

**DR-01. Empty report selection stays split between the page and the API.** We keep the v1.0.0 behavior: C7 refuses an empty checkbox selection, and `POST /api/reports/generate` with `{}` returns HTTP 200 with completion unavailable. We accepted the tradeoff that a direct client can receive a report with no findings, because an empty selection supplies no evidence of a barrier. EC-02 and EC-03. US-03.

**DR-02. A persona on a scan is metadata.** We keep `governs_execution` false and we keep C8 from reading the profile. The alternative would be to run the C2 policy and the C4 guard on every generic scan. We accepted the tradeoff that a scan cannot answer US-02, because US-01 and US-02 are different questions and DL-03 keeps task execution on reviewed fixtures. AC-US01-02. I3 and I4.

**DR-03. Custom profiles activate immediately. Model drafts do not.** We store a user-configured narrowing as `active`, and we store model output as `draft` until accept. The alternative would be one review gate for both, or automatic activation of model output. We accepted the tradeoff that a custom profile can be used before anyone else looks at it, because the operator supplied the narrowing and the capability check still refuses a wider set, while model text stays untrusted until accept. EC-15 and EC-20. I4 and I18. DL-02 is the same refusal to trust an unrequested model result, applied here to profiles rather than to task outcomes.

**DR-04. Priority is a fixed tier.** We assign P1 through P4 and PU from barrier confirmation, impact, WCAG tags, and confirmed associations. The alternative would be to ask the model to order the findings. We accepted the tradeoff that the order cannot learn a new ranking, because US-03 requires a tool failure and an inconclusive result to stay out of the verified tier, and because DL-04 and DL-06 already keep the model off the outcome and off the report. EC-18. I6.

**DR-05. Deduplication does not merge engines.** We group on kind, engine, rule, page key, and a digest of the full target. The alternative would be one unique-violation count that collapses legacy and axe rows. We accepted the tradeoff that `total_issues` can list related problems twice, because a silent merge would look like a conformance total. The document sets `counts_represent_unique_violations` false. US-01 and US-03. SD-01, because the raw issues remain inside the scan document C6 reads.

**DR-06. The scan URL check is not the task guard.** We keep a public-address check with a DNS lookup on I8, and we keep Algorithm 2 on the fixture task path only. The alternative would be one guard for both pipelines. We accepted the tradeoff that a scan can still lose a DNS race, and that a task run cannot open the public page the scanner can open, because US-04 asks for a refusal rather than an action on an unapproved target. EC-10. AC-US01-03 and AC-US04-01. DL-03.

**DR-07. The optional model fails differently on each door.** We keep three calls. I12, if not ready before a task starts, writes nothing. I17, if it fails, still saves the scan and sets `ai_status`. I18, if it fails, stores no active profile. The alternative would be one rule that always discards the whole operation, or one rule that always saves a fallback result. We accepted the tradeoff that the operator must read the status field, because the scan evidence does not depend on the summary, while a task outcome and an active profile would. EC-15 and EC-16. DL-02.

**DR-08. No accounts, and loopback only as a start command.** We do not add an identity provider. The alternative is a login wall in front of C1. We accepted the tradeoff that any client who can open the port can call the API, because D0 and DL-01 limit the prototype to one local operator and the README binds `127.0.0.1`. The application will not refuse a different host by itself. C1 and C7. US-04 is enforced by the task scope, not by an account.
