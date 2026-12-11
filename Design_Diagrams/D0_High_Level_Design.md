---
title: "High-Level System Design (Design D0)"
author: "Tejas Ghodke and Sarvesh Pol"
---

**Synth A11y**

CS 5001 Senior Design, University of Cincinnati

Tejas Ghodke and Sarvesh Pol, Computer Science

# 1. Title, goal statement, and conventions

**Project title:** Synth A11y

**System goal:** Give a local operator saved evidence of possible barriers on one authorized page, a separately verified outcome for one defined task under one constrained interaction profile, and a report that keeps verified barriers, inconclusive results, and tool failures distinct.

That goal sentence is the one later design documents should repeat. Synth A11y is a local application for one operator. It runs on the same machine as the browser that shows the dashboard. It is not a hosted service, and it has no user accounts.

The operator can ask two different questions. A generic scan saves rule and probe evidence for one page the operator is allowed to test, or for a local demo fixture. A persona task run asks whether one reviewed fixture task can be finished under one active profile. A separate verifier decides that outcome. A report then reads what was already stored. It can export JSON, HTML, or CSV. The scan document uses schema 2.0. The task-run document uses schema 1.1. The report uses schema 1.0.

The built-in profiles are `keyboard`, `screen_reader`, and `low_vision`. They approximate selected interaction constraints. They do not operate a real screen reader, stand in for a person with a disability, or certify WCAG conformance. A persona name attached to a generic scan is metadata. It does not change how that scan runs.

This description matches the structure of the local prototype at software release v1.0.0. The diagrams use that structure as the baseline.

## Conventions and legend

Internal components are C1 through C8. They sit inside the system boundary. External parties and the local browser process use E numbers and sit outside that boundary. An arrow labeled I1 through I18 is an interface. The same identifier means the same connection in the block diagram, the interface tables, and the data-flow diagrams.

| Symbol | Meaning |
|---|---|
| Solid rectangle | Internal component we build and run inside the local application |
| Rounded rectangle | The operator, outside the system boundary |
| Double border | E3, a Chromium process on this machine. It is an execution dependency, not a remotely hosted service |
| Dashed border | An external party: E4, the page or fixture under test, or E2, the optional model service |
| Solid arrow | Required path for that operation |
| Dashed arrow | Optional path. It is used only when the operator turns that mode on |
| Arrowhead | Direction of the request. The response returns on the same interface |
| Two arrowheads | A read and a write, or a request and a response that both carry named data |

There is no E1 in this design. The prototype has no identity provider and no account system. Sign-in is outside the boundary we are specifying.

E2 does not connect to the browser, the scope guard, the verifier, or the store. The model may propose one action, summarize findings, or draft a persona. It does not open a page, declare success, or write a row.

A missing arrow is not a hidden path. The generic scanner does not call the scope guard. The task runner does not open an arbitrary public URL. The report builder does not launch a browser.

# 2. Block diagram

Figure 1 shows the eight internal components, the operator, and three outside dependencies. C8 is the generic scan path. C3 is the persona task path. C4 is consulted by C3 before a task action reaches the browser. C6 reads stored records and does not sit on either execution path.

![Figure 1. High-level block diagram. Internal components are solid rectangles. E3 is the local Chromium process. E2 and E4 are outside the application. Dashed arrows are optional.](D0_Block_Diagram.png){width=9.4in}

The editable figure source is `D0_render_diagrams.py`, which regenerates `D0_Block_Diagram.svg`.

# 3. Component responsibility table

Each component has one primary owner. Tejas Ghodke owns the Test Setup Portal (C1), Persona Task Runner (C3), Scope Guard (C4), and Accessibility Scanner (C8). Sarvesh Pol owns the Persona Library (C2), Results Store (C5), Findings Prioritizer (C6), and Report Dashboard (C7). These owners carry into the task plan. We both review interfaces I2, I9, I10, I11, I12, I13, I15, and I16.

