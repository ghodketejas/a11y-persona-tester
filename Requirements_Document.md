# Requirements Document

**Synth A11y**

CS 5001 Senior Design Project I, University of Cincinnati

Tejas Ghodke and Sarvesh Pol, Computer Science

Requirements version 1.2, revised 11 December 2026. Software baseline: v1.0.0.

## 1. Version and change log

Technical Specification version 1.3 cites this version. Withdrawn requirements keep their identifiers.

**Project milestones.** The fall course targets were 28 September for user stories, 2 October for architecture (D0), 8 and 14 October for detailed design (D1 and D2), and 28 October for the team plan. These supplied the stories, design references and scope for the 30 October requirements assignment. The software release came on 29 November (v1.0.0, commit `022d6b7`).

**Table 1. Requirements document revisions.**

| Version | Date | Change | Author |
|---|---|---|---|
| 1.0 | 5 December 2026 | Initial issue. Identifiers REQ-01 through REQ-13, NFR-01 through NFR-04, and CON-01 through CON-08. | Tejas Ghodke and Sarvesh Pol |
| 1.1 | 7 December 2026 | Updated the A-06 cross-reference after the D0 I6 correction. Requirement IDs, thresholds and priorities are unchanged. | Synth A11y team |
| 1.2 | 11 December 2026 | Confirmed priorities, targets and release assumptions. Added the fall milestones and current test references. | Tejas Ghodke and Sarvesh Pol |

ChatGPT was used for planning and writing, and Cursor helped with coding.

## 2. Purpose and scope

We specify Synth A11y, a local prototype for one operator. The system goal, carried from Design D0, is: Give a local operator saved evidence of possible barriers on one authorized page, a separately verified outcome for one defined task under one constrained interaction profile, and a report that keeps verified barriers, inconclusive results, and tool failures distinct.

The operator uses the dashboard on the same machine as the application. There is no hosted service and no user account. The intended reader of a saved result is the accessibility QA engineer who ran the check, or a consultant or product manager who reads that record later.

Two flows stay separate. A generic scan checks one authorized public page, or one supported demo target, and can save a scan document. A persona task run executes one reviewed fixture task under one active profile and saves an outcome that a separate verifier sets. Naming a persona on a scan records metadata. It does not turn the scan into a task run, and it does not change the scan probes.

The profiles `keyboard`, `screen_reader`, and `low_vision` approximate selected interaction constraints. They do not operate a real screen reader, stand in for a person, or certify conformance. The verifier can confirm only the conditions the fixture and the profile let it read. A deterministic run does not call a model. If an optional provider fails, that failure stays a tool status.

In scope: one accepted scan and its saved document, persona metadata on a scan, one scoped task with independent verification, refusal of a task request that leaves the catalog, a single in-process run lock, local storage, a report that keeps result classes distinct, and local export of a saved report. Out of scope: production authentication, a multi-user host, task runs on an operator-supplied public URL, real credentials, payments, a participant study, and a conformance certificate. Design figures stay in [Design D0](Design_Diagrams/D0_High_Level_Design.md), [Design D1](Design_Diagrams/D1_Detailed_Design.md), and [Design D2](Design_Diagrams/D2_Detailed_Design.md). This document does not copy them.

## 3. Stakeholders and user goals

The map below is the Week 4 map in [User_Stories.md](User_Stories.md). We do not add an interview. UC-01 traces to US-02. UC-02 traces to US-04. Acceptance criteria AC-US01-01 through AC-US04-03 state observations. They are not a test log.

**Table 2. Stakeholders.**

| Role | Class | Goal | Stories |
|---|---|---|---|
| Accessibility QA engineer | Primary | Save evidence from an authorized page, and learn whether one defined task finishes under one constrained profile. | US-01, US-02 |
| Accessibility consultant | Secondary | Keep a verified task barrier, an inconclusive result, and a tool or planner failure apart. | US-03 |
| Product manager | Secondary | Order a backlog from that same separation. | US-03 |
| Site operator | Hidden | A task attempt stays on an approved target and is refused when it would leave that target. | US-04 |
| Person whose interaction needs a persona approximates | Hidden | A report stays a tool finding: not that person's experience, not a session with that person, and not a conformance certificate. | US-03, AC-US03-03 |

