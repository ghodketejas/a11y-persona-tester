---
title: "Detailed System Design Part 1 (Design D1)"
author: "Tejas Ghodke and Sarvesh Pol"
---

**Synth A11y**

CS 5001 Senior Design, University of Cincinnati

Tejas Ghodke and Sarvesh Pol, Computer Science

# 1. Header, scope, and conventions

**Project title:** Synth A11y

**System goal:** Give a local operator saved evidence of possible barriers on one authorized page, a separately verified outcome for one defined task under one constrained interaction profile, and a report that keeps verified barriers, inconclusive results, and tool failures distinct.

This document details the persisted store (C5), the persona task runner (C3), and the scope guard (C4), and it defers portal dispatch, persona-library lifecycle, report ranking, the dashboard, and the generic scanner (C1, C2, C6, C7, and C8) to Design D2 except where a stored row or a task-run check is needed to specify C3, C4, or C5.

The high-level design is `D0_High_Level_Design.md` in this folder. Component, interface, and decision identifiers are the ones in that document: C1 through C8, I1 through I18, and DL-01 through DL-06. There is no E1. E2 is the optional model service, E3 is the local Chromium process, and E4 is the page or fixture under test. User stories US-01 through US-04, use cases UC-01 and UC-02, and acceptance criteria AC-US01-01 through AC-US04-03 are the requirements cited here. They come from `User_Stories.md`. This document does not invent a separate requirement numbering.

Design D0 and the task plan use the same component owners. Tejas Ghodke owns C1, C3, C4, and C8. Sarvesh Pol owns C2, C5, C6, and C7.

The description matches the local prototype at software release v1.0.0. A generic scan and a persona task run remain different operations. Profiles named `keyboard`, `screen_reader`, and `low_vision` approximate selected interaction constraints. They are not a real screen reader, a person with a disability, or a WCAG certificate. Assignment 3 discusses the same three limits: labeling of results, fixture-only task execution, and the cost of an optional model. D1 uses those limits as DL-02, DL-03, and DL-05 already state them.

## What D1 specifies and what D2 still specifies

| ID | Component | In this document | Left for D2 | Links |
|---|---|---|---|---|
| C1 | Test Setup Portal | Task-run HTTP checks that enter C3 | Scan, persona, and report dispatch | I2 task-run portion, I5. Other I2 routes, I3, I4, I6, I17 |
| C2 | Persona Library | The policy check a task step calls | Custom profiles, drafts, accept, and discard | I10. I4 and I18 |
| C3 | Persona Task Runner | The bounded run, from request through one stored outcome | Provider request body beyond the failure mapping | I5, I10, I11, I12, I13, I15. US-02, US-04, UC-01 |
| C4 | Scope Guard | Allow or deny for one fixture target or action | No further algorithm. Edge-case catalog is D2 | I11. US-04, UC-02 |
| C5 | Results Store | All four tables, keys, and lifecycle | No ranking behavior | I9, I15, I16 as storage. US-01, US-02, US-03 |
| C6 | Findings Prioritizer | The `results_reports` row C5 stores | Normalize, deduplicate, rank, and compare | I6 and I16, story US‑03 |
| C7 | Report Dashboard | None of the page behavior | How I1 renders statuses and errors | I1. US-01, US-03 |
| C8 | Accessibility Scanner | The `scans` row those probes become | The probe pipeline | I3, I7, I8. US-01 |

I9 covers portal access to C5, including scan storage and history reads. C3 writes the completed task run on I15. How a scan document is assembled stays with C8 in D2. I16 in this document is the insert and the size cap. How C6 chooses findings stays in D2. I12 in this document is only the failure mapping: if AI mode was requested and the provider is not ready, no row is written and the planner is not swapped; after a run has started, a provider failure becomes `planner_error` or `timeout`, not `accessibility_barrier`. The provider message format stays with D2.

On interface I6, the dashboard makes a request only after the operator selects a record. In v1.0.0, `POST /api/reports/generate` returns HTTP 200 for `{}` with completion unavailable. A valid ID that cannot be loaded returns HTTP 200 with an omission. An invalid request body returns HTTP 422. D2 covers the report builder.

## Conventions

| Mark | Meaning |
|---|---|
| Solid border on Figure 1 | A physical SQLite table |
| Dashed panel on Figure 1 | A logical association or a file that is not a table |
| `0..1`, `1`, `0..*` | How many of the thing at that end |
| `0..20` and `0..50` | Caps on ids stored inside one report document |
| PK | Primary key. SQLite builds the only index from it |
| required | The column is `NOT NULL` in the `CREATE TABLE` statement |
| `document` | One JSON text value, not a child table |
| schema 2.0, 1.1, 1.0 | Payload versions inside JSON. They are not URL versions |