| ID | Component | Responsibility | Stories | Primary owner |
|---|---|---|---|---|
| C1 | Test Setup Portal | Accepts a loopback request and dispatches it to the library, scanner, task runner, store, or report builder | US-01, US-02, US-03, US-04 | Tejas Ghodke |
| C2 | Persona Library | Holds built-in, custom, and accepted profiles and decides whether one proposed action fits the selected profile | US-02, US-01 | Sarvesh Pol |
| C3 | Persona Task Runner | Produces a verified outcome for one reviewed fixture task under one active persona | US-02, US-04 | Tejas Ghodke |
| C4 | Scope Guard | Allows or refuses a task location or action against the approved fixture scope before the browser acts | US-04, US-02 | Tejas Ghodke |
| C5 | Results Store | Persists scan documents, persona profiles, task-run records, and saved reports in local SQLite | US-01, US-02, US-03 | Sarvesh Pol |
| C6 | Findings Prioritizer | Builds a comparative report from stored scans and task runs | US-03 | Sarvesh Pol |
| C7 | Report Dashboard | Presents scan results, task-run results, and reports in the browser | US-01, US-03 | Sarvesh Pol |
| C8 | Accessibility Scanner | Checks one authorized page or one local demo fixture and returns a scan document | US-01 | Tejas Ghodke |

| ID | Incoming | Outgoing | What this component does not do |
|---|---|---|---|
| C1 | I2, I9 | I3, I4, I5, I6, I9, I17 | Does not probe the page, rank findings, or decide task success |
| C2 | I4, I10 | I18 | Does not authorize a fixture URL and does not drive the browser |
| C3 | I5 | I10, I11, I12, I13, I15 | Does not treat a planner claim as the outcome and does not scan an arbitrary public URL |
| C4 | I11 | Reply on I11 | Does not perform DNS lookups, open the network, or touch the browser |
| C5 | I9, I15, I16 | I9, I16 | Does not interpret findings or launch a check |
| C6 | I6, I16 | I16 | Does not launch Chromium or call the model |
| C7 | I1 | I2 | Does not keep the system of record |
| C8 | I3 | I7 | Does not run a persona-governed task. A persona id on a scan does not change the probes |

C4 supports US-02 because a successful task run is one the guard allowed. Its primary story is US-04, the refusal when a request would leave the approved target. C2 supports US-01 only as scan metadata (`governs_execution` false). The profile governs execution on US-02.

## Story traceability

| Story | Components that carry it | What the operator can observe |
|---|---|---|
| US-01 | C7, C1, C8, C5 | A saved scan document for an authorized page or `demo://inaccessible`, or HTTP 422 with no schema 2.0 document |
| US-02 | C7, C1, C2, C3, C5 | A schema 1.1 outcome for one catalog task and one active profile, with the verifier's status |
| US-03 | C7, C1, C6, C5 | A schema 1.0 report that keeps a verified task barrier apart from `not_observed` and from tool failure |
| US-04 | C1, C3, C4 | A refusal that stores nothing, or a stored task whose scope keeps network egress and external navigation denied |

UC-01 is the success and barrier behavior of US-02 on C3. UC-02 is the refusal and closed-scope behavior of US-04 on C4 and C1. Acceptance criteria AC-US01-01 through AC-US04-03 state expected observations for these paths. They are requirements for the behavior, not a test log in this document.

# 4. Interface specification table

Every arrow in Figure 1 has one row here. Protocols are the ones the local application actually uses: browser use of the page, HTTP JSON on loopback, an in-process Python call, SQLite, Playwright commands to local Chromium, or HTTPS JSON to the optional model. No interface in this table is a message broker.