US-01. As an accessibility QA engineer, I want to save evidence of possible barriers from a page I am authorized to test, so that I have a record I can investigate before release.

US-02. As an accessibility QA engineer, I want to know whether one defined task can be finished under one constrained interaction profile, so that I have a verified outcome and the trace that supports it.

US-03. As an accessibility consultant, I want verified task barriers kept separate from inconclusive results and from tool failures, so that I have a basis for deciding which findings to remediate first.

US-04. As a site operator responsible for the systems a test may touch, I want a task attempt to stay on an approved target and to be refused when it would leave that target, so that I have a refusal instead of an action on a system I did not approve.

## 4. Glossary

Each term is defined once. The same words are used in the technical specification.

**Table 3. Glossary.**

| Term | Definition |
|---|---|
| Operator | The person at the local machine who starts a scan, a task run, or a report. In the stories, that person is the accessibility QA engineer. |
| Accessibility QA engineer | Primary role. Chooses the page, the task, and the profile, and reads the saved result. |
| Accessibility consultant | Secondary role. Reviews saved evidence and does not have to operate the run. |
| Product manager | Secondary role. Orders a backlog from the same saved evidence as the consultant. |
| Site operator | Hidden role. Responsible for the systems a test may touch, including a security reviewer for the site under test. |
| Person whose interaction needs a persona approximates | Hidden role. Uses a keyboard, a screen reader, magnification, or another means that a profile only approximates. |
| Scan | A generic check of one accepted page or demo target. The saved document is scan schema 2.0. It is not a task outcome. |
| Task run | Execution of one reviewed catalog task under one active profile. The saved document is task-run schema 1.1. |
| Persona policy | The rule that decides whether one proposed action fits the selected profile. A profile is not a person. |
| Scope | The approved fixture, paths, actions, keys, text, and budgets for one catalog task. |
| Scope Guard | The check that allows or refuses a task location or action against that scope before the browser acts. |
| Independent verification | The probe that sets `outcome.status` after the action loop. The planner does not set that status. |
| Barrier | A probe-confirmed task obstacle stored as `accessibility_barrier`, or a rule finding inside a scan. The report kind for the task case is `task_barrier`. |
| Not observed | Stored task status `not_observed`. The check did not confirm the fact. It is not a verified barrier and not a pass. |
| Planner error | Stored task status `planner_error` after a run has started and the optional planner fails. It is not a page barrier. A refusal before the run starts stores nothing. |
| Report | A schema 1.0 reading of stored scan and task-run identifiers. It does not launch a browser or call a model. |
| Evidence | Local PNG files and the fields that point at them. The API does not return an absolute filesystem path for a served image. |
| Omission | A named gap inside a report that was still built, such as a well-formed id that is not stored. |
| Schema version | The payload version inside a JSON document. Scan 2.0, task-run 1.1, report 1.0, and persona 1.0 are not URL versions and not this document's version. |

## 5. Functional requirements

Each row has one main obligation, a condition, and an observable result. The MoSCoW label is the priority in this version. Section 9 records the team’s decisions on those labels. The technical specification maps each requirement to the numbered cases in the test plan.

**Table 4. Functional requirements.**