An arrow in the task-run figure follows the numbered order. A refusal on the left writes nothing. A result on the right is stored once.

# 2. Data model, the D1 diagram

C5 is one local SQLite file. The connection is opened in `app/database.py` with a 10 second lock wait. The script creates four tables if they are missing. It never drops a table, never adds a `FOREIGN KEY`, and never creates a secondary index. Built-in profiles live in code, not in `personas`. Evidence PNG files live on disk, not in a row.

Figure 1 shows the physical columns and the logical cardinalities. The lower panel is not a fifth table.

![Figure 1. Physical SQLite tables and the logical associations that the schema does not enforce.](D1_Data_Model.png){width=9.2in}

The editable figure source is `D1_render_diagrams.py`, which regenerates `D1_Data_Model.svg`.

## Physical columns

`scans` is written after a generic scan. `id` is the scan id. `created_at` and `url` are required text. `issue_count` is a required integer set to the length of the `issues` list in the document. That length counts combined rows from more than one engine. It is not a count of unique violations. `document` is required text and holds scan schema 2.0, including issues, incomplete checks, engine status, evidence metadata, and `ai_status`.

`personas` holds custom and generated profiles. `id` is the primary key. `created_at`, `updated_at`, `provenance`, `status`, and `base_profile_id` are required text. `document` is required text and holds persona schema 1.0. The same provenance, status, and base profile are stored again inside that JSON. A built-in id is refused if a writer tries to persist it. An existing id is updated. A discard changes `status` to `discarded` and leaves the row. There is no delete statement.

`task_runs` holds one finished task run. `id`, `created_at`, `task_id`, `persona_id`, and `status` are required text. `status` is the verified outcome status, copied out so a list can show it without being the source of truth. `document` is required text. New rows use task-run schema 1.1. A schema 1.0 document still loads when it describes a deterministic run. The writer validates the JSON, refuses a document larger than 262,144 bytes, and inserts once. A later read that fails validation is treated as absent.

`results_reports` holds one saved report. `id` and `created_at` are required text. `document` is required text and must be report schema 1.0. The writer refuses a document larger than 1,048,576 bytes and inserts once. Scan ids and task-run ids are inside the JSON selection, up to 20 and 50. They are not columns and not foreign keys.

## Cardinality at both ends

Each `task_runs` row has exactly one `persona_id`. That id matches at most one `personas` row. It matches none when the id is a built-in profile. Each `personas` row is named by zero or more task runs. The snapshot inside the task-run document is a copy of the profile used for that run. Discarding a profile later does not rewrite the old document.

Each saved report names 0 to 20 scan ids and 0 to 50 task-run ids. Each scan, and each task run, may be named by zero or more reports. Nothing stops a report from naming an id that no longer loads. A later read that checks membership then fails instead of rebuilding the report.

A scan document may name 0 to 5 persona ids. That list is metadata. It does not change the scan probes and it does not require a `personas` row.

## Lifecycle and owners

| Table | Owner of the bytes | Create | Read | Update | Delete |
|---|---|---|---|---|---|
| `scans` | C5, after C8 returns a document to C1 on I9 | Insert | By id, or a bounded list | No | No API |
| `personas` | C5, for profiles C2 accepts | Insert | By id, hiding discarded rows unless asked | Replace on the same id | No. Discard keeps the row |
| `task_runs` | C5, one insert from C3 on I15 | Insert after a run starts | By id, or a bounded list | No | No API |
| `results_reports` | C5, one insert when C6 sets persist on I16 | Insert | By id, with a membership check | No | No API |

A refusal before `execute_task` never reaches I15. That covers an unknown id, a persona that is not active, a body with invalid or unexpected fields, a second run while one holds the lock, and AI mode when the provider is not ready. After a run starts, the insert happens once, including `scope_denied`, `timeout`, `planner_error`, and `execution_error`. There is no retention job. Rows and PNG files stay until someone removes the local file. A scan of an authorized page can store that page's URL and finding text. A task run stores synthetic sample text from the fixture catalog, not a customer record.

**Table of Structural Decisions**