| ID | From | To | Mechanism | When |
|---|---|---|---|---|
| I1 | Operator | C7 | Local use of the dashboard page | Every check or report the operator starts |
| I2 | C7 | C1 | HTTP JSON on 127.0.0.1 | Every API call. The response returns on I2 |
| I3 | C1 | C8 | In-process call | A scan request whose persona ids, if any, already resolved |
| I4 | C1 | C2 | In-process call | Persona lookup, custom profiles, and scan metadata |
| I5 | C1 | C3 | In-process call | A task-run request that passed the body check and the single-run lock |
| I6 | C1 | C6 | In-process call | A report or export request |
| I7 | C8 | E3 | Playwright commands | A scan that passed the URL or fixture check |
| I8 | E3 | E4 | HTTP(S) or in-memory demo HTML | The page load for that scan |
| I9 | C1 | C5 | SQLite read and write | Saving a scan and reading scans, runs, reports, and evidence metadata |
| I10 | C3 | C2 | In-process call | Every task proposal, after the step budget check and before scope |
| I11 | C3 | C4 | In-process call | Start-page load and every task proposal |
| I12 | C3 | E2 | HTTPS JSON | Only when planner mode is `ai` and a provider is ready |
| I13 | C3 | E3 | Playwright commands | Only an action that policy and scope both allowed |
| I14 | E3 | E4 | In-memory fixture document | The task page at `https://task-fixtures.invalid` |
| I15 | C3 | C5 | SQLite insert | Once, after a task run has started, including a failed run |
| I16 | C6 | C5 | SQLite read, and insert if asked | Every report reads. A write happens only when persist is true |
| I17 | C1 | E2 | HTTPS JSON | Only when a scan sets `use_ai` true |
| I18 | C2 | E2 | HTTPS JSON | Only when the operator asks for a persona draft |