| ID | Requirement (The system shall...) | MoSCoW | Source story | Verification method |
|---|---|---|---|---|
| REQ-01 | The system shall return HTTP 200 and store one scan document with `schema_version` 2.0 for an accepted target (`demo://inaccessible`, `demo://accessible`, or an authorized public http or https URL on port 80 or 443), and shall return HTTP 422 with no schema 2.0 document for a private or loopback target. | Must | US-01 (AC-US01-01, AC-US01-03) | Compare the HTTP status and whether schema 2.0 was stored. |
| REQ-02 | The system shall, when a scan names persona id `keyboard`, store that id with `persona_selection.governs_execution` false and shall leave the scan probe counts unchanged by that id. | Should | US-01 (AC-US01-02) | Compare one demo scan with that persona id and one without it. |
| REQ-03 | The system shall, for one reviewed catalog task and one active profile, with `planner_mode` `deterministic` and no extra field, return HTTP 200 and one task-run document with `schema_version` 1.1 whose `outcome.status` is set by the independent verifier. | Must | US-02 (AC-US02-01, AC-US02-02) | Read `outcome.status`, `reason_code`, and `barrier.probe_confirmed` on the accessible and inaccessible contact tasks. |
| REQ-04 | The system shall reject a task-run body that contains any field besides `task_id`, `persona_id`, and `planner_mode` with HTTP 422, and shall not insert a task-run row. | Must | US-04 (AC-US04-01) | Post a valid catalog pair plus an address and compare stored run ids. |
| REQ-05 | The system shall report catalog `mode` `offline_fixture` and `external_runs` `refused`, and shall show `network_egress` `denied` and `external_navigation` `denied` on every catalog task and on a stored task run. | Should | US-04 (AC-US04-02) | Read `GET /api/tasks` and the stored scope from a deterministic run. |
| REQ-06 | The system shall, from one stored `accessibility_barrier` run and one stored `not_observed` run, return HTTP 200 and a report with `schema_version` 1.0 that includes one `task_barrier` for the confirmed barrier, omits the `not_observed` run from findings, counts it under non-barrier outcomes, and includes the limitation `No WCAG certification, legal compliance score, or representative disabled-user claim.` | Must | US-03 (AC-US03-01, AC-US03-02, AC-US03-03) | Generate the report from those two run ids and read findings, outcomes, and limitations. |
| REQ-07 | The system shall, when `planner_mode` is `ai` and no provider is ready, return HTTP 503 with `detail.code` `AI_PLANNER_NOT_CONFIGURED` if the key is absent, include `No run was started`, and shall not switch to deterministic planning or insert a row. | Should | US-02 (AC-US02-03) | Post the request with no ready provider and compare the task-run list. |
| REQ-08 | The system shall, while one task run holds the process lock, reject a second `POST /api/task-runs` with HTTP 429 and detail `A task run is already in progress`, and shall not insert a row for that second request. | Should | US-04 (AC-US04-03) | Send the second request before the first response returns. |
| REQ-09 | The system shall store a model-generated persona as an inactive draft until the operator accepts it, and shall reject a profile whose capabilities are wider than its built-in base with HTTP 422 and no active profile. | Should | US-02 (DR-03) | Read review status on a stored draft, and submit a widening custom profile. Do not require a paid model call. |
| REQ-10 | The system shall export one saved report as JSON, HTML, or CSV on the local export route, and shall not open a browser or call a model for that export. | Could | US-03 (DL-06) | Request each format for one saved report id and read the HTTP status and media type. |
| REQ-11 | The system shall not authenticate an operator, provide an external identity provider, or run as a hosted multi-user service. | Won't | US-04 (DL-01, DR-08) | Inspect the route list and Design D0 Section 6 for this exclusion. |
| REQ-12 | The system shall not execute a persona task against an operator-supplied public URL, and shall not accept real credentials or payments. | Won't | US-04 (DL-03) | Confirm the task body has no URL field and the catalog refuses external runs. |
| REQ-13 | The system shall not perform WCAG certification, operate a real screen reader, or conduct a human participant study. | Won't | US-03 (AC-US03-03, CON-01) | Read the report limitation and the profile definitions. |

## 6. Non-functional requirements