| ID | Choice | Reason | Alternative and consequence | Evidence |
|---|---|---|---|---|
| SD-01 | One JSON `document` per row, plus a few list columns | Each pipeline already builds one payload. The column is the payload we store | Child tables would make field queries easier and would pretend the schema enforces structure it does not parse | `CREATE TABLE` in `app/database.py` |
| SD-02 | No foreign keys | A task run may name a built-in profile that has no row. Report membership is a list inside JSON | Declaring a foreign key to `personas.id` would reject every built-in run. Dangling ids remain possible. A bad task-run document is treated as missing. A saved report whose members no longer load is refused on read | DDL has no `REFERENCES`. Report read raises when membership does not resolve |
| SD-03 | No secondary index | Lists are small and capped. The primary key already supports a lookup by id | An index on `created_at` would make the newest-first list a range read. Without it, that list is not an indexed lookup. The cap is 50 task runs, 50 scans, or 30 reports | No `CREATE INDEX` in `app/database.py` |
| SD-04 | One SQLite file | DL-05. One operator, one process, no database server | PostgreSQL would add a server, accounts, and real foreign keys we do not run. We give up concurrent writers across processes | `sqlite3.connect` in `app/database.py`. Lock wait 10 seconds |
| SD-05 | Scans, task runs, and reports are insert-only. Personas upsert | A stored outcome should not be edited into a different outcome | Updating a scan in place would lose the previous document. Persona edits are allowed because a draft can become active. Old task runs keep their own snapshot | `INSERT` for the three result tables. `ON CONFLICT` only for `personas` |
| SD-06 | Schema version inside the JSON | Scan 2.0, task-run 1.1, and report 1.0 name different payloads. A URL prefix would not version the stored file | A table per version would split history. Readers branch on `schema_version`. Nothing migrates old JSON automatically. Task-run 1.0 still loads when it is deterministic | `app/tasks/models.py`, `app/scanner/report.py`, `app/reporting/contracts.py` |
| SD-07 | PNG evidence stays outside the row | Screenshots are large and local. The API does not echo an absolute path | A blob column would copy up to six files of 2,500,000 bytes into the database. The file can still be missing when the row exists. The detail route then returns 404 | `MAX_EVIDENCE_ITEMS` is 6. Evidence routes use a safe id |
| SD-08 | Duplicate list columns beside the JSON | A history list can show url, status, or persona id without treating that copy as the full record | If a writer ever disagreed with the document, the list could lie. Writers set the columns from the same object they serialize. The detail route returns the validated document | `save_scan`, `save_task_run_document` |

AC-US01-01 and AC-US02-01 require the stored scan or task outcome to be readable by ID. AC-US03-02 requires a report to distinguish a verified barrier from an inconclusive run. We can store a verified outcome, an inconclusive result, and a tool failure as different status values inside one document, which is the goal. We cannot ask SQLite to reject a report that names a missing scan. That check is in the reader, and only when a saved report is loaded with membership checking on. Privacy follows the same choice: the file is local, and there is no automatic deletion.

# 3. Core algorithms

Two computations are specified. Algorithm 1 is the bounded task run. If it is wrong, a planner can look like it executed an action, or a tool failure can be stored as a verified barrier. Algorithm 2 is the scope decision Algorithm 1 calls. If it is wrong, a task run can leave the fixture. The generic scan is neither algorithm.

## 3.1 Algorithm 1. Bounded task-run execution

**Purpose.** Produce one verified outcome for one catalog task and one active profile, then store it. Component C3. It calls C2 on I10 and C4 on I11 before I13. It writes C5 on I15. Stories US-02 and US-04. Use case UC-01. Criteria AC-US02-01, AC-US02-02, AC-US02-03, AC-US03-01, and AC-US04-03. Decisions DL-02, DL-03, and DL-04.

**Entry.** A body of at most 1,024 bytes with `task_id`, `persona_id`, and optional `planner_mode`. The default mode is `deterministic`. No URL, scope, or script is accepted.

**Exit.** Either an HTTP error and no new row, or one task-run document, schema 1.1, with `outcome.status` set to one of `success`, `accessibility_barrier`, `not_observed`, `policy_denied`, `scope_denied`, `timeout`, `step_limit`, `execution_error`, `cancelled`, or `planner_error`.

**Invariant.** The browser receives an action only after that action has passed the budget check, the persona policy, and the scope check, in that order. The planner's claim is not the stored status. AI mode does not fall back to the deterministic planner.

**Inputs, bounds, and dependencies.**

| Name | Meaning | Bound in v1.0.0 |
|---|---|---|
| C | Catalog size | 7 tasks. Lookup is by id |
| S | Steps one run may record | Catalog default 40. Model ceiling 60 |
| P | Approved paths on one task | At most 8 |
| A | Permitted action classes | At most 10 |
| E | Task clock | Catalog default 20 seconds. Ceiling 210. Plus 15 seconds to launch |
| Calls | Optional model calls | At most 30, 10 seconds each, 32,000 request bytes, 256 output tokens |
| Doc | Stored JSON | At most 262,144 bytes |
| Files | PNG evidence | At most 6, each at most 2,500,000 bytes |

External pieces are the in-memory catalog, the persona library, SQLite, local Chromium, and, only in AI mode, the configured model over HTTPS. Browser time, network time, and model time are not part of the local step count below.

**Steps.** Figure 2 is the same order.