| ID | Input | Output | Format and protocol | Errors and handling |
|---|---|---|---|---|
| I1 | Page choice, task target, AI-summary flag, and up to five persona ids. Or task id, persona id, and planner mode. Or report id lists and an export format | The rendered result or the error text from I2 | HTML form in the local page. Vanilla HTML, CSS, and JavaScript | The page shows the HTTP status and detail. It does not invent a task outcome |
| I2 | The JSON body for the route the dashboard called. Task-run bodies are at most 1024 bytes. Report bodies are at most 65,536 bytes | JSON document, a file download, or an HTTP error detail. Evidence files are `image/png` | HTTP on loopback. `POST /api/scans`, `POST /api/task-runs`, `GET /api/tasks`, `POST /api/reports` and `POST /api/reports/generate`, `POST /api/reports/export`, persona routes, and `POST /api/policy/evaluate` | 400 bad id, 404 missing record, 409 if a saved report no longer matches its members, 413 body too large, 422 validation, 429 run in progress, 503 planner unavailable. Error text does not include a local file path or an API key |
| I3 | `url` and `task_target` | Scan document schema 2.0, or a scan error | In-process `scan_site` | A rejected URL becomes HTTP 422 on I2 and does not write schema 2.0. A browser failure becomes a scan error. This call does not create a task-run row |
| I4 | Persona ids, a custom-profile body, or a policy evaluation | A profile, selection metadata, or a policy decision | In-process library and policy calls. Decision fields: `allowed`, `reason_code`, `message`, `action`, `persona_id` | Unknown scan persona: HTTP 422 before the scan. Missing profile: 404. Invalid custom profile: 422. A draft is not active until the operator accepts it |
| I5 | `task_id`, `persona_id`, and `planner_mode` (`deterministic` or `ai`). Nothing else | Task-run document schema 1.1, or a refusal | In-process `run_task` after the HTTP body is parsed | 404 unknown task or persona. 422 if the persona is not active, the mode is invalid, or the body has an extra field such as a URL. 429 if a run is in progress. 503 if `ai` was asked and the provider is not ready. Code `AI_PLANNER_NOT_CONFIGURED` when the key is absent. The message says no run was started. The runner does not switch to deterministic planning and does not write a row |
| I6 | `scan_ids` (at most 20), `task_run_ids` (at most 50), and `persist` | Report document schema 1.0 | In-process `build_results_report` | Dashboard with no selection: no request. API `{}`: HTTP 200, completion unavailable, no `task_barrier`. Missing valid ID: HTTP 200 with an omission. Rejected body: HTTP 422. Over 65,536 bytes: HTTP 413. At most 500 findings; no browser or model call |
| I7 | Navigation, axe injection, keyboard probe, reflow viewport, semantics snapshot, and screenshots | DOM and probe results, or a browser error | Playwright driving local Chromium. Page load waits up to 20 seconds for `domcontentloaded` | Browser timeout or failure becomes a scan error on I3. This boundary is not an operating-system sandbox |
| I8 | A public `http` or `https` URL on port 80 or 443, or `demo://inaccessible` or `demo://accessible` | The loaded page | Live HTTP(S), or fixture HTML served without a network fetch. Redirects are checked again | Private, loopback, and non-public hosts are rejected before launch. DNS lookup is capped at 6 seconds. The check can race a later DNS change. That gap remains on this path |
| I9 | Scan document to insert, or an id to read. List limits: scans 1 to 50, task runs 1 to 50, reports 1 to 30 | The stored JSON document, a summary list, or a PNG evidence file | SQLite tables `scans`, `task_runs`, `results_reports`, and `personas`. One JSON document column per row. Evidence bytes are files, not the SQL row | 404 if the id is missing. 400 if the id is not a safe token. The API does not echo an absolute path. Rows are not deleted by a list call. There is no automatic retention period |
| I10 | A revalidated action proposal: action name and only the parameters that action uses | Policy decision for that persona | In-process `evaluate_action`. This happens after the step budget check and before I11 | Deny codes include an unknown action, an action outside the profile, a draft that was not accepted, and a profile that is not usable. A denial does not reach E3. Fail closed |
| I11 | Start URL, or an action already allowed by I10. Also the step, time, and evidence counters | Guard decision: allowed or a `SCOPE_*` reason | In-process guard. It does not touch the browser, DNS, or the network | Deny on origin, path, action, key, text, viewport, or budget. Unknown input is denied. The start page is checked before `goto`. A budget stop ends the run as `step_limit` or `timeout` |
| I12 | Task goal, permitted actions, remaining budget, and observations already allowed by I10 and I11. No screenshots, credentials, or arbitrary page HTML | One proposed action, a stop, or a planner failure | HTTPS JSON to the configured model. At most 30 calls, 10 seconds each, 32,000 request bytes, and 256 output tokens | Provider error, invalid reply, or call timeout becomes `planner_error`, or `timeout` if the run clock expired. It is not stored as `accessibility_barrier`. No automatic fallback to the deterministic planner |
| I13 | One action that passed I10, I11, the evidence cap, and the implemented-action check | Browser effect and a new observation, or an execution error | Playwright in the task browser. Per-operation timeout defaults to at most 5 seconds | A refused proposal is not sent. `unsupported` actions are not performed. Browser failure becomes `execution_error`. This process boundary is not an OS sandbox |
| I14 | The approved fixture URL only. Origin `https://task-fixtures.invalid` | The in-memory fixture page. Requests that leave the approved paths are aborted | Fulfilled from memory inside the local browser. Network egress stays denied | A blocked fixture request fails the run closed as `scope_denied`. The task runner does not navigate to an operator-supplied public URL |
| I15 | The finished task-run document, schema 1.1 | One new `task_runs` row | SQLite insert. Existing run ids are not overwritten | A refusal on I5 never reaches I15. After a run starts, the row is written once, including `planner_error`, `timeout`, and `scope_denied` |
| I16 | Explicit scan ids and task-run ids | Stored documents in, and optionally a new `results_reports` row | SQLite read. Insert only when `persist` is true. Saved report at most 1,048,576 bytes | 422 if a document cannot be saved or the selection is invalid. 409 if a later read finds the membership changed. Imports are not accepted |
| I17 | Up to 25 finding ids, impacts, and titles from the scan document in memory | Short summary text, or a status | HTTPS JSON. Call timeout 25 seconds. No page HTML and no API key in the result | If the key is missing, status is `not_configured` and the scan is still saved. A provider failure sets an unavailable status and still saves the scan. `use_ai` false leaves `ai_status` as `not_requested` |
| I18 | A short generation request for a narrower profile. No evidence, HTML, or personal data | A draft profile, or a failure status | HTTPS JSON. Timeout 20 seconds. One repair attempt. Output is validated locally before it is stored | Not configured or unavailable: HTTP 503 and no active profile. Rejected output: HTTP 422. A draft stays inactive until the operator accepts it on I4 |