Performance, security, usability, and reliability each have a row. A number that the design already enforces is stated as a limit. A number that has not been measured is stated as an acceptance target. The test environment for the numeric rows is one local operator machine, one application process, and local Chromium, unless a row says otherwise. These rows are not benchmark results.

**Table 5. Non-functional requirements.**

| ID | Requirement (The system shall...) | MoSCoW | Source story | Verification method |
|---|---|---|---|---|
| NFR-01 | The system shall apply a 20-second run clock on each catalog task, shall store `outcome.status` `timeout` when that clock stops the run, and shall bound the outer wait by that clock plus a 15-second launch allowance. Catalog tasks use a 3-second per-operation browser timeout, which cannot exceed the run clock. | Should | US-02 (CON-08) | Inspect the catalog limits and a run stopped by the clock. Environment: deterministic planner, one reviewed fixture. |
| NFR-02 | The system shall withhold every task browser action unless the active persona policy and Scope Guard both allow it, and shall reject a task-run body larger than 1,024 bytes with HTTP 413 and no new row. | Must | US-04 (CON-05) | Deny one proposal before the browser call, and post an oversized body. |
| NFR-03 | The system shall show the HTTP status and either the saved scan summary or the error text for one `demo://inaccessible` scan, without substituting a task outcome. The operator shall identify that result within 5 minutes, with AI off and Chromium available. This time is not a measured result. | Could | US-01 | Time a first-time operator locating the status and explaining the summary or error. |
| NFR-04 | The system shall still store a schema 2.0 scan when `use_ai` is false or when an optional summary fails, and shall set `ai_status` to `not_requested` when AI was not requested, or to a provider status that is not a page barrier when the summary fails. A summary call that is made uses a 25-second timeout. | Should | US-01 | Scan with AI off, and treat a failed summary as `ai_status` rather than a missing document. |

## 7. MoSCoW summary

Seventeen requirements carry a priority. Five are Must, which is under half. CON-01 through CON-08 are inherited limits in Section 8. They are not a fifth priority, and a safety limit is not demoted to satisfy the count. A Won't row is an exclusion for this release. It is not a failed Must.

**Must.** REQ-01, REQ-03, REQ-04, REQ-06, and NFR-02. This is the system goal plus the dual gate: a saved scan, a verified task outcome, a refusal that stores nothing, a report that keeps the result classes apart, and no task browser action that policy or scope denied.

**Should.** REQ-02, REQ-05, REQ-07, REQ-08, REQ-09, NFR-01, and NFR-04. Persona metadata, scope disclosure, the planner refusal, the single-run lock, inactive drafts, the run clock, and a scan that survives a summary failure.

**Could.** REQ-10 and NFR-03. Local file export, and the five-minute identification target.

**Won't.** REQ-11, REQ-12, and REQ-13. No accounts or hosted multi-user service. No persona task on an operator-supplied public URL, and no real credentials or payments. No WCAG certification, real screen-reader operation, or human participant study.

The labels match the rows in Tables 4 and 5. A later change is a new row in Table 1. Identifiers stay stable.

## 8. Inherited constraints

The Week 3 constraints essay has no constraint identifiers. CON-01 through CON-08 are assigned in this document and are not written back into the essay. Each statement is taken from that essay. The consequence is the design effect we use here. These limits are not a claim of legal compliance.

**Table 6. Inherited constraints.**

