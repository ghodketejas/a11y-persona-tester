# User Stories and Use Cases

**Course:** CS 5001 Senior Design, University of Cincinnati, Fall 2026  
**Assignment:** Assignment 4, User Stories and Use Cases  
**Team:** Synth A11y  
**Members:** Tejas Ghodke, Computer Science; Sarvesh Pol, Computer Science  
**Project:** Synth A11y, an AI-driven synthetic user testing platform  
**Repository:** https://github.com/ghodketejas/a11y-persona-tester  
**Prepared:** 5 December 2026. Course milestone: 28 September 2026, 11:59 pm.

Synth A11y is a local prototype on loopback. It is a single-user tool, not a hosted service. A generic scan and a persona task run are separate flows. The built-in profiles `keyboard`, `screen_reader`, and `low_vision` approximate selected interaction constraints. They do not operate a real screen reader, stand in for a person with a disability, or certify WCAG conformance. Identifiers in this file stay stable for later design and test documents.

## Stakeholder map

### Accessibility QA engineer (primary)

This person runs an authorized check and reads the saved result, on a page the operator has allowed or on a reviewed local fixture. The goal is evidence of possible barriers, and a separate answer to whether one defined task finishes under one constrained profile. This person chooses the page, the task, and the profile. The risk is a record that mixes a rule list with a task outcome, or that treats a tool failure as a property of the page.

### Accessibility consultant (secondary)

This person reviews saved evidence and recommends what to fix first. The consultant does not have to operate the run. The goal is a separation among a verified task barrier, an inconclusive result, and a failure of the tool or the planner. The recommendation can change the remediation order. The risk is time spent repairing a page when the record shows that the check did not finish.

### Product manager (secondary)

This person orders a backlog from the same evidence and makes the release decision. The goal matches US-03: verified barriers before inconclusive results and tool failures. US-03 is the story for both secondary roles.

### Site operator (hidden)

This person is responsible for the systems a test may touch, including a security reviewer for the site under test. The operator may never open the prototype. The goal is that a task attempt stays on an approved target and stops when a request would leave that target. The operator can withhold permission to test a site. The risk is an automated action on a system the operator did not approve. Task runs and generic scans use different controls. The generic scan still has a gap between the address check and the browser's own lookup, and the prototype has no operating-system isolation. The prototype stays on loopback.

### Person whose interaction needs a persona approximates (hidden)

This person uses a keyboard, a screen reader, magnification, or another means that a profile only approximates. The goal is that a report stays a tool finding: not this person's experience, not a session with this person, and not a conformance certificate. A mislabeled result can speak for someone who was never present. No persona is an endorsement from this person. AC-US03-03 checks the report limitation that carries this need. US-03 is the related story.

## User stories

### US-01 (primary)

**Role:** Accessibility QA engineer

As an accessibility QA engineer, I want to save evidence of possible barriers from a page I am authorized to test, so that I have a record I can investigate before release.

### US-02 (primary)

**Role:** Accessibility QA engineer

As an accessibility QA engineer, I want to know whether one defined task can be finished under one constrained interaction profile, so that I have a verified outcome and the trace that supports it.

### US-03 (secondary)

**Role:** Accessibility consultant

As an accessibility consultant, I want verified task barriers kept separate from inconclusive results and from tool failures, so that I have a basis for deciding which findings to remediate first.

### US-04 (hidden)

**Role:** Site operator

As a site operator responsible for the systems a test may touch, I want a task attempt to stay on an approved target and to be refused when it would leave that target, so that I have a refusal instead of an action on a system I did not approve.

## Use cases

### UC-01. Evaluate one catalog task under a constrained profile

**Traces to:** US-02  
**Primary actor:** Accessibility QA engineer  
**Secondary actor:** Accessibility consultant, who later reads the stored outcome and does not operate the run

**Preconditions:**

1. The prototype is running on 127.0.0.1 and is not bound to a public network address.
2. The built-in profile `keyboard` is active.
3. The catalog contains `nav-contact-accessible` and `nav-contact-inaccessible`.
4. No task run is already in progress.
5. Deterministic planning is selected, so the run does not need an API key.

**Main success flow:**