## Example payload

The following JSON is an illustrative task-run request on I2 and I5. It uses a catalog id and a built-in profile. It is not a copy of a stored run, and it contains no secret.

```json
{
  "task_id": "nav-contact-accessible",
  "persona_id": "keyboard",
  "planner_mode": "deterministic"
}
```

A matching success document, again as an illustration of field names and allowed values, includes:

```json
{
  "schema_version": "1.1",
  "planner_mode": "deterministic",
  "agent": null,
  "outcome": {
    "status": "success",
    "reason_code": "SUCCESS_CONDITIONS_MET",
    "barrier": null
  }
}
```

The same request shape with `"planner_mode": "ai"`, when no provider is ready, does not return that document. I2 then carries HTTP 503 and a detail object whose `code` is `AI_PLANNER_NOT_CONFIGURED`. The message says that no run was started.

A scan request on I2 is a different body. An illustration of that shape is `url` `demo://inaccessible`, `task_target` `Contact us`, `use_ai` false, and `persona_ids` containing `keyboard`. The stored scan, when the fixture is accepted, is schema 2.0. If a persona was named, `persona_selection.governs_execution` is false.

# 5. Data-flow diagrams

The product has no single end-to-end latency requirement. The limits that do exist are local budgets on each path. They are stated on the figures and summarized after them. Scan findings and verified task barriers stay different records. A direct write to SQLite is not itself the screen the operator reads. The operator sees the HTTP response rendered by C7.

## 5.1 Generic scan

The scan path is US-01. Persona ids are resolved first. A bad id stops the request before a browser starts. A public URL is checked before launch. A demo fixture skips that public-URL check. Probes then run in the local browser. The optional model, if requested, sees finding titles only, and the call returns to C1. C5 stores the document after that step. A summary failure does not drop the scan.

![Figure 2. Data flow for a generic scan. The optional model path is dashed and returns to C1.](D0_Data_Flow_Scan.png){width=9.4in}

## 5.2 Persona task run

The task path is US-02 and US-04. The body may contain only a task id, a persona id, and a planner mode. Planner selection finishes before any browser launch. If AI mode was requested and the provider is not ready, the flow stops with HTTP 503 and writes nothing. When a run starts, the start URL is scope-checked, then the page is loaded from the fixture. Each later proposal is budget-checked, then checked by C2, then checked by C4. Only an allowed, implemented action is sent to E3. The model, when it is used, sends its reply back to C3. It has no arrow to E3 or to the verifier. The verifier reads the page itself and sets the outcome. C5 then stores schema 1.1.

![Figure 3. Data flow for a persona task run. Policy and scope sit before the browser. The optional planner returns to C3.](D0_Data_Flow_Task.png){width=9.4in}

Stored task status values are `success`, `accessibility_barrier`, `not_observed`, `policy_denied`, `scope_denied`, `timeout`, `step_limit`, `execution_error`, `cancelled`, and `planner_error`. `planner_error` means the planner stopped. It is not a confirmed barrier. `not_observed` means the success condition was not shown. It is not a barrier either. A model stop claim is not one of these statuses by itself. The verifier chooses the status.

## 5.3 Comparative report

