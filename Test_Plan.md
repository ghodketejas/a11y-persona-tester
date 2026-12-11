# Test and Validation Plan

**Synth A11y**

CS 5001 Senior Design Project I, University of Cincinnati

Tejas Ghodke and Sarvesh Pol, Computer Science

This plan covers release v1.0.0 (application commit `022d6b7`), Requirements Document v1.2 and Technical Specification v1.3. All 42 cases ran on December 8, 2026. Forty-one passed. TC-031 met the automated dashboard timing threshold. A timed observation by a human operator is outstanding.

## Scope

In scope are the local scan, the fixture task, the report, and the limits that keep those results apart. The components are C1 Test Setup Portal, C2 Persona Library, C3 Persona Task Runner, C4 Scope Guard, C5 Results Store, C6 Findings Prioritizer, C7 Report Dashboard, and C8 Accessibility Scanner.

**Table 1. In-scope checks.**

| Check | IDs | What we will observe |
|---|---|---|
| Accepted scan and saved document | REQ-01, C8, C5, C1 | HTTP 200 and scan schema 2.0 for `demo://inaccessible` or `demo://accessible`. HTTP 422 and no schema 2.0 row for a private or loopback target. |
| Persona metadata | REQ-02, C2, C1 | A selected persona id is stored with `governs_execution` false and does not change the scan probe counts or start a task run. |
| Verified task outcome | REQ-03, C3 | One catalog task and one active profile, deterministic planner, task-run schema 1.1, `outcome.status` set by the verifier. |
| Rejected task body | REQ-04, NFR-02, C1, C4 | An extra field is HTTP 422 and writes nothing. A body over 1,024 bytes is HTTP 413 and writes nothing. |
| Fixture scope | REQ-05, CON-03, CON-05, C3, C4 | Catalog mode `offline_fixture`, `external_runs` `refused`, and stored `network_egress` and `external_navigation` both `denied`. |
| Report classes | REQ-06, CON-02, C6 | One probe-confirmed barrier becomes one `task_barrier`. `not_observed` stays in the non-barrier counts. The certification limitation is present. |
| Fail closed | REQ-07, REQ-08, REQ-09, NFR-04, CON-07 | No provider, a second run, a wider profile, and a missing summary do not create a verified barrier or a silent planner switch. |
| Local export and store | REQ-10, C5, C7 | JSON, HTML, and CSV for one saved report. A record is still there after a restart on the same file. |

SQLite checks cover restart persistence and missing report membership (HTTP 409). Evidence is capped at six local PNGs, 2.5 MB each. The API omits absolute paths. Legacy and axe counts may overlap.

**Table 2. Out of scope.**

| IDs | Why it is out of this execution |
|---|---|
| REQ-11, CON-06 | We will not add accounts, an identity provider, or a hosted service. TC-034 checks that the exclusion is still true. |
| REQ-12, CON-03 | We will not run a persona task on an operator-supplied public URL, and we will not send real credentials or payments. TC-010, TC-015, and TC-035 check the refusal. |
| REQ-13, CON-01 | We will not certify WCAG, operate a screen reader, or run a participant study. A profile is an approximation. TC-017 and TC-036 check that the product says so. |
| CON-04 | The scan URL check is not the task Scope Guard. A DNS answer can still change after the check. TC-038 records that gap. It does not try to exploit it. The team accepted this limitation for v1.0.0 under OQ-03. |
| Live model and public sites | Deterministic mode and the offline fixtures are the baseline. A live Gemini call, a public task target, and a scan of a third-party site are not cases in this plan. |

The dashboard stops before sending an empty selection. The report API accepts `{}` with HTTP 200, unavailable completion and no verified barrier. A missing well-formed ID produces an omission at HTTP 200. An invalid body returns HTTP 422; an oversized body returns HTTP 413.

## Verification and Validation Strategy

Verification compares HTTP status, schema and stored fields with Requirements Document v1.2. Validation uses one operator, the inaccessible demo and NFR-03’s confirmed five-minute target. The automated trial took 1.881 seconds. Human identification time remains unmeasured.