1. If the body is larger than 1,024 bytes, return HTTP 413. Write nothing.
2. If a required ID is missing, a value is invalid or an unexpected field is present, return HTTP 422. Write nothing. An extra address is this case (AC-US04-01).
3. If a run already holds the process lock, return HTTP 429. Write nothing (AC-US04-03).
4. Look up the task and persona. An unknown task returns HTTP 404 (`TASK_NOT_FOUND`) and an unknown persona returns HTTP 404 (`PERSONA_NOT_FOUND`). An inactive persona or an unreviewed fixture returns HTTP 422. These refusals write no row.
5. Use the requested planner. An unavailable AI provider returns HTTP 503 with `AI_PLANNER_` plus its status. A missing key gives `AI_PLANNER_NOT_CONFIGURED`. The refusal starts no run, writes no row and keeps the requested mode (AC-US02-03). Invalid modes fail validation at step 2.
6. Authorize the start URL before loading the fixture. A refusal produces `scope_denied`. A load failure produces `execution_error`. If the goal is already satisfied on arrival, record `execution_error` with reason `PRECONDITION_ALREADY_SATISFIED`.
7. For each proposal, until the planner stops or a terminal status is set:
   - Revalidate the proposal. Invalid: record `invalid_proposal`. Do not call the browser.
   - If the run id or sequence does not match the next step, record `stale_proposal`. Do not call the browser.
   - Check the budget (Algorithm 2). If it is exhausted, record that and set `step_limit`, or `timeout` when the reason is the clock. Stop the loop.
   - Check the persona policy. A draft, an unknown action, or an action outside the profile is `denied_by_persona`. Do not call the browser. The planner may continue until a budget or its own stop.
   - Check the action against the approved scope. A denial is `denied_by_scope`. Do not call the browser.
   - If this would be a seventh screenshot, deny that screenshot. The run may continue.
   - If the action is not implemented, record `unsupported`. Do not call the browser.
   - Otherwise perform that one action, then check that the page location is still in scope. A location escape sets `scope_denied` and stops.
8. Run the verifier on the page and the trace. It does not trust a success claim.
   - If a terminal status is already set, keep it. `planner_error` stays a planner failure. `timeout` stays a timeout.
   - Else if every success condition holds on the probed page, store `success` with reason `SUCCESS_CONDITIONS_MET` and `barrier` null (AC-US02-01).
   - Else if a required step was blocked and the trace corroborates that block, store `policy_denied` or `scope_denied`. That is a restriction, not a site barrier.
   - Else if a barrier rule has positive probe evidence, store `accessibility_barrier` with reason `BARRIER_CONFIRMED` (AC-US02-02).
   - Else store `not_observed`. For the missing-hours fixture the retrieval planner returns no claimed answer, and this branch uses reason `FACT_NOT_PRESENT` (AC-US03-01). `barrier` stays null.
9. Insert one `task_runs` row and return the document. `evidence_links` on the HTTP response are URLs for PNG files the run was allowed to keep. They are not extra columns.

![Figure 2. Control flow for one persona task run. The left column writes nothing. The right column stores one row.](D1_Task_Run_Flow.png){width=9.2in}

The editable figure source is `D1_render_diagrams.py`, which regenerates `D1_Task_Run_Flow.svg`.

**Complexity.** Let S be the number of proposals the executor records. Under the current models S is at most 60, and catalog tasks use 40. Each proposal does a fixed set of membership tests over at most 10 actions, 4 keys, and 8 paths, so one proposal is O(1) under those caps. The verifier walks the trace once. Local decision work for one run is O(S). Typical catalog navigation finishes in a handful of Tab, Enter, and observe steps, still inside the same cap. Space on the local side is the trace, O(S), the JSON document up to 262,144 bytes, and at most six PNG files. Chromium time, page-load time, and model latency are outside this O(S). They are bounded by the clocks in the table, not by a measured rate.

**At 100 times the current size.** A limit of 100 times 40 steps is 4,000, and 100 times the ceiling is 6,000. `TaskLimits` rejects `max_total_steps` above 60, so that input never starts. The supported run stops at its cap and stores `step_limit` or `timeout`. If the ceiling were removed and S were 6,000, local checks would still grow linearly, and the 262,144 byte document cap could reject the insert. That is a hypothetical, not a supported scale. One hundred concurrent runs are not supported: the second request gets HTTP 429. One hundred times the catalog, 700 tasks, would not change the id lookup. Listing the catalog sorts the keys. It does not run 700 browsers. No timing at 100 times the load was measured for this document.

**Alternative.** The planner could call the browser and the policy check could run afterward. We do not do that. A denied click would already have happened, which breaks US-04 and DL-04. The cost of the current order is that a denial still counts as a step, and the catalog allows only four denied attempts before `step_limit`.