The report path is US-03. C6 reads the documents named in the request. It normalizes findings, deduplicates by identity, ranks groups, and builds comparisons. A verified task barrier is a finding of kind `task_barrier` and is ranked P1. An outcome of `not_observed` is counted with the outcomes and is not turned into that finding. Provider failures are not relabeled as barriers. Text from the model does not raise a priority. The report limitations include this sentence: No WCAG certification, legal compliance score, or representative disabled-user claim.

![Figure 4. Data flow for a comparative report. The builder reads the store and does not call the browser or the model.](D0_Data_Flow_Report.png){width=9.4in}

## Budgets

These are resource caps, not a claim about measured speed or throughput.

| Path | Budget |
|---|---|
| Generic scan | DNS check 6 seconds. Page load 20 seconds. At most 6 screenshots, 2,500,000 bytes each |
| Task run | Catalog tasks default to 20 seconds, with a ceiling of 210 seconds, plus 15 seconds to launch the browser. Each operation times out at most 5 seconds. One run at a time |
| Optional planner | 30 calls, 10 seconds each, 32,000 request bytes, 256 output tokens. No silent switch to the deterministic planner |
| Optional persona draft | 20 second provider timeout. Drafts stay inactive until accepted |
| Optional scan summary | 25 second provider timeout. The scan is kept if the summary fails |
| Report | No clock. At most 20 scan ids, 50 task-run ids, and 500 findings. Request body 65,536 bytes. Saved report and export at most 1,048,576 bytes |

SQLite's 10 second connection timeout is a lock wait inside the process. It is not a product timing requirement.

# 6. Architecture pattern and justification

We use three patterns together, in one local process.

The first is a local client-server application. C7 is the client, a browser page served by the same application. C1 is the server, a FastAPI process bound for loopback use. The page and the API exchange JSON on I2. We do not publish that API as a public host.

The second is a set of layered modules. The portal, the persona library, the scanner, the task runner, the scope guard, the store, and the report builder have separate jobs, and Section 3 says what each one refuses to do. C3 may call C2 and C4. C8 does not call C4. C6 may call C5 only to read, and to insert a report when asked. The layering is the rule that a higher layer does not skip a check that the table assigns to another component.

The third is a pipeline inside two of those modules. A scan runs the legacy checks, axe-core, the keyboard probe, the reflow check, and the semantics snapshot, then assembles one document. A task run repeats a short cycle: propose, check budget, check the persona, check the scope, act, observe. When the cycle ends, the verifier runs once. A report pipeline normalizes, deduplicates, ranks, and exports. The pipelines share the store. They do not share a browser session.

## Fit to the project

US-01 and US-02 are different questions, so they are different pipelines. Putting both inside C3 would hide the fact that a persona id on a scan does not govern the probes. US-04 is a refusal, so the guard sits on the task path before I13, and a bad task body fails on I5 before a browser exists. US-03 is a reading of stored rows, so C6 has no arrow to E3 or E2. Optional AI is three dashed arrows into E2, not the spine of the system. A deterministic task run never uses them.

The ethical limit on this project is the same separation. Profiles approximate keyboard use, screen-reader-oriented interaction, and low-vision needs. A report has to keep a heuristic finding, a verified task barrier, and an inconclusive result apart, and it has to say that the result is not a WCAG certificate and not a claim about a real person. The report limitations sentence in Section 5 is that check. A profile denial stays a denial. It is not stored as someone's failed experience.

## Team skills

Two computer science students can build and explain one Python process, a small HTTP API, a SQLite file, and a browser automation library. The modules match that skill set: each of us can read one component without operating a cluster. Splitting the same jobs across networked services would add deployment work that neither the course prototype nor our machines require.

## Performance and timing

Section 5 states the budgets. They bound a single operator's run. They do not promise a response time under concurrent load, because the task path holds one run at a time and answers a second request with HTTP 429. The default 20 second task clock, the 30 call planner cap, and the refusal to swap planners in silence are how we keep an opt-in model from running without a limit and without a record. The scan path has its own shorter network caps because it may open a public page. The report path has size caps and no clock because it does no I/O beyond SQLite and file export.