The deterministic trial varies the catalog task and interaction profile, with one attempt per pair on a fresh database. Compare each verifier outcome to its fixture expectation. All 21 pairs must match. Use no model key, public page or previous records. Deterministic planning has no model seed.

**Table 3. Test pyramid for the cases in this plan.**

| Layer | Planned cases | Coverage focus |
|---|---|---|
| Unit | 5 | TC-015, TC-029, TC-030, TC-038, TC-039. Guard decision, timeout branch, 15-second launch allowance, DNS limitation note, 30-call default. |
| Integration | 33 | The remaining 33 cases. HTTP status, stored documents, refusals, and report fields on a temp database. |
| System | 3 | TC-031, TC-040, TC-041. Dashboard identification, restart, and a stale saved report. |
| Acceptance | 1 | TC-042. The 21-pair deterministic matrix against the fixture oracle. |

The release CI suite provides separate evidence. Each course case requires its own observed result.

## Measurable Success Criteria

These are design targets. Exact agreement across 21 pairs is the fixture evaluation criterion for TC-042. It adds no new A09 requirement.

**Table 4. Metrics.**

| Metric | Target threshold | Measurement method | Week 9 requirement ID |
|---|---|---|---|
| Accepted scan | HTTP 200, and the stored document has `schema_version` 2.0 | POST `demo://inaccessible` on the isolated server. Read the status and the saved document. | REQ-01 |
| Refused private target | HTTP 422, and the scan id list is unchanged | POST `http://127.0.0.1/` and compare ids. | REQ-01, CON-04 |
| Persona metadata | `governs_execution` is false, and `legacy_issue_count`, `total_issues`, and `axe_violations` match the scan with no persona id | Paired demo scans. Also confirm the task-run id list is unchanged. | REQ-02 |
| Verified task status | Schema 1.1. Accessible contact is `success` with no barrier. Inaccessible contact is `accessibility_barrier` with `probe_confirmed` true. Missing hours are `not_observed` with no barrier. | Three deterministic posts, keyboard profile. | REQ-03 |
| Fixture agreement | 21 of 21 deterministic pairs match the fixture design status. Zero mismatches. An empty denominator is not a pass. | Seven catalog tasks, profiles `keyboard`, `screen_reader`, and `low_vision`, one temp database, one trial each. | REQ-03 |
| Extra task field | HTTP 422, and the task-run id list is unchanged | POST a catalog pair plus a `url` field. | REQ-04, REQ-12 |
| Report separation | HTTP 200, schema 1.0, one `task_barrier` for the confirmed run, `not_observed` only under non-barrier counts, and the limitation sentence in REQ-06 | Generate from those two run ids. | REQ-06, CON-02, REQ-13, CON-01 |
| False elevation | Zero findings with kind `task_barrier` whose source run is not `accessibility_barrier` with `probe_confirmed` true | Build a report that includes a `policy_denied` run and a `not_observed` run. | REQ-06, NFR-02, CON-02 |
| Run clock | `max_elapsed_seconds` is 20, `per_operation_timeout_seconds` is 3, and 3 is not above 20. The outer wait adds 15 seconds. A clock stop is `timeout`, not a barrier. | Read the catalog limits and the runner allowance. | NFR-01, CON-08 |
| Dual gate and body cap | A denied action is not a verified barrier. A task body over 1,024 bytes is HTTP 413 and adds no row. | One narrowed profile run, and one oversized POST. | NFR-02, CON-05 |
| Dashboard identification | The operator names the scan status and either the saved summary or the error text within 5 minutes | One operator who can start the server. AI off. Chromium available. Start when `#scan` is visible. Stop when the status and the summary or error are visible and are not labeled as a task outcome. One timed operator trial. | NFR-03 |
| Scan kept when the summary is off or unavailable | Schema 2.0 is stored. `ai_status` is `not_requested` when `use_ai` is false, and `not_configured` when `use_ai` is true and no key is set. That status is not an issue count. | Two demo posts. No live model call. | NFR-04 |
| AI planner refusal | HTTP 503, `detail.code` `AI_PLANNER_NOT_CONFIGURED`, the message contains `No run was started`, and the run id list is unchanged | POST `planner_mode` `ai` with no key. | REQ-07, CON-07 |
| Single-run lock | HTTP 429, detail `A task run is already in progress`, and no row for that request | Hold the process lock, then POST once. | REQ-08 |
| Profile bounds | A wider custom profile is HTTP 422 and is not active. Generate with no key is HTTP 503 and `persona` is null. | Two posts. No live model call. | REQ-09 |
| Saved export | JSON, HTML, and CSV each return HTTP 200 with the media types in TC-026 | GET the saved-report export route. | REQ-10 |
| No accounts | Health returns HTTP 200 with no credential, and the route list has no login or identity-provider path | GET `/api/health` and `/openapi.json`. | REQ-11, CON-06 |
| Catalog disclosure | Mode `offline_fixture`, `external_runs` `refused`, both navigation flags `denied`, and exactly the seven task ids | GET `/api/tasks`, then read one stored run. | REQ-05, CON-03 |
| Call cap | The planner session default is 30 calls, and a missing provider does not store a deterministic row | Read the default, and use the TC-021 result. | CON-07 |
| Refusal reliability | Zero new rows on the HTTP 422, 413, 429, and 503 refusals in this table | Compare id lists before and after each refusal. | REQ-04, REQ-07, REQ-08, NFR-02 |