1. The QA engineer requests one task run for `nav-contact-accessible` as `keyboard`, with deterministic planning, and sends no address, scope, or success rule.
2. The system binds those identifiers to the reviewed catalog task and the active keyboard profile, and opens one contained session on that task's approved fixture.
3. The QA engineer waits until the request finishes.
4. The system allows a proposed step only when the keyboard profile and the approved scope both allow it. A refused step does not reach the fixture page.
5. The system reads the page with a probe that is separate from the planner and checks the move from the home page to the contact page.
6. The system stores one task-run record and returns it: status `success`, reason code `SUCCESS_CONDITIONS_MET`, planner mode `deterministic`, and no planner-agent block.
7. The QA engineer requests that record by its run id.
8. The system returns the same outcome, with page id `home` before the run and page id `contact` after it.

**Alternate flow A1. Verified barrier on the paired fixture**

At step 1 the QA engineer requests `nav-contact-inaccessible` as `keyboard`. Steps 2 through 5 still apply. The probe does not confirm the page transition. The system stores status `accessibility_barrier`, reason code `BARRIER_CONFIRMED`, and barrier kind `control_not_keyboard_reachable`, with probe confirmation and at least one evidence sequence.

**Exception flow E1. AI planning requested when no provider is ready**

At step 1 the QA engineer sets the planner mode to `ai` while the server has no ready provider. The system responds with HTTP 503 and code `AI_PLANNER_NOT_CONFIGURED` when the key is absent. The message states that no run was started. The system does not open a browser session, does not switch the request to deterministic planning, and does not store a task-run record.

**Postcondition of the main flow:** One new task-run record exists, schema version 1.1, status `success`, observed page ids `home` then `contact`. A later read of that run id returns the same outcome. Screenshot files are outside this keyboard postcondition, because this profile does not permit screenshot capture.

**Postcondition of A1:** One record exists with status `accessibility_barrier`, a confirmed barrier of kind `control_not_keyboard_reachable`, and an empty planner-agent block.

**Postcondition of E1:** The task-run list is unchanged by this request.

### UC-02. Refuse a task request that leaves the approved target

**Traces to:** US-04  
**Primary actor:** Accessibility QA engineer, who submits the request  
**Secondary actor:** Site operator, whose approved-target limit the system enforces

**Preconditions:**

1. The prototype is running on 127.0.0.1.
2. The catalog is the reviewed offline task list.
3. The profile `keyboard` is active.

**Main success flow:**

1. The QA engineer requests the catalog.
2. The system reports mode `offline_fixture` and external runs `refused`. Each listed task shows network egress `denied` and external navigation `denied`.
3. The QA engineer requests `nav-contact-accessible` as `keyboard` with deterministic planning and sends no extra address or scope.
4. The system runs that approved fixture only and stores the record.
5. The QA engineer reads the stored task scope.
6. The system shows network egress `denied`, external navigation `denied`, and side effects `local_fixture_only`.

**Alternate flow A1. A second request arrives while a run is active**

At step 3 a second request is sent before the first request finishes. The system answers HTTP 429 with the detail `A task run is already in progress`. The first run continues on the same approved fixture. The second request does not add a record.

**Exception flow E1. The request tries to name an outside address**

At step 3 the body includes a valid catalog pair plus an address such as `https://example.com`, or a scope field that would allow network egress. The system answers HTTP 422, does not start a run, and does not add a task-run record.

**Postcondition of the main flow:** The stored task scope keeps network egress and external navigation denied, and side effects remain `local_fixture_only`.

**Postcondition of A1:** The first request still accounts for one run. The 429 response did not create a second run.

**Postcondition of E1:** The rejected body has no task-run record.

## Acceptance criteria

These criteria state the expected observation. This document does not record test execution.

### AC-US01-01

**Traces to:** US-01 main success

**Given** the local app on 127.0.0.1, and a scan request for `demo://inaccessible` with task target `Contact us` and AI left off,

**When** the tester submits that scan,

**Then** the response is HTTP 200 with schema version `2.0`, `summary.legacy_issue_count` 7, `summary.legacy_serious` 3, `summary.legacy_moderate` 3, `summary.legacy_minor` 1, `summary.total_issues` 14, `summary.axe_violations` 6, `keyboard.task_status` `reachable`, `keyboard.observed_focus_stops` 5, `reflow.horizontal_overflow` true, and `ai_status` `not_requested`. A following read of that scan id returns the same summary counts. `keyboard.task_status` `reachable` is the generic scan probe for the named target. The body is a scan report.