## Scalability

The intended scale is one operator and one local database. Report requests accept at most 20 scans and 50 task runs. The builder keeps at most 500 findings. Those caps match a prototype that studies a handful of fixture tasks and saved scans. They are a poor fit for many simultaneous operators, and we do not claim that fit. A second worker process would also break the in-memory run lock, which is another reason this design stays one process.

## Hardware and resource constraints

The application is meant to run on a student machine: a local Python process, a local Chromium process, and free libraries, including vendored axe-core 4.14.1. Deterministic runs need no API key. The model is optional and billed only when an operator turns it on, and even then the call caps in Section 5 apply. Evidence stays in the local SQLite file and in local PNG files. Task text is limited to approved sample strings on fixtures. That is the economic and privacy bound for this prototype: we do not host a service, and we do not send screenshots or credentials to the model.

The security bound is narrower than a production sandbox, and the design says so. On the task path, persona policy and the scope guard both have to allow an action before I13. The task browser loads fixture pages from memory and denies network egress. On the scan path, I8 uses a separate public-URL check. That check is not the task guard, and a DNS change between the check and Chromium's own lookup is still possible. Neither path is an operating-system isolation boundary.

## Rejected pattern

We rejected a distributed microservice layout. In that layout the portal, scanner, task runner, guard, store, and model adapter would be separate deployable services, with a broker or HTTP calls between them. The concrete cost for this project is a network deployment we do not have, extra failure modes between services, and a standing remote tier even for a deterministic run that should need no model. The in-process boundaries already give us separate responsibilities and a place to refuse a task before the browser starts. A service split would not make the fixture scope stronger than the in-process guard, and it would make the optional model look like a required dependency. We keep one local process and draw Chromium and the model outside it.

What we did not include, and do not draw as if it were running, is an identity provider, import of outside findings, and task runs against arbitrary public sites. The scanner can already load an authorized public page. The task runner cannot. That difference is the point of US-04.

# 7. Decision log

These decisions are the structural choices visible in release v1.0.0. Each one records the option we use, one option we did not use, and the consequence, including the limit we accepted.

## DL-01. One local process, not distributed services

**Selected choice:** C1 through C8 run in one local application. C7 talks to C1 over loopback HTTP. C5 is a SQLite file on the same machine.

**Alternative:** Separate services for the portal, the scanner, the task runner, the guard, and the store, as described in Section 6.

**Why this one:** US-01 and US-02 need a hard separation of pipelines, and US-04 needs the refusal to happen before a browser starts. Function calls give us that separation without a deployment we cannot host. The economic constraint is a local prototype built with free tools.

**Consequence:** We can trace a request across I2, I5, I10, and I11 in one process. We cannot scale out by adding machines, and the single-run lock is only as strong as that one process. A crash drops in-memory work that has not reached I15 or I9.

**Links:** C1, C5, C7. US-04.

## DL-02. Deterministic planning by default, with no silent AI fallback

**Selected choice:** `planner_mode` defaults to `deterministic`. AI mode is an explicit opt-in on I12. If the provider is not ready, I5 returns HTTP 503 and stores nothing. If the provider fails after a run has started, the outcome is `planner_error` or `timeout`, not a hidden deterministic plan.

**Alternative:** Require a model on every task run, or catch a provider error and continue with the deterministic planner without saying so.

**Why this one:** A deterministic run has to work with no API key, which is the economic limit. A silent fallback would also make a tool failure look like a page result, which US-03 forbids. The ethical limit is the same: a model failure must not be narrated as a person's experience.

**Consequence:** Catalog tasks have a predictable planner when the operator does not opt in. An AI run cannot quietly become a scripted run, so a provider outage stops the work instead of producing a different plan. Novel pages are not planned by the model unless the operator opts in, and even then only inside the fixture catalog.

**Links:** C3, E2, I5, I12. US-02, US-03.