Time one deterministic catalog run and profile, or one demo target for a scan. NFR-01 measures the run clock.

## Test Cases

Use the isolated environment in Section 5 unless the case specifies a file or function check. Record scan and task-run IDs before and after each refusal.

**Table 5. Scan cases.**

| ID | Description | Steps | Expected Result | Status |
|---|---|---|---|---|
| TC-001 | Accepted demo scan stores schema 2.0. REQ-01. | 1. POST `/api/scans` with url `demo://inaccessible`, task_target `Contact us`, use_ai false, and persona_ids empty. 2. GET `/api/scans/{id}` with the returned id. | HTTP 200. `schema_version` is 2.0. `summary.legacy_issue_count` is 7, `total_issues` is 14, and `axe_violations` is 6. The GET returns the same id and url. | Run / Pass |
| TC-002 | Loopback scan is refused and stores nothing. REQ-01, CON-04. | 1. Record scan ids. 2. POST `/api/scans` with url `http://127.0.0.1/`, task_target empty, and use_ai false. | HTTP 422. The scan id list is unchanged. No new schema 2.0 document is stored. | Run / Pass |
| TC-003 | A non-catalog port is refused before DNS. REQ-01. | 1. Record scan ids. 2. POST `/api/scans` with url `http://example.com:8080/` and use_ai false. | HTTP 422. The scan id list is unchanged. The check fails on the port rule and does not require a completed public-page scan. | Run / Pass |
| TC-004 | A scan persona id does not govern probes. REQ-02, REQ-01. | 1. POST the TC-001 body with persona_ids `["keyboard"]`. 2. Compare the three summary counts with TC-001. | HTTP 200 and schema 2.0. `persona_selection.selected_persona_ids` is `["keyboard"]` and `governs_execution` is false. The three summary counts match TC-001. | Run / Pass |
| TC-005 | An unknown scan persona is rejected. REQ-02. | 1. Record scan ids. 2. POST `/api/scans` with url `demo://inaccessible` and persona_ids `["not_a_real_persona"]`. | HTTP 422. The scan id list is unchanged. | Run / Pass |
| TC-006 | Scan metadata does not create a task run. REQ-02. | 1. Record task-run ids. 2. Repeat the TC-004 post. 3. GET `/api/task-runs`. | The task-run id list is unchanged. The scan response is still schema 2.0, not task-run schema 1.1. | Run / Pass |

**Table 6. Task, scope, and profile cases.**