### AC-US01-02

**Traces to:** US-01

**Given** the same fixture and target as AC-US01-01, and the request also names persona id `keyboard`,

**When** the tester submits that scan,

**Then** `persona_selection.governs_execution` is false, `persona_selection.selected_persona_ids` is `keyboard`, and the summary counts remain legacy 7, total issues 14, and axe violations 6.

### AC-US01-03

**Traces to:** US-01 exception

**Given** the local app on 127.0.0.1,

**When** the tester submits a scan for `http://127.0.0.1`,

**Then** the response is HTTP 422, the detail text states that the target is private or blocked, and the body does not include schema version `2.0`. This is the generic-scan rejection. It leaves the gap between this check and a later address lookup, and it does not apply the task-run scope rules to the generic scanner.

### AC-US02-01

**Traces to:** US-02 and UC-01 main success

**Given** the preconditions of UC-01,

**When** the tester posts a task run whose body is only `task_id` `nav-contact-accessible`, `persona_id` `keyboard`, and `planner_mode` `deterministic`,

**Then** the response is HTTP 200, `schema_version` is `1.1`, `planner_mode` is `deterministic`, `agent` is null, `outcome.status` is `success`, `outcome.reason_code` is `SUCCESS_CONDITIONS_MET`, `outcome.barrier` is null, `outcome.observed.page_id_before` is `home`, and `outcome.observed.page_id_after` is `contact`. A following read of that run id returns the same outcome. The stored status is `success`, a different value from `timeout`.

### AC-US02-02

**Traces to:** US-02 and UC-01 alternate A1

**Given** the preconditions of UC-01,

**When** the tester posts a deterministic task run for `nav-contact-inaccessible` as `keyboard`,

**Then** the response is HTTP 200, `outcome.status` is `accessibility_barrier`, `outcome.reason_code` is `BARRIER_CONFIRMED`, `outcome.barrier.kind` is `control_not_keyboard_reachable`, `outcome.barrier.probe_confirmed` is true, and `outcome.barrier.evidence_sequences` contains at least one sequence number.

### AC-US02-03

**Traces to:** US-02 and UC-01 exception E1

**Given** a local server with no Gemini key and with AI planning left enabled,

**When** the tester posts `nav-contact-accessible`, `keyboard`, and `planner_mode` `ai`,

**Then** the response is HTTP 503, `detail.code` is `AI_PLANNER_NOT_CONFIGURED`, `detail.message` contains `No run was started`, and the task-run list does not gain a record from this request.

### AC-US03-01

**Traces to:** US-03

**Given** the local app and the built-in keyboard profile,

**When** the tester posts a deterministic task run for `info-hours-missing-information` as `keyboard`,

**Then** `outcome.status` is `not_observed`, `outcome.reason_code` is `FACT_NOT_PRESENT`, and `outcome.barrier` is null. The stored status is `not_observed`, a different value from `accessibility_barrier` and from `success`.

### AC-US03-02

**Traces to:** US-03

**Given** one stored deterministic keyboard run of `nav-contact-inaccessible` with status `accessibility_barrier`, and one stored deterministic keyboard run of `info-hours-missing-information` with status `not_observed`,

**When** the tester generates a results report from those two run ids and no scan ids,

**Then** the response is HTTP 200 with report schema version `1.0`. The findings include one item with kind `task_barrier`, rule id `control_not_keyboard_reachable`, and task id `nav-contact-inaccessible`. The priorities include `P1` for that barrier's group. No finding has task id `info-hours-missing-information`. The outcomes list both statuses. `selection.non_barrier_outcome_counts.not_observed` is 1. Report generation does not start a browser session for this request.

### AC-US03-03

**Traces to:** US-03 and the hidden map entry for a person whose needs a persona approximates

**Given** any results report generated by AC-US03-02,

**When** the tester reads the report limitations,

**Then** the limitations include this sentence: `No WCAG certification, legal compliance score, or representative disabled-user claim.`

### AC-US04-01

**Traces to:** US-04 and UC-02 exception E1

**Given** the local app, and a note of the run ids already stored,

**When** the tester posts a task-run body that contains `nav-contact-accessible`, `keyboard`, and an additional address `https://example.com`,

**Then** the response is HTTP 422, and the stored run ids are unchanged.