## DL-03. Fixture-only task execution

**Selected choice:** Task runs accept a catalog id, not a URL. The seven reviewed fixtures are the only task targets. I14 stays on `https://task-fixtures.invalid`. Extra address fields are HTTP 422 on I5. Scope on a stored run keeps network egress and external navigation denied.

**Alternative:** Let the task runner open any URL the scanner is allowed to open.

**Why this one:** US-04 asks for a refusal instead of an action on a system the operator did not approve. The scanner's URL check is a different, weaker control, and we do not want the task path to inherit its DNS gap. Sample text on fixtures also keeps personal data and credentials out of the run.

**Consequence:** We can state a closed scope for every stored task. We cannot answer US-02 for an arbitrary production page. That question stays on the scan path, which reports possible barriers and does not claim the task was finished. Widening task runs later would be a new scope design, not a small configuration change.

**Links:** C3, C4, C8, I5, I14. US-02, US-04.

## DL-04. An independent verifier, not the planner's claim

**Selected choice:** After the action loop, a trusted probe reads the page and sets `outcome.status`. The model may return a stop on I12. That text is not the stored status. Scan persona metadata does not govern this decision either.

**Alternative:** Store the planner's stop reason, or the model's statement that the task succeeded, as the outcome.

**Why this one:** US-02 asks for a verified outcome and the trace that supports it. US-03 then depends on the difference between `accessibility_barrier`, `not_observed`, and a planner failure. Trusting the planner would collapse those differences whenever the model is confident and wrong.

**Consequence:** `success` and `accessibility_barrier` require the probe. A confident model reply cannot promote itself into a barrier or a pass. The limit is the probe: the verifier can confirm only the conditions the fixture and the profile let it read. It is not a human tester and not a real screen reader.

**Links:** C3, C6, I12. US-02, US-03.

## DL-05. Local SQLite documents, not a hosted database

**Selected choice:** One SQLite file with tables `scans`, `personas`, `task_runs`, and `results_reports`. Each row stores a JSON document. Schema versions are 2.0, persona 1.0, task-run 1.1, and report 1.0. Inserts do not overwrite an existing scan, run, or report id.

**Alternative:** A hosted database shared by several operators, with normalized tables for every finding field up front.

**Why this one:** The privacy and cost limits are local storage and no account system. A document row matches the way each pipeline already builds one report object. We do not need a network database to answer US-01 through US-03 for a single operator.

**Consequence:** C5 is simple to copy and to inspect, and C6 can reread the same bytes. We do not get multi-user locking, a managed backup, or an automatic retention period. Evidence PNGs live beside the database as files. Losing the machine loses the records. A hosted store would also pressure us toward accounts, which this design leaves out.

**Links:** C5, I9, I15, I16. US-01, US-02, US-03.

## DL-06. Reports read stored evidence and do not re-run checks

**Selected choice:** C6 builds a report from explicit stored ids. It does not launch E3 and does not call E2. Exports are JSON, HTML, or CSV from that document. Outside findings are not imported.

**Alternative:** Re-scan the page, or re-run the task, every time the operator asks for a report. Or accept an uploaded finding list as if it were verified.

**Why this one:** US-03 is a decision about records the operator already has. Re-running would mix a new page state into an old conclusion and could touch the network again. Importing outside claims would skip the verifier in DL-04.

**Consequence:** A report stays tied to the rows that were named, and generating it cannot create a new task-run id. The cost is staleness: if the page changed, the report does not notice. Refreshing the evidence means a new scan or a new task run, then a new report. Deduplication is by identity across engines. It does not merge two engines into one violation count.

**Links:** C6, C5, I6, I16. US-03.

The six decisions stay in force together. DL-03 without DL-04 would still let a model declare success on a fixture. DL-02 without DL-06 would let a report call the model while claiming to be a reading of stored evidence. Later design documents should keep these identifiers: DL-01 through DL-06, C1 through C8, E2 through E4, and I1 through I18.