| ID | Description | Steps | Expected Result | Status |
|---|---|---|---|---|
| TC-007 | Deterministic accessible contact task. REQ-03. | 1. POST `/api/task-runs` with task_id `nav-contact-accessible`, persona_id `keyboard`, and planner_mode `deterministic`. | HTTP 200. `schema_version` is 1.1, `mode` is `offline_fixture`, `planner_mode` is `deterministic`, `outcome.status` is `success`, `outcome.reason_code` is `SUCCESS_CONDITIONS_MET`, and `outcome.barrier` is null. | Run / Pass |
| TC-008 | Inaccessible contact task is a confirmed barrier. REQ-03. | 1. POST `/api/task-runs` with task_id `nav-contact-inaccessible`, persona_id `keyboard`, and planner_mode `deterministic`. | HTTP 200. `outcome.status` is `accessibility_barrier`, `reason_code` is `BARRIER_CONFIRMED`, `barrier.probe_confirmed` is true, and `barrier.kind` is `control_not_keyboard_reachable`. | Run / Pass |
| TC-009 | Missing hours are inconclusive. REQ-03. | 1. POST `/api/task-runs` with task_id `info-hours-missing-information`, persona_id `keyboard`, and planner_mode `deterministic`. | HTTP 200. `outcome.status` is `not_observed`, `reason_code` is `FACT_NOT_PRESENT`, and `outcome.barrier` is null. | Run / Pass |
| TC-010 | An extra task URL is refused. REQ-04, REQ-12. | 1. Record task-run ids. 2. POST `/api/task-runs` with task_id `nav-contact-accessible`, persona_id `keyboard`, and url `https://example.com`. | HTTP 422. The task-run id list is unchanged. The host is not requested. | Run / Pass |
| TC-011 | A task body without a persona id is refused. REQ-04. | 1. Record task-run ids. 2. POST `/api/task-runs` with JSON `{"task_id":"nav-contact-accessible"}`. | HTTP 422. The task-run id list is unchanged. | Run / Pass |
| TC-012 | A malformed task body is refused. REQ-04. | 1. Record task-run ids. 2. POST `/api/task-runs` with content `{not json` and content type `application/json`. | HTTP 422. The task-run id list is unchanged. | Run / Pass |
| TC-013 | The catalog discloses fixture-only scope. REQ-05, CON-03. | 1. GET `/api/tasks`. 2. From the TC-007 record, read `task.scope.network_egress` and `external_navigation`. | `mode` is `offline_fixture` and `external_runs` is `refused`. The task ids are exactly `form-request-accessible`, `form-request-inaccessible`, `info-hours-accessible`, `info-hours-inaccessible`, `info-hours-missing-information`, `nav-contact-accessible`, and `nav-contact-inaccessible`. Both stored flags are `denied`. | Run / Pass |
| TC-014 | A removed key is a policy denial, not a barrier. NFR-02, CON-05. | 1. POST `/api/personas/custom` with base_profile_id `keyboard`, display_name `No keys`, and remove_actions `["key_press"]`. 2. POST `/api/task-runs` with that new id, task_id `nav-contact-accessible`, and planner_mode `deterministic`. | The custom profile returns HTTP 200 and `review_status` `active`. The run returns HTTP 200, `outcome.status` `policy_denied`, `reason_code` `REQUIRED_STEP_BLOCKED_BY_POLICY`, `outcome.barrier` null, and `counts.denied_attempts` at least 1. | Run / Pass |
| TC-015 | An external task target is denied before a browser. NFR-02, CON-05, REQ-12. | 1. From `synth-a11y`, with the temp database env, import `refuse_external_target` from `app.tasks.scope_guard`. 2. Call it with `https://example.com`. Do not start a browser. | `allowed` is false and `reason_code` is `SCOPE_EXTERNAL_RUN_REFUSED`. No browser process is started by this call. | Run / Pass |
| TC-016 | An oversized task body is refused. NFR-02. | 1. Record task-run ids. 2. POST `/api/task-runs` with a JSON object whose UTF-8 size is greater than 1,024 bytes, using the catalog ids plus a pad field. | HTTP 413 and detail `Request body too large`. The task-run id list is unchanged. | Run / Pass |
| TC-021 | AI mode with no provider stores nothing. REQ-07, CON-07. | 1. Confirm `GEMINI_API_KEY` is empty. 2. Record task-run ids. 3. POST `/api/task-runs` with task_id `nav-contact-accessible`, persona_id `keyboard`, and planner_mode `ai`. | HTTP 503. `detail.code` is `AI_PLANNER_NOT_CONFIGURED`. `detail.message` contains `No run was started`. The task-run id list is unchanged, so the planner did not switch to deterministic. | Run / Pass |
| TC-022 | A second task request is refused while one holds the lock. REQ-08. | 1. In a local Python process using the temp database, replace `app.main._task_run_lock` with an object whose `locked` method returns true. 2. POST the TC-007 body through the test client. 3. GET `/api/task-runs`. | HTTP 429 and detail `A task run is already in progress`. That request adds no task-run row. | Run / Pass |
| TC-023 | A wider custom profile is rejected. REQ-09. | 1. POST `/api/personas/custom` for base `keyboard` with display_name `Bad viewport`, viewport_width_min 320, and viewport_width_max 640. 2. GET `/api/personas/library`. | HTTP 422. No new active profile from this body appears in the library. | Run / Pass |
| TC-024 | Persona generation with no key stores nothing. REQ-09, CON-07. | 1. Confirm `GEMINI_API_KEY` is empty. 2. POST `/api/personas/generate` with base_profile_id `keyboard` and requirements `Prefer Tab and Enter only`. | HTTP 503. `detail.status` is `not_configured`, `detail.persona` is null, and no live model call is made. | Run / Pass |
| TC-025 | An unaccepted draft cannot run. REQ-09. | 1. Do not call a live model. 2. Store one draft through the library save used for generated drafts, with review_status `draft`, base `keyboard`, and the keyboard capabilities unchanged. 3. POST `/api/task-runs` with that id and `nav-contact-accessible`. 4. POST `/api/personas/{id}/accept`. | Before accept, the task response is HTTP 422 and `detail.code` is `PERSONA_NOT_ACTIVE`, and the run id list is unchanged. After accept, `review_status` is `active`. | Run / Pass |
| TC-035 | Credential and payment fields are not a task body. REQ-12, REQ-04. | 1. Record task-run ids. 2. POST `/api/task-runs` with the TC-007 ids plus password `not-used` and card `not-used`. | HTTP 422. The task-run id list is unchanged. The placeholder values are not secrets and are not sent anywhere. | Run / Pass |
| TC-042 | Deterministic matrix against the fixture oracle. REQ-03. | 1. On a fresh temp database, run all seven catalog tasks as `keyboard`, `screen_reader`, and `low_vision`, with planner_mode `deterministic`. 2. Compare each `outcome.status` with the catalog `fixture_design_expectation.status` for that task. | All 21 pairs match. Accessible tasks are `success`, inaccessible tasks are `accessibility_barrier`, and `info-hours-missing-information` is `not_observed`. Any mismatch fails that pair. This case does not use a live model. | Run / Pass |