**Edges.** An empty body is HTTP 422 and writes nothing. A body with an extra URL is the same, even when the task id is valid. A second request during a run is HTTP 429 and writes nothing. AI mode without a ready provider is HTTP 503 and writes nothing. A provider failure after the run has started is stored as `planner_error`, or as `timeout` when the run clock is what expired. It is not relabeled `accessibility_barrier`. There is no automatic second planner. What this prevents is an arbitrary public URL on the task path, a model declaring success, and a silent planner swap. What it does not prevent is the separate scan-path DNS race, and it is not an operating-system sandbox.

## 3.2 Algorithm 2. Scope authorization of one target

**Purpose.** Decide whether one URL or one typed action is inside the approved fixture scope. Component C4. Interface I11. Story US-04 and use case UC-02. Criteria AC-US04-01 and AC-US04-02. Decision DL-03. Algorithm 1 calls this before `goto` and again before every browser action.

**Inputs.** For a request: HTTP method, resource type, main-frame flag, and a URL of at most 2,048 characters. For an action: an action name and only the parameters that action uses. The approved path tuple has length P, with P at most 8. Keys and sample strings on a catalog task are at most 4. The guard receives no browser handle, no DNS resolver, and no network client.

**Output.** `allowed`, a `SCOPE_*` reason code, and a short message. Unknown or ambiguous input is denied.

**Steps.**

1. A task target that is not a reviewed fixture id is denied with `SCOPE_EXTERNAL_RUN_REFUSED`. This is the check behind the HTTP 422 in Algorithm 1 step 4.
2. For a document load: deny unless the method is GET, the resource type is `document`, and the request is the main frame. Then canonicalize the URL. Deny on a bad URL, a different origin, a query string, or a path that is not in the approved tuple.
3. For a budget: deny when elapsed time, total steps, denied attempts, interactions, or observations have reached the task limits. Time maps to `timeout`. The other budget reasons map to `step_limit`.
4. For an action: deny an unknown action, an action outside `permitted_actions`, a key that is not allowed, text that is not one of the sample strings, or a viewport width outside the approved range. Zoom is denied.
5. Enter and Space are checked again against the focused control before the key is sent. A download, a new browsing context, a blocked input type, or a form with an action attribute is denied. Text is allowed only into a focused plain text or email field.

**Complexity.** Path membership walks a tuple of length P. Under the cap, P is at most 8, so one decision is O(1) for every catalog task. Stated with the variable, it is O(P) plus a fixed number of field comparisons. Extra space is O(1) beyond the inputs. One hundred times 8 paths is 800. The model rejects more than 8 paths, so that scope cannot be loaded. If the cap were relaxed, the same check would grow linearly with P. At P = 8 the difference does not matter, and no timing was measured.

**Alternative.** A general SSRF filter that resolves DNS would see a different class of attack, and it would do the network I/O this guard is written to avoid. We keep the exact fixture check on the task path. The consequence is deliberate: Algorithm 2 does not close a DNS rebinding race, because that race is on the generic scan path, which does not call C4. AC-US01-03 is that scan-path gap. It is not a pass from this algorithm.

# 4. Build-versus-reuse decisions

Custom code is the part that is specific to this prototype: which action may run, which fixture URL is legal, and which status the verifier is allowed to store. Browser automation, HTTP, JSON validation, SQLite, and the rule engine are reused so that work is not spent reimplementing them. Versions in the local column were read from installed package metadata on this machine. `requirements.txt` records ranges, not pins. The release workflow installs those ranges on Python 3.12. A clean install can resolve a different patch version inside the same range. Licenses are the `License` or `License-Expression` field of that metadata, or the vendored axe-core notice. This table is not a legal opinion, and the repository has no project `LICENSE` file.

| Component or function | Decision | Package | Version | License | Reason |
|---|---|---|---|---|---|
| C1 HTTP boundary | Reuse | FastAPI | `>=0.115,<1`; local 0.165.0 | MIT | Status codes and body validation. We do not write an HTTP server |
| C1 process | Reuse | Uvicorn | `>=0.30,<1`; local 0.55.0 | BSD-3-Clause | Runs the one local ASGI process |
| C2 policy, C3 run, C4 guard, verifier | Build | Application modules | v1.0.0 source | No project license file | These rules are the product. A library does not know our statuses |
| C3 and C8 browser control | Reuse | Playwright | `>=1.50,<2`; local 1.65.2 | Apache-2.0 | Drives local Chromium. The browser binary has its own license, not restated here |
| C5 storage | Reuse | Python `sqlite3` | Local Python 3.13 reports SQLite 3.45.3. CI is Python 3.12 | Public domain for SQLite. No separate license file in this repo | One file, as DL-05. The patch level can differ by interpreter |
| Request and record models | Reuse | Pydantic | `>=2,<3`; local 2.14.4 | MIT | Extra fields and bounds stay in a maintained validator |
| C7 pages | Build | HTML, CSS, and JavaScript in `app/static` | No package | No third-party UI package in that folder | One local page served by the same process |
| C8 rule checks | Reuse | axe-core, vendored | 4.14.1 | MPL-2.0 | Offline rules. A finding is not a WCAG certificate. C8's pipeline is still D2 |
| E2 optional adapter | Hybrid | `httpx` to Gemini. No Gemini SDK in `requirements.txt` | `httpx>=0.27,<1`; local 0.29.0 | `httpx` is BSD-3-Clause. The service has its own terms | Only when the operator turns AI on. Deterministic runs do not call it |
| Local settings file | Reuse | python-dotenv | `>=1.0,<2`; local 1.2.4 | BSD-3-Clause | Loads a local env file. The key is not copied into a result |