| ID | Constraint | Source | Consequence |
|---|---|---|---|
| CON-01 | Built-in profiles approximate interaction constraints and do not simulate people with disabilities. The prototype may study reviewed fixtures and may not replace a participant study or stand in for WCAG certification. | Constraints essay, Ethical | REQ-13 and the report limitation in REQ-06. A profile denial is not labeled as a person's failed experience. |
| CON-02 | A report keeps a heuristic rule finding, a verified task barrier, and an inconclusive result in separate labels. | Constraints essay, Ethical | REQ-06. C6 emits `task_barrier` only for a probe-confirmed barrier. `not_observed` and `planner_error` stay in outcome counts. |
| CON-03 | Persona task runs use synthetic sample text on reviewed fixtures. Task execution accepts only the seven reviewed fixture tasks and rejects a target outside that catalog before a browser action. | Constraints essay, Security | REQ-04 and REQ-12. The catalog ids are the seven tasks in the application catalog. |
| CON-04 | The generic scan is a separate workflow whose rule is to test only an authorized site. | Constraints essay, Security | REQ-01. The scan URL check is not the task Scope Guard. A DNS change after the check can still disagree with the browser. |
| CON-05 | Scope Guard and the persona policy must both accept a proposal before the browser acts. Scope Guard denies external navigation and text outside the approved list. | Constraints essay, Security | NFR-02. A denial does not reach the browser. |
| CON-06 | The prototype is local and uses free and open tools, including Python, FastAPI, Playwright, SQLite, and vendored axe-core 4.14.1. It is not a hosted service. | Constraints essay, Economic | REQ-11. One process, no identity provider, and no project license file in the repository. The axe-core notice is the dependency license, not a license for the project. |
| CON-07 | Deterministic planning is the default and needs no API key. An opt-in AI run is capped at 30 model calls and does not switch planners in silence. | Constraints essay, Economic | REQ-07. A missing provider stores nothing. After a run starts, a provider failure is `planner_error` or `timeout`, not a silent scripted plan. |
| CON-08 | Each catalog task run is capped at 20 seconds. | Constraints essay, Economic | NFR-01. The 20 seconds are the task run clock. The runner adds a 15-second launch allowance around that clock. A clock stop is stored as `timeout`. |

## 9. Assumptions and open questions

Table 7 records the assumptions in the initial issue. Table 8 records the team’s decisions on the three questions raised during design.

**Table 7. Assumptions.**

| ID | Assumption | Owner | Date |
|---|---|---|---|
| A-01 | One local process. The documented start binds 127.0.0.1. The application does not check that address and does not authenticate the caller. | Tejas Ghodke and Sarvesh Pol | 5 December 2026 |
| A-02 | The task catalog is the seven reviewed fixtures. The client sends a task id, not a URL, a scope, or a success rule. | Tejas Ghodke and Sarvesh Pol | 5 December 2026 |
| A-03 | NFR-01 and NFR-02 state limits the design enforces. They are not measured latency or security benchmarks. | Tejas Ghodke and Sarvesh Pol | 5 December 2026 |
| A-04 | SQLite associations are logical. No foreign key is declared. A saved report whose members no longer load returns HTTP 409 on read. | Tejas Ghodke and Sarvesh Pol | 5 December 2026 |
| A-05 | Deterministic planning does not call a model. A provider failure is not stored as `accessibility_barrier`. An injected test double is not a live model result. | Tejas Ghodke and Sarvesh Pol | 5 December 2026 |
| A-06 | `POST /api/reports/generate` with `{}` returns HTTP 200, completion unavailable, and no `task_barrier`. A missing well-formed id is an omission at HTTP 200. A rejected body is HTTP 422. A body over 65,536 bytes is HTTP 413. D0 I6 distinguishes all four cases. | Tejas Ghodke and Sarvesh Pol | 5 December 2026 |

**Table 8. Decisions on open questions.**

| ID | Decision | Owner | Decision date |
|---|---|---|---|
| OQ-01 | Retain the MoSCoW priorities in Tables 4 and 5 and the five-minute usability target in NFR-03. | Tejas Ghodke and Sarvesh Pol | 11 December 2026 |
| OQ-02 | A custom profile activates when saved. A model-generated draft requires explicit acceptance before activation. | Tejas Ghodke and Sarvesh Pol | 11 December 2026 |
| OQ-03 | Accept the documented DNS limitation for v1.0.0 under CON-04 and D2 decision DR-06. | Tejas Ghodke and Sarvesh Pol | 11 December 2026 |