**Table 7. Report, clock, dashboard, and exclusion cases.**

| ID | Description | Steps | Expected Result | Status |
|---|---|---|---|---|
| TC-017 | A report separates a barrier, a not-observed run, and the limitation. REQ-06, REQ-13, CON-01, CON-02. | 1. Use the run ids from TC-008 and TC-009. 2. POST `/api/reports/generate` with those two task_run_ids and no scan ids. | HTTP 200 and `schema_version` 1.0. Findings contain one `task_barrier` whose source is the TC-008 run. `selection.non_barrier_outcome_counts.not_observed` is 1. `limitations` includes `No WCAG certification, legal compliance score, or representative disabled-user claim.` | Run / Pass |
| TC-018 | An empty report object is not a barrier. REQ-06. | 1. POST `/api/reports/generate` with JSON `{}`. | HTTP 200. `metrics.completion.available` is false. Findings contain no `task_barrier`. | Run / Pass |
| TC-019 | A missing well-formed id is an omission. REQ-06. | 1. POST `/api/reports/generate` with scan_ids `["missingid01234567890123456789012"]` and task_run_ids empty. | HTTP 200. `selection.omissions` contains that id with kind `scan` and reason `missing_or_unreadable`. | Run / Pass |
| TC-020 | A rejected report body is HTTP 422. REQ-06. | 1. POST `/api/reports/generate` with JSON `{"scan_ids":[],"note":"extra"}`. 2. POST again with scan_ids `["fixture/sample"]`. | Both responses are HTTP 422. Neither request is a file read. The second id fails the id pattern. | Run / Pass |
| TC-026 | A saved report exports as JSON, HTML, and CSV. REQ-10. | 1. POST `/api/reports` with one stored scan or run id and persist true. 2. GET `/api/reports/{id}/export` for format json, html, and csv. | Each response is HTTP 200. Media types are `application/json; charset=utf-8`, `text/html; charset=utf-8`, and `text/csv; charset=utf-8`. Filenames are `synth-a11y-report.json`, `synth-a11y-report.html`, and `synth-a11y-report.csv`. The export does not call a model. | Run / Pass |
| TC-027 | An unknown export format is refused. REQ-10. | 1. GET `/api/reports/{id}/export?format=xml` for the TC-026 id. | HTTP 422 and detail `format must be json, html or csv`. | Run / Pass |
| TC-028 | Catalog limits match the run clock. NFR-01, CON-08. | 1. GET `/api/tasks` and read limits for `nav-contact-accessible`. | `max_elapsed_seconds` is 20 and `per_operation_timeout_seconds` is 3. The step timeout is not greater than the run clock. | Run / Pass |
| TC-029 | A clock stop is timeout, not a barrier. NFR-01. | 1. Read `_drive_with_deadline` in `app/tasks/runner.py`. 2. Confirm the timeout branch. | `asyncio.TimeoutError` is stored as status `timeout` with reason `RUN_TIMEOUT`. That branch does not set `accessibility_barrier`. | Run / Pass |
| TC-030 | The outer wait adds the launch allowance. NFR-01. | 1. In `app/tasks/runner.py`, read `LAUNCH_ALLOWANCE_SECONDS` and the timeout passed to the outer wait. | The allowance is 15 seconds. The outer wait is `max_elapsed_seconds` plus that allowance. | Run / Pass |
| TC-031 | One operator can identify a demo scan within 5 minutes. NFR-03. | 1. Open `http://127.0.0.1:8000/#scan` with AI off and Chromium available. 2. Start the clock when that view is visible. 3. Submit the scan. The URL field already shows `demo://inaccessible`. 4. Stop the clock when the status and either the saved summary or the error text are visible. | Elapsed time is 5 minutes or less. The text is a scan result, not a task-run outcome. One operator, one trial. Human identification and automated page timing are recorded separately. | Run / Partial |
| TC-032 | A scan with AI off still stores schema 2.0. NFR-04. | 1. POST `/api/scans` with url `demo://inaccessible`, use_ai false. | HTTP 200, `schema_version` 2.0, `ai_status` `not_requested`, and `ai_summary` null. | Run / Pass |
| TC-033 | A requested summary with no key still stores the scan. NFR-04. | 1. Confirm `GEMINI_API_KEY` is empty. 2. POST `/api/scans` with url `demo://inaccessible`, task_target `Contact us`, and use_ai true. | HTTP 200, schema 2.0, a stored id, `ai_status` `not_configured`, and `ai_summary` null. `legacy_issue_count` is still 7. The status is not an issue count. No live model call. | Run / Pass |
| TC-034 | The process has no account route. REQ-11, CON-06. | 1. GET `/api/health` with no Authorization header. 2. GET `/openapi.json` and inspect the paths. | Health is HTTP 200, `version` is `1.0.0`, and `task_runner.mode` is `offline_fixture`. Paths do not include a login, signup, token, or identity-provider route. | Run / Pass |
| TC-036 | The screen-reader profile is not a screen reader. REQ-13, CON-01. | 1. GET `/api/health` and read `persona_policy.enforcement`. 2. GET `/api/tasks` and read `limitations`. | The enforcement text says a generic scan is not a persona-constrained task run. The limitations say the profiles are approximations, not a screen reader and not WCAG certification. | Run / Pass |
| TC-037 | A policy denial is not raised to a verified barrier. REQ-06, NFR-02, CON-02. | 1. POST `/api/reports/generate` with the TC-014 run id and the TC-009 run id. | Findings contain no `task_barrier` for the policy-denied run. The `not_observed` run stays in the non-barrier counts. | Run / Pass |
| TC-038 | The scan DNS gap stays documented. CON-04. | 1. Read `validate_public_url` in `app/scanner/browser.py`. 2. Do not stage a DNS rebinding demonstration. | The function still says DNS can change between this check and Chromium's lookup. Task runs do not use this function. The gap is not treated as closed. | Run / Pass |
| TC-039 | The planner call cap defaults to 30. CON-07. | 1. Read the planning session default in `app/agent/session.py`. 2. Use the TC-021 record for the missing-provider path. | `max_calls` defaults to 30. A missing provider does not store a deterministic run. | Run / Pass |
| TC-040 | A scan survives a restart on the same file. REQ-01. | 1. Store the TC-001 scan and stop the server. 2. Start it again with the same `DATABASE_PATH` and `EVIDENCE_DIR`. 3. GET `/api/scans/{id}`. | HTTP 200, the same url, and `schema_version` 2.0. | Run / Pass |
| TC-041 | A removed task row makes a saved report stale and does not cascade. REQ-01, REQ-06. | 1. Persist a report that includes one task-run id. 2. Stop the server and delete only that `task_runs` row in the temp file. 3. Start the server. 4. GET the report and the run. 5. GET a scan stored in the same file. | The report is HTTP 409. The run is HTTP 404. The scan is still HTTP 200. The schema has no foreign key that deletes the scan. | Run / Pass |