Sorting, date formatting, and authentication libraries are not in this table. The prototype does not authenticate an operator, and it does not implement its own sort or date parser for these paths. C8 is listed because the dependency is real. Its algorithm is not specified here.

# 5. API contract

The contracts below are the ones Algorithm 1 and the store need. Other D0 interfaces stay mapped so D2 can finish them without a second numbering scheme.

| D0 id | Kind | In this document | Deferred detail |
|---|---|---|---|
| I1 | Browser use of the dashboard | Not specified | C7 in D2 |
| I2 | HTTP on loopback | `POST /api/task-runs`, `GET /api/task-runs`, `GET /api/task-runs/{run_id}`, `GET /api/tasks` | Scan, persona, report, and policy routes |
| I5 | In-process `run_task` | Section 5.3 | None for the task path |
| I9 | SQLite | Portal reads of stored history. Scan table shape | Scan assembly |
| I10 | In-process `evaluate_action` | Called in Algorithm 1 before the browser | Library lifecycle |
| I11 | In-process guard | Algorithm 2 | None |
| I12 | HTTPS to the model | Failure mapping only | Request body |
| I13, I14 | Playwright and the fixture page | The boundary after both checks pass | Driver calls inside the actuator |
| I15 | SQLite insert | Section 5.3 | None |
| I3, I4, I6, I7, I8, I16 behavior, I17, I18 | Scan, library, report, model summary, persona draft | Stored shape only, where Section 2 has the table | Those components in D2 |

HTTP transport failure is a connection that never returns a status. It is not one of the codes below. A validation error is HTTP 422 or 413. An application outcome such as `not_observed` is HTTP 200 with a stored status. Those three are not interchangeable.

## 5.1 POST /api/task-runs

Caller: the dashboard, or any loopback client, on I2 into I5. Method and path: `POST /api/task-runs`. Body limit: 1,024 bytes. Content type: JSON.

| Field | Type | Required | Range and default |
|---|---|---|---|
| `task_id` | string | yes | `^[a-z0-9][a-z0-9_-]{0,63}$`. Must be one of the 7 catalog ids |
| `persona_id` | string | yes | `^[a-z0-9_-]{1,64}$`. Must be an active profile |
| `planner_mode` | string | no | `deterministic` or `ai`. Default `deterministic` |

Any other field is rejected. There is no default task and no default persona.

A completed run returns HTTP 200. Both POST and the detail GET return the following JSON fields. New runs use schema 1.1.

| Fields | JSON type | Meaning and units |
|---|---|---|
| `run_id`, `schema_version`, `app_version`, `mode`, `planner_mode` | Strings | Generated run ID, payload and application versions, offline fixture mode and chosen planner. |
| `created_at`, `finished_at`, `duration_ms` | Two strings and one integer | UTC timestamps in ISO 8601 format and elapsed time in milliseconds. |
| `task`, `persona`, `effective_scope`, `outcome`, `counts` | Objects | Task definition, persona snapshot, permitted scope, verified result and integer counters. The `elapsed_ms` counter is in milliseconds. |
| `agent` | Object or null | Planner diagnostics for an AI run. A deterministic run returns null. |
| `trace`, `evidence`, `evidence_links` | Arrays of objects | Ordered trace events, screenshot metadata with `size_bytes`, and links with two strings each (`evidence_id` and `url`). |
| `disclaimers` | Array of strings | Limitations that apply to the run. |

Within `outcome`, `status`, `reason_code` and `summary` are strings. `expected_criteria` is an array of strings and `conditions` is an array of objects. `restrictions` and `observed` are objects. `barrier` holds an object only for a verified accessibility barrier and is null for the other statuses.