### AC-US04-02

**Traces to:** US-04 and UC-02 main success

**Given** the local app,

**When** the tester reads the task catalog, and then reads the stored record from AC-US02-01,

**Then** the catalog `mode` is `offline_fixture` and `external_runs` is `refused`. Each catalog task shows `scope.network_egress` `denied` and `scope.external_navigation` `denied`. The stored run shows `task.scope.network_egress` `denied`, `task.scope.external_navigation` `denied`, and `task.scope.side_effects` `local_fixture_only`.

### AC-US04-03

**Traces to:** US-04 and UC-02 alternate A1

**Given** a deterministic task run that is still in progress,

**When** the tester sends a second task-run request before the first response returns,

**Then** the second response is HTTP 429 with detail `A task run is already in progress`, and that second response does not add a run id.

## INVEST review

### US-01

**Independent:** A fixture scan demonstrates the story without a task run.  
**Negotiable:** Which rule sources appear in the saved record can change. The benefit is the saved investigation record.  
**Valuable:** The QA engineer can return to the counts and the keyboard probe after the session.  
**Estimable:** One authorized scan path and one private-address rejection.  
**Small:** One check of one page. Task completion is US-02.  
**Testable:** AC-US01-01, AC-US01-02, and AC-US01-03.  
**Dependency:** Permission to test a page is a human decision. The private-address rejection leaves the lookup gap on the generic scanner.

### US-02

**Independent:** The catalog task does not require a generic scan. It uses an active profile. The built-in keyboard profile supplies that.  
**Negotiable:** The example task can change if the replacement still has a verified outcome and a trace.  
**Valuable:** The outcome answers whether the task finished, which a rule list does not answer.  
**Estimable:** One catalog task, one profile, and one planner mode.  
**Small:** Live model studies, all seven fixtures, and all three profiles sit outside this story.  
**Testable:** AC-US02-01, AC-US02-02, and AC-US02-03.  
**Dependency:** The success condition comes from the reviewed catalog task. The story depends on that task. It does not depend on US-01.

### US-03

**Independent:** AC-US03-01 and AC-US03-02 use task records alone. The story depends on records US-02 produces.  
**Negotiable:** The label `P1` can change with another priority scale. The separation of `accessibility_barrier`, `not_observed`, and a missing run after HTTP 503 carries the benefit.  
**Valuable:** The consultant can assign remediation to a confirmed barrier and can leave an inconclusive result aside.  
**Estimable:** One report over two known runs.  
**Small:** The story interprets stored outcomes. It does not add a scan engine.  
**Testable:** AC-US03-01, AC-US03-02, and AC-US03-03.  
**Dependency:** US-03 follows US-02. Status `planner_error` is a stored result for an AI run whose planner stops after the run has started, and it is a different status from `accessibility_barrier`. AC-US02-03 is the refusal that stores nothing. This set does not add a separate criterion for producing `planner_error`.

### US-04

**Independent:** AC-US04-01 refuses a request that never completes a task. The story shares the catalog with US-02 and checks a closed scope or a refusal.  
**Negotiable:** The HTTP status numbers can change if the rejected request still stores nothing and the approved run still shows egress denied.  
**Valuable:** The operator gets a refusal, or a closed stored scope, on the task path.  
**Estimable:** A catalog read, one closed-scope record, one rejected extra field, and one overlapping request.  
**Small:** The story is the task-request boundary. It is not a hosting design and it is not an operating-system sandbox.  
**Testable:** AC-US04-01, AC-US04-02, and AC-US04-03.  
**Dependency:** Generic scans use the check in AC-US01-03. US-04 does not give the generic scanner the task runner's fixture containment. The prototype has no operating-system isolation around the browser.

### Set review

US-01 and US-02 are the primary QA engineer. US-03 is the secondary consultant, and it also covers the product manager. US-04 is the hidden site operator. The person approximated by a persona remains in the map, with AC-US03-03 as the check.

US-01 saves a rule-check record. US-02 records a verified task outcome. US-03 starts from task records. US-04 constrains the task request. Its result is a refusal or a closed scope, which is a different result from US-02's `success`.

UC-01 traces to US-02. UC-02 traces to US-04. Later design and test documents keep US-01 through US-04, UC-01, UC-02, and AC-US01-01 through AC-US04-03.