In-process cancellation records `cancelled` and `RUN_CANCELLED`. There is no HTTP cancel route. Only a probe-confirmed barrier can produce a `task_barrier`.

### December 8 execution record

The December 8 run matched release `022d6b7` in checkout `0ad1f12`. Session `synth-course-a10-6aag5dmj` used temporary SQLite stores, offline Chromium and disabled provider credentials. A separate fresh store isolated the 21-pair matrix.

All 21 pairs matched the fixture expectations. The inaccessible scan returned seven legacy findings, 14 combined rows and six axe violations. Reporting separated barriers from inconclusive outcomes. Empty selection, three exports, restart persistence and stale membership (HTTP 409) matched expectations.

TC-031 identified the completed scan status and summary through Playwright in 1.881 seconds with AI off. A timed first-time operator trial remains for spring. The individual observations are preserved in the execution record.

## Test Environment

Development snapshot: Python 3.13.0, SQLite 3.45.3, FastAPI 0.165.0, Uvicorn 0.55.0, Playwright 1.65.2, httpx 0.29.0, Pydantic 2.14.4, python-dotenv 1.2.4, pytest 9.2.0 and pytest-asyncio 1.5.0. The repository specifies dependency ranges and Python 3.11 or newer. Release CI used Linux and Python 3.12.