| HTTP | Trigger | What is stored |
|---|---|---|
| 413 | Body larger than 1,024 bytes, declared or actual | Nothing. Detail is the text `Request body too large` |
| 422 | A required ID is missing, a value is invalid or a field is unexpected, or the persona is not active, or the fixture is refused | Nothing. A parse error uses `detail` as a list of `field` and `message`. A refusal uses `detail.code` and `detail.message` |
| 404 | Unknown `task_id` (`TASK_NOT_FOUND`) or unknown `persona_id` (`PERSONA_NOT_FOUND`) | Nothing |
| 429 | The process lock is already held | Nothing. Detail is the text `A task run is already in progress` |
| 503 | `planner_mode` is `ai` and the provider is not ready | Nothing. `detail.code` is `AI_PLANNER_` plus the status. A missing key uses `AI_PLANNER_NOT_CONFIGURED`. The message contains `No run was started`. The mode is not changed to `deterministic` |
| 200 | The run started and finished, including a failed outcome | One new row |

The checks run in that order: size, parse, lock, resolve, planner, then the browser. A 200 response can still carry `planner_error`, `scope_denied`, or `not_observed`. Those are stored outcomes, not HTTP errors. `test_ai_runs_api.py` asserts the 503 code and the words `No run was started`. `test_task_runs.py` asserts that a list item has summary fields and does not include `trace`.

## 5.2 Reads and the catalog

`GET /api/tasks` takes no body. It returns the catalog: `mode` is `offline_fixture`, `external_runs` is `refused`, and `schema_version` is `1.1`. The other top-level fields are `tasks` (array of objects), `implemented_actions`, `unsupported_actions` and `limitations` (arrays of strings), and `planner_modes` (object). Each task summary includes `task_id` and a scope whose `network_egress` and `external_navigation` are `denied` (AC-US04-02). Strategy values and expected facts are not in that public summary. This route does not start a run.

`GET /api/task-runs` takes optional `limit`, an integer, default 20, minimum 1, maximum 50. Output is `{"runs": [ ... ]}` where each item has `run_id`, `created_at`, `task_id`, `task_title`, `task_type`, `fixture_id`, `persona_id`, `status`, `duration_ms`, `action_count`, `planner_mode`, and `planner_provenance`. In each item, `duration_ms` is an integer in milliseconds, `action_count` is an integer step count, and the remaining fields are strings except that `planner_provenance` can also be null. An empty history returns `{"runs": []}` with HTTP 200. A limit outside 1..50 is HTTP 422 from framework query validation. That body is not the `field` and `message` list used for a task-run body.

`GET /api/task-runs/{run_id}` returns the same document shape as the create route when the id matches `^[a-zA-Z0-9_-]{1,64}$` and the stored JSON still validates. HTTP 400 when the id is not that token. HTTP 404 when the row is missing or the document fails validation. The response does not include a filesystem path.

## 5.3 In-process and storage operations

`run_task(task_id, persona_id, persist, planner_mode)` is I5. It returns a `TaskRunRecord` or raises `TaskRunRefused` with `status_code`, `code`, and `message`. The HTTP layer maps that exception. It does not invent a different code.

`TaskExecutor.execute(proposal)` is the step inside Algorithm 1. Input is one `ActionProposal` or an invalid object. Output is an `ExecutionResult` with `outcome`, `reason_code`, the persona decision, the scope decision, and an optional terminal status. `executed` is true only when both decisions allowed the action and the browser call returned.

`authorize_request` and `authorize_action` are I11. Input and output are Algorithm 2. A deny does not launch a browser by itself. The runner is what skips the call.

`save_task_run` on I15 inserts one validated record of up to 262,144 bytes. A larger record raises `TaskRunTooLarge`. Each run gets a new 32-character hexadecimal ID. The primary key rejects a duplicate insert.

I12, when AI mode is actually running, sends a bounded planning input and receives one proposed action, a stop, or a failure. It does not receive permission to call Playwright. Failures map as Algorithm 1 states. The JSON sent to the provider is a D2 contract.

## 5.4 Examples

These illustrative JSON examples follow the release models and the A04 acceptance criteria.

Request, the AC-US02-01 body:

```json
{
  "task_id": "nav-contact-accessible",
  "persona_id": "keyboard",
  "planner_mode": "deterministic"
}
```

Success excerpt for AC-US02-01. Section 5.1 lists all response fields.

```json
{
  "schema_version": "1.1",
  "app_version": "1.0.0",
  "mode": "offline_fixture",
  "planner_mode": "deterministic",
  "agent": null,
  "outcome": {
    "status": "success",
    "reason_code": "SUCCESS_CONDITIONS_MET",
    "barrier": null,
    "observed": {
      "page_id_before": "home",
      "page_id_after": "contact"
    }
  }
}
```

Error example, AC-US02-03, when no provider is ready. HTTP 503:

```json
{
  "detail": {
    "code": "AI_PLANNER_NOT_CONFIGURED",
    "message": "The AI planner is unavailable (MISSING_API_KEY). No run was started. Add GEMINI_API_KEY to synth-a11y/.env (never commit it) and restart the app. Optionally set AGENT_GEMINI_MODEL; AGENT_AI_DISABLED=1 turns the AI planner off."
  }
}
```

Error example, AC-US04-01. HTTP 422. The message text is the validator message for an unexpected field:

```json
{"detail": [{"field": "url", "message": "Extra inputs are not permitted"}]}
```

The request that produces that 422 is the success request plus `"url": "https://example.com"`. The stored run list does not gain a row.

**Versioning rule.** A breaking change is any change that removes or retypes a field, changes the meaning of an existing status or error code, or rejects a request that task-run schema 1.1, scan schema 2.0, or report schema 1.0 currently accepts, and that change is identified by a new `schema_version` rather than a silent edit of the current value.

The running application does not prefix routes with `/v1`, and it does not migrate stored JSON by itself. Task-run schema 1.0 remains readable when the record is deterministic. Report storage rejects a document whose `schema_version` is not `1.0`. Those are the compatibility behaviors that exist now. The sentence above is the rule for a later change, not a claim that a migration tool already runs.

# 6. Technology choices with justification

Each choice below is the one in v1.0.0. Skill statements use the team biographies and the fact that this prototype is the local application we are specifying. They are not a scored skills test. No throughput number in this section was measured for this document.

## Database

Our database coursework and the SQL work recorded in Tejas Ghodke's biography, including PostgreSQL and MySQL, and the database work recorded in Sarvesh Pol's biography, are enough to design one local file and to explain why it has no foreign keys. SQLite is public domain, and this repository does not add a separate SQLite license file. The local Python 3.13 interpreter reports SQLite 3.45.3. The release workflow uses Python 3.12, so the linked patch level can differ. The library is the Python standard module, with long use and no extra service to operate. Performance fits one operator: a lookup by primary key is indexed, and a newest-first list is capped at 50 rows and is not helped by a secondary index. Cost is zero for a database server, because there is no server. The alternative we passed over is PostgreSQL. It would give us enforced foreign keys and concurrent clients, and it would also require a server this prototype does not run (DL-05, SD-04).

## Backend

Tejas Ghodke's biography records FastAPI work on a prior internship, and both of us use Python. That is a fit for one process that already contains these routes, not a claim about a larger backend. FastAPI is MIT and Uvicorn is BSD-3-Clause in the local metadata, inside the ranges in `requirements.txt`. Both are widely used Python libraries with current maintenance. The process is asynchronous where the browser and an optional HTTP call need it, and the task path still serves one run at a time, so this is not a throughput design. Cost is the student machine. There is no framework fee. The alternative we passed over is Flask. It would also match the language we know. FastAPI is the implemented choice because the models and the status codes already sit on it. Moving would not make the scope guard stricter.

## Frontend

The dashboard is HTML, CSS, and JavaScript served by the same process. Tejas Ghodke's biography records JavaScript, and Sarvesh Pol's testing internship included web interfaces. The page we are specifying is the local dashboard, not a separate front-end product. There is no third-party UI package in `app/static`, so there is no extra UI license. Standard browser APIs have public HTML, CSS and JavaScript documentation. The page has no build step. A larger interface would need more structure. Performance is one local page. Nothing here was timed. Cost is zero beyond the browser the operator already has. The alternative we passed over is a React application, which Tejas Ghodke has used. It would add a toolchain and a second build for a page that only calls loopback JSON. C7 in D2 can revisit the page without adopting that toolchain now.

## Messaging and hardware

No message broker and no special hardware are in the prototype. The team skill that fits is running one Python process and one local browser, which is the deployment D0 already limits to a student machine. Playwright, the library that talks to Chromium, is Apache-2.0 in the local metadata. The Chromium binary is a separate program and its license is not restated here. The modules use ordinary Python calls. A process lock admits one task at a time. That is enough community and tooling for this scope, and it avoids a broker we would have to operate. Performance is one Chromium on the task path. A second task request gets HTTP 429 instead of a queued job. Cost is local CPU and disk, not a queue subscription. The alternative we passed over is a broker between the runner and the browser, which DL-01 rejects. The tradeoff is that a crash drops the in-memory lock, and a run row exists only if execution returned to the insert.

## Hosting and deployment

We can run the same Python and Chromium setup on the student machine we use for demonstrations. Uvicorn is BSD-3-Clause, and both Uvicorn and Playwright have public deployment or browser documentation we can use for support. The dashboard calls the server over loopback, SQLite stays on the same disk, and one task runs at a time. This serves our single-operator workload without a hosting fee. We passed over a public cloud host because it would move the database and screenshots off the operator's machine and add a deployment for us to maintain. Optional Gemini calls are subject to the provider's terms and quota.