Development used Windows build 10.0.26300 and Chromium 159.0.8154.6. Install Chromium with `python -m playwright install chromium`. Staging uses a second local temporary database and evidence directory. Pilot uses one local operator, the two demo fixtures, seven catalog tasks and deterministic planning. No hosted server or additional devices are required.

Isolated server, used by the HTTP cases:

1. In a new temp directory, choose paths for the database and the evidence files.
2. Set `DATABASE_PATH` and `EVIDENCE_DIR` to those paths. Leave `GEMINI_API_KEY` empty. Leave `AGENT_AI_DISABLED`, `PERSONA_AI_DISABLED`, `GEMINI_MODEL`, and `AGENT_GEMINI_MODEL` unset or empty. Do not print secret values. `CHROMIUM_EXECUTABLE` is optional and stays unset unless the machine needs a known browser binary.
3. From `synth-a11y`, start `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`. Do not bind `0.0.0.0`. Do not use `synth-a11y/scan_results.db`.
4. GET `/api/health`. Confirm version `1.0.0`, task mode `offline_fixture`, and report schema `1.0`.
5. After the session, stop the server and delete the temp directory.

Run only on loopback and offline fixtures. The guard test evaluates a target string without connecting. Reset by selecting a new temporary database.

## Pass and Fail Criteria

Pass requires every expected value and threshold. Fail if any differs. Run / Pass indicates all expectations met. Run / Partial indicates an executed case with a human observation still outstanding.

The plan passes when all cases mapped to the five Must requirements (REQ-01, REQ-03, REQ-04, REQ-06, NFR-02) pass, their metrics meet thresholds, no critical defect is open, and the evidence records commit, database and observed values. Exclusions require passing guardrail checks. Blocked Must cases must be run or have a written team exception preserving the threshold. All Must cases passed on December 8.

Critical defects are: schema 2.0 stored for a refused private or loopback target; a task row stored after HTTP 422, 413, 429, or 503; a provider, scope, policy, or verification failure stored as a verified barrier; an AI request with no provider stored as a deterministic run; a REQ-06 report that omits the certification limitation or that places `not_observed` in `task_barrier`.

Retest the failed case and shared-component cases on a fresh database. Retain both records with the commit, status, relevant fields and before/after IDs. Omit secrets, raw provider payloads and absolute evidence paths.

## Milestone Table

A08 assigns the leads and cross-review responsibilities. Dates are original planning targets.

**Table 8. Milestones.**

| Milestone | Test activity | Owner | Evidence |
|---|---|---|---|
| M16, project week 4, planned end 2 October 2026 | Unit checks for the store, the scope guard, and the scanner: TC-002, TC-015, TC-028, TC-030, TC-038, and TC-040. Ties to T7, T8, and T9, and to risk R3. | Tejas Ghodke (T7, T9) and Sarvesh Pol (T8). Cross-review by the other lead. | Planned notes from the file checks and one temp-database scan refusal. |
| M17, project week 6, planned end 14 October 2026 | Task outcomes, personas, and ranking: TC-007, TC-008, TC-009, TC-014, TC-017, TC-023, and TC-037. Ties to T2, T3, and T6, and to risk R4. | Tejas Ghodke (T2) and Sarvesh Pol (T3, T6). Cross-review by the other lead. | Planned transcripts on a temp database. |
| T10 window, project weeks 6 and 7, 15 to 22 October 2026 | Limit checks: TC-010, TC-012, TC-016, TC-021, TC-024, and TC-033. Ties to risk R2. | Sarvesh Pol (T10). Cross-review by Tejas Ghodke. | Planned HTTP transcripts with empty AI settings. |
| M10, project week 9, course target 4 November 2026 | This plan, with case ids traced to the Week 9 matrix. | Tejas Ghodke and Sarvesh Pol | `Test_Plan.md` and Technical Specification version 1.3. |
| M18, project week 10, planned end 12 November 2026 | Portal, dashboard, and local integration: TC-001, TC-004, TC-022, TC-026, TC-031, TC-032, and TC-041. Ties to T1, T4, and T5, and to risk R1. | Tejas Ghodke (T1, T5) and Sarvesh Pol (T4). Cross-review by the other lead. | Planned dashboard note and temp-database transcripts. |
| Before M12, project week 11, course target 18 November 2026 | Acceptance of the Must cases and TC-042. PB-M12, 16 to 18 November 2026, stays a protected block and is not a window for finishing a task. Ties to risks R2 and R4. | Tejas Ghodke and Sarvesh Pol | The case records required by Section 6, including the commit and the temp database. |

For spring, M21 covers the human timing trial (TC-031). M23 repeats TC-042 before Expo, with the repaired Contact demo and the axe-only comparison proposed in the advisor evaluation.

## Definition of Done

Feature completion checklist:

- [ ] Match the requirement and test IDs in Specification v1.3.
- [ ] Run cases on the specified configuration, recording any blocked prerequisites.
- [ ] Meet the metric thresholds and obtain the other lead’s review.
- [ ] Resolve critical defects or document a team exception preserving the threshold.

Project done:

- [x] Every case mapped to REQ-01, REQ-03, REQ-04, REQ-06, and NFR-02 is Pass.
- [x] No critical defect in Section 6 is unresolved.
- [x] Partial or blocked cases remain outside the pass count.
- [x] REQ-11, REQ-12, and REQ-13 remain exclusions, and their guardrail cases passed or the route and catalog checks still show the exclusion.
- [x] The Test Case column in Technical Specification version 1.3 matches this plan, and the README links this file.
- [x] The record names commit `022d6b7`, or a later commit we actually used.
- [ ] When a case fails, repeat it on a fresh database and retain both records.
- [ ] Both of us have read the records and agree they are complete.
