# Technical Specification

**Synth A11y**

CS 5001 Senior Design Project I, University of Cincinnati

Tejas Ghodke and Sarvesh Pol, Computer Science

Specification version 1.3, revised 11 December 2026. It traces to [Requirements Document version 1.2](Requirements_Document.md) of the same date and describes software release v1.0.0.

## 1. Version and change log

**Design milestones.** The course set 2 October for the D0 architecture, 8 October for the D1 data model and interfaces, and 14 October for the D2 edge cases. The planning assignment targeted 28 October and identified component owners. The 29 November release (`022d6b7`) supplies the implementation baseline. The 8 December test record contains results for 42 cases linked to the matrix.

**Table 1. Technical specification revisions.**

| Version | Date | Change | Author |
|---|---|---|---|
| 1.0 | 5 December 2026 | Initial issue. Traces to Requirements Document version 1.0 (5 December 2026). Test case identifiers are not assigned yet. | Tejas Ghodke and Sarvesh Pol |
| 1.1 | 5 December 2026 | Test Case column now cites the identifiers in Test_Plan.md. Requirement text, identifiers, and design links are unchanged. Requirements Document version 1.0 is unchanged. | Tejas Ghodke and Sarvesh Pol |
| 1.2 | 7 December 2026 | Aligned I6 with corrected D0 and Requirements Document version 1.1. The five-column traceability matrix and test IDs are unchanged. | Synth A11y team |
| 1.3 | 11 December 2026 | Added the design history, checked the matrix against Requirements 1.2 and recorded the advisor’s spring evaluation recommendation in Section 7. | Synth A11y team |

The matrix links design elements and planned tests. Execution evidence belongs to the test record.

ChatGPT was used for planning and writing, and Cursor helped with coding.

## 2. Architecture summary

Eight components run in one local process. C1 Test Setup Portal accepts loopback HTTP and dispatches it. C2 Persona Library holds profiles and answers whether one action fits the selected profile. C3 Persona Task Runner produces one verified outcome for one reviewed fixture task. C4 Scope Guard allows or refuses a task location or action before the browser acts. C5 Results Store persists scan documents, persona rows, task-run records, and saved reports in one SQLite file. C6 Findings Prioritizer builds a report from stored records. C7 Report Dashboard is the local page. C8 Accessibility Scanner checks one authorized page or one supported demo target.

C8 is the scan path. C3 is the task path. C4 is consulted by C3, not by C8. C6 reads stored records and does not sit on either execution path. The operator and the browser are outside the process. Chromium is a local browser process. The optional model is an external HTTPS call used only when the operator opts in. There is no message broker, no hosted database, and no identity provider.

Storage is one SQLite file. Scan, task-run, and report rows each hold one JSON document. The relationships among those documents are logical. No foreign key is declared (D1 SD-02). A report reads the ids it was given. It does not launch Chromium and does not call the model. Exports are JSON, HTML, or CSV from that document.

The block diagram is Design D0 Figure 1. The flows are D0 Sections 5.1, 5.2, and 5.3. C3, C4, and C5 are specified in [Design D1](Design_Diagrams/D1_Detailed_Design.md). C1, C2, C6, C7, and C8 are specified in [Design D2](Design_Diagrams/D2_Detailed_Design.md). This specification does not copy those figures.

The dashboard stops before sending an empty selection. The report API accepts `{}` with HTTP 200, unavailable completion and no verified barrier. A missing well-formed ID produces an omission at HTTP 200. An invalid body returns HTTP 422; an oversized body returns HTTP 413. See D0 I6, D2 EC-02/03/14 and Requirements A-06.

## 3. Interfaces and data formats

Internal interfaces are in-process calls. External interfaces are the dashboard HTTP boundary, Chromium, the page or fixture under test, and the optional model. An HTTP status is the response on I2. A stored status such as `not_observed` or `planner_error` is a field inside a document returned with HTTP 200. Those are not interchangeable. A refusal before a write produces no schema 2.0 scan and no new task-run row.

Payload versions, checked in the application models, are scan schema 2.0, task-run schema 1.1, and report schema 1.0. Persona documents use schema 1.0. A deterministic task-run document at schema 1.0 still loads. Routes are not prefixed with a version. `app_version` inside a stored document is the software string `1.0.0`. Examples in D0 and D2 are illustrative. This specification does not add a captured live payload.

**Table 2. Interfaces I1 through I18.**

| ID | Boundary | Format and protocol | Error behavior |
|---|---|---|---|
| I1 | Operator to C7 | Local HTML page | The page shows the HTTP status and detail. It does not invent a task outcome. |
| I2 | C7 to C1 | HTTP JSON | 400, 404, 409, 413, 422, 429, or 503, as Table 3 states. Error details do not include an API key. |
| I3 | C1 to C8 | In-process `scan_site` | A rejected URL becomes HTTP 422 on I2 and does not write schema 2.0. |
| I4 | C1 to C2 | In-process library calls | Unknown scan persona: HTTP 422. Missing profile: 404. Invalid custom profile: 422. A draft is inactive until accept. |
| I5 | C1 to C3 | In-process `run_task` | 404, 422, 429, or 503 writes nothing. After the run starts, HTTP 200 carries the stored status. |
| I6 | C1 to C6 | In-process `build_results_report` | `{}` is HTTP 200. A rejected body is HTTP 422. A body over 65,536 bytes is HTTP 413. |
| I7 | C8 to Chromium | Playwright | A browser timeout or failure becomes a scan error. This boundary is not an operating-system sandbox. |
| I8 | Chromium to the page | HTTP(S), or demo HTML in memory | Private and loopback hosts are rejected before launch. DNS lookup is capped at 6 seconds. A later DNS change can still disagree. |
| I9 | C1 to C5 | SQLite read and write | 404 if missing. 400 if the id is not a safe token. No automatic retention delete. |
| I10 | C3 to C2 | In-process `evaluate_action` | A denial does not reach the browser. |
| I11 | C3 to C4 | In-process Scope Guard | Deny on origin, path, action, key, text, viewport, or budget. Unknown input is denied. |
| I12 | C3 to the model | HTTPS JSON, only when planner mode is `ai` | At most 30 calls, 10 seconds each, 32,000 request bytes, and 256 output tokens. Failure becomes `planner_error` or `timeout`, not `accessibility_barrier`. No silent fallback. |
| I13 | C3 to Chromium | Playwright, only after I10 and I11 allow the action | Browser failure becomes `execution_error`. Not an operating-system sandbox. |
| I14 | Chromium to the fixture | In-memory page at `https://task-fixtures.invalid` | A request that leaves the approved paths fails closed as `scope_denied`. |
| I15 | C3 to C5 | One SQLite insert | A refusal on I5 never reaches I15. The JSON cap is 262,144 bytes. |
| I16 | C6 to C5 | SQLite read; insert only when `persist` is true | Saved report cap is 1,048,576 bytes. A later read with a missing member is HTTP 409. Imports are not accepted. |
| I17 | C1 to the model | HTTPS JSON, only when `use_ai` is true | Timeout 25 seconds. A missing key or a provider failure still saves the scan and sets `ai_status`. |
| I18 | C2 to the model | HTTPS JSON for a persona draft | Timeout 20 seconds. HTTP 503 if not configured. HTTP 422 if rejected. The draft stays inactive until accept. |

**Table 3. HTTP endpoints.**

| Method and path | Input and validation | Success | Failure |
|---|---|---|---|
| `GET /` | None | Dashboard HTML. Content-Security-Policy allows only the same origin. | Static-file failure is an HTTP error from the server, not a task status. |
| `GET /api/health` | None | HTTP 200. App name, software version, fixture list, task mode `offline_fixture`, and schema versions. | This route does not start a scan or a task. |
| `GET /api/personas` | None | The three built-in profiles. | Does not return discarded custom rows. |
| `GET /api/personas/library` | None | Built-ins plus stored profiles, excluding discarded rows. | A discarded row stays out of this list. |
| `GET /api/personas/{persona_id}` | Persona id | Public detail. | HTTP 404, `Persona not found`. |
| `POST /api/personas/custom` | Base id, display name, optional narrowing | HTTP 200. Status `active`. Capabilities must be a subset of the base. | HTTP 422 if the base is unknown or the set widens. |
| `POST /api/personas/generate` | Base id and requirements of 1 to 400 characters | HTTP 200. Stored as `draft`. | HTTP 503 if not configured, disabled, or unavailable. HTTP 422 if rejected. No active profile. |
| POST /api/personas/{persona_id}/<br>accept | Persona id | Draft becomes `active`. | HTTP 422 for a built-in, a missing row, or a discarded profile. |
| `DELETE /api/personas/{persona_id}` | Persona id | Status `discarded`. The row remains. | HTTP 422 for a built-in. This is not a SQL delete. |
| `POST /api/policy/evaluate` | Persona id and one action | `allowed`, `reason_code`, `message`, `action`, `persona_id`. | HTTP 404 if the persona is missing. A denial is HTTP 200 with `allowed` false. |
| `POST /api/scans` | `url` 6 to 2,048 characters; optional `task_target` up to 100; `use_ai` default false; up to five persona ids, each 1 to 64 characters | HTTP 200. Scan schema 2.0. | HTTP 422 on the body, on persona resolution, or on `ScanError`. No schema 2.0 row. |
| `GET /api/scans` | `limit` 1 to 50, default 30 | Summary list. | HTTP 422 if `limit` is outside 1 to 50. Rows are not deleted. |
| `GET /api/scans/{scan_id}` | Safe id | Stored document. | HTTP 404, `Scan not found`. |
| GET /api/scans/{scan_id}/evidence/<br>{evidence_id} | Safe ids, and a captured item | `image/png`. No absolute path in the response. | HTTP 400 unsafe ids. HTTP 404 missing scan, item, or file. |
| `GET /api/tasks` | None | Catalog schema 1.1, mode `offline_fixture`, `external_runs` `refused`. Seven tasks. Egress and external navigation `denied`. | Does not start a run. |
| `POST /api/task-runs` | JSON, at most 1,024 bytes. Fields `task_id`, `persona_id`, and optional `planner_mode` (`deterministic` or `ai`, default `deterministic`). Extra fields forbidden. | HTTP 200. Task-run schema 1.1, including a failed stored outcome. | 413 oversized. 422 bad body, inactive persona, or refused fixture. 404 unknown task or persona. 429 lock held. 503 AI requested and provider not ready. Those codes write nothing. |
| `GET /api/task-runs` | `limit` 1 to 50, default 20 | Summary list. The list item does not include the full trace. | HTTP 422 if `limit` is outside 1 to 50. |
| `GET /api/task-runs/{run_id}` | Safe id, 1 to 64 characters | Validated document. | HTTP 400 bad id. HTTP 404 missing or invalid document. |
| GET /api/task-runs/{run_id}/evidence/<br>{evidence_id} | Safe ids, and evidence the persona and scope allowed | `image/png`. | HTTP 400 or 404 as on the scan evidence route. |
| `POST /api/reports/generate` | `scan_ids` (at most 20), `task_run_ids` (at most 50), `persist` default false. Body at most 65,536 bytes. | HTTP 200. Report schema 1.0, including `{}`. | HTTP 413 oversized. HTTP 422 rejected body, or storage error when `persist` is true. A missing well-formed id is HTTP 200 with an omission. |
| `POST /api/reports` | Same model. The dashboard sends `persist` true. | Same document. Insert only when `persist` is true. | Same as generate. |
| `GET /api/reports` | `limit` 1 to 30, default 20 | Metadata only. | HTTP 422 if `limit` is outside 1 to 30. |
| `GET /api/reports/{report_id}` | Safe id. Membership is checked. | Stored report schema 1.0. | HTTP 400 bad id. HTTP 404 missing. HTTP 409 if a member no longer loads. |
| `POST /api/reports/export` | The same ids plus `format` of `json`, `html`, or `csv` | File download. This route does not persist. | HTTP 413 or 422 as on generate, or HTTP 422 if the export exceeds 1,048,576 bytes. |
| GET /api/reports/{report_id}/<br>export | `format`, default `json` | File for that saved report. Names are `synth-a11y-report.json`, `.html`, and `.csv`. | HTTP 400 bad id. HTTP 422 bad format. HTTP 409 stale members. HTTP 404 missing. |

The seven catalog ids are `nav-contact-accessible`, `nav-contact-inaccessible`, `form-request-accessible`, `form-request-inaccessible`, `info-hours-accessible`, `info-hours-inaccessible`, and `info-hours-missing-information`. Sample form text is the fixed strings in the catalog, not operator-supplied personal data.

Other enforced bounds that support these routes, and that are not separate requirement identifiers: 40 total steps, 25 interactions, 30 observations, and 4 denied attempts on a catalog task; at most 500 findings in one report; at most 6 evidence images and 2,500,000 bytes each; SQLite busy timeout 10 seconds. There is no automatic retention period. Cleanup of evidence files is manual.

## 4. Technology stack

Versions in `requirements.txt` are ranges. Design D1 Section 4 records one installed environment separately. This table does not treat that environment as a lockfile. The repository has no project license file. A dependency license is not a license for the project.

**Table 4. Technology stack.**

| Layer | Choice | Justification |
|---|---|---|
| Frontend | Vanilla HTML, CSS, and JavaScript in `app/static` | C7, NFR-03, CON-06. One page served by the same process. No third-party UI package in that folder. |
| Backend | FastAPI, one local process, started with Uvicorn on the documented loopback address | C1, REQ-11, CON-06, DL-01. Status codes and body validation stay in a maintained library. The application does not check the bind address. |
| Browser automation | Playwright driving local Chromium | C3 and C8, NFR-01, I7, I13. The browser binary has its own license. This process is not an operating-system sandbox. |
| Accessibility engine | Vendored axe-core 4.14.1, plus the project's DOM, keyboard, and reflow probes | C8, REQ-01, CON-01. The vendored notice is MPL-2.0. A finding is not a WCAG certificate. |
| Persistence | Python `sqlite3`, one file, JSON document per row, no foreign keys | C5, A-04, CON-06, DL-05. SQLite's public-domain status is not a project license. The patch level follows the interpreter. The release workflow uses Python 3.12. |
| Request models | Pydantic models with extra fields forbidden on task and report bodies | REQ-04, NFR-02, I5, I6. |
| Optional planner | HTTP client to Gemini when the operator opts in. No Gemini SDK is required for a deterministic run. | REQ-07, NFR-04, CON-07, I12, I17, I18. Provider failure is separate from a page barrier. |
| Local deployment | The operator's machine. No identity provider and no hosted application service. | REQ-11, DR-08, DL-01. |
| Tests and build | Pytest modules already in the repository. This specification does not record a test run. Documents are built with local Pandoc and Word. | Traceability column. Passing is not claimed because a test file exists. |

The rejected alternative is a split into networked services with a broker. D0 Section 6 records that rejection. It would not make the fixture scope stronger than the in-process guard, and it would make the optional model look required.

## 5. Known constraints

Each constraint from Requirements Document version 1.2 is restated with the effect on this implementation.

**Table 5. Constraint effects.**

| ID | What it forces or rules out |
|---|---|
| CON-01 | Profiles stay approximations. The implementation rules out a participant study, a real screen reader, and a WCAG certificate. REQ-13. |
| CON-02 | Report construction keeps rule findings, probe-confirmed task barriers, and inconclusive outcomes in different fields. A profile denial is an outcome, not a `task_barrier`. |
| CON-03 | Task execution accepts the seven catalog ids only. An extra address is HTTP 422 and writes nothing. Real credentials and payments are out of the task body. |
| CON-04 | The scan path uses its own public-URL check. It does not call C4. The residual DNS gap remains. Closing it would be a new control, not a configuration flag. |
| CON-05 | I10 and I11 both allow an action before I13. External navigation and text outside the approved list are denied. |
| CON-06 | One local process and the free libraries in Table 4. Rules out a hosted multi-user service and an identity provider. Does not add a project license file. |
| CON-07 | Default planner mode is `deterministic` and needs no key. Opt-in AI stops at 30 calls. No silent switch to the scripted planner. |
| CON-08 | Catalog run clock is 20 seconds, with a 15-second launch allowance around the outer wait. A clock stop is `timeout`, not `success`. |

## 6. Traceability matrix

Status is design status. `Designed` means the named design element specifies the behavior or the exclusion. It is not a test result and not a submission status. The Test Case column cites [Test_Plan.md](Test_Plan.md). A cited case is planned. It is not a passed result.

**Table 6. Traceability.**

| Req ID | Description | Design Component (D0/D1/D2) | Status | Test Case |
|---|---|---|---|---|
| REQ-01 | Store scan schema 2.0 only for an accepted target | C8, D2 Section 2.5; C1, D2 Section 2.1; C5, D1 SD-01; I3, I8, I9 | Designed | TC-001, TC-002, TC-003, TC-004, TC-040 |
| REQ-02 | Scan persona id is metadata and does not govern probes | C1 and C2, D2 Sections 2.1 and 2.2; DR-02; I4 | Designed | TC-004, TC-005, TC-006 |
| REQ-03 | Verifier sets the task outcome for one catalog task | C3, D1 Algorithm 1; DL-04; I5, I13 | Designed | TC-007, TC-008, TC-009, TC-042 |
| REQ-04 | Extra task-run field is HTTP 422 and writes nothing | C1 and C4, D1 Section 5.1 and Algorithm 2; DL-03; I5 | Designed | TC-010, TC-011, TC-012, TC-035 |
| REQ-05 | Catalog and stored scope show fixture-only denial | C3 catalog, D1 Section 5.2; C4, D1 Algorithm 2; AC-US04-02 | Designed | TC-013 |
| REQ-06 | Report separates barrier, not observed, and the limitation | C6, D2 Section 2.3; DL-06; I6, I16 | Designed | TC-017, TC-018, TC-019, TC-020, TC-037, TC-041 |
| REQ-07 | AI mode with no provider stores nothing | C3, D1 Section 5.1; DL-02; I5, I12 | Designed | TC-021 |
| REQ-08 | Second task request receives HTTP 429 | C1 process lock, D2 EC-08; DL-01 | Designed | TC-022 |
| REQ-09 | Model draft stays inactive; a wider profile is rejected | C2, D2 Section 2.2; DR-03; I4, I18 | Designed | TC-023, TC-024, TC-025 |
| REQ-10 | Saved report exports as JSON, HTML, or CSV | C6 and C7, D2 Sections 2.3 and 2.4; DL-06 | Designed | TC-026, TC-027 |
| REQ-11 | No accounts, identity provider, or hosted multi-user service | D0 Section 6 exclusion; DR-08; DL-01 | Designed | TC-034 |
| REQ-12 | No public-URL task, real credentials, or payments | D0 Section 6 exclusion; DL-03; C4, D1 Algorithm 2 | Designed | TC-010, TC-015, TC-035 |
| REQ-13 | No WCAG certification, real screen reader, or participant study | C2 and C6, D2 Sections 2.2 and 2.3; CON-01; AC-US03-03 | Designed | TC-017, TC-036 |
| NFR-01 | 20-second run clock, 15-second launch allowance, 3-second step timeout | C3 `TaskLimits` and runner deadline, D1 Algorithm 1; CON-08 | Designed | TC-028, TC-029, TC-030 |
| NFR-02 | Policy and Scope Guard before the browser; 1,024-byte body cap | C2 I10; C4 I11; C1 body limit, D1 Section 5.1; CON-05 | Designed | TC-014, TC-015, TC-016, TC-037 |
| NFR-03 | Dashboard shows scan status or error text; 5-minute target is proposed | C7, D2 Section 2.4; I1 | Designed | TC-031 |
| NFR-04 | Scan is saved when the optional summary is off or fails | C1 and C8, D2 Sections 2.1 and 2.5; DR-07; I17 | Designed | TC-032, TC-033 |
| CON-01 | Profiles approximate constraints and do not certify or replace a study | C2, D2 Section 2.2; C6 limitations, D2 Section 2.3 | Designed | TC-017, TC-036 |
| CON-02 | Separate labels for rule findings, barriers, and inconclusive results | C6, D2 Section 2.3; DR-04 | Designed | TC-017, TC-037 |
| CON-03 | Seven fixture tasks and synthetic sample text only | C3 catalog and C4, D1 Algorithm 2; DL-03 | Designed | TC-013 |
| CON-04 | Authorized-site scan check, separate from the task guard | C8, D2 Section 2.5; DR-06; I8 | Designed | TC-002, TC-038 |
| CON-05 | Both gates allow an action before the browser | C2 I10 and C4 I11, D1 Algorithms 1 and 2 | Designed | TC-014, TC-015 |
| CON-06 | Local free stack, not a hosted service | D1 Section 4; DL-01; DL-05 | Designed | TC-034 |
| CON-07 | Deterministic default, 30-call cap, no silent planner switch | C3, D1 Section 5.1; DL-02; I12 | Designed | TC-021, TC-024, TC-039 |
| CON-08 | Catalog run clock of 20 seconds | C3 `TaskLimits`, D1 Algorithm 1; NFR-01 | Designed | TC-028 |

Every row names a design element. There is no unresolved orphan. REQ-11 and REQ-12 name the Design D0 Section 6 exclusion on purpose. That exclusion is the design, and the rows do not describe work in progress.

## 7. Record of advisor review

Professor Renkai Ma evaluated the project design and repository. He did not review the two A09 documents. The table records the changes we made in response to his written evaluation.

**Table 7. Advisor feedback and resulting changes.**

| Date | Reviewed topics | Resulting changes |
|---|---|---|
| 11 December 2026 (feedback incorporated) | Professor Ma highlighted the separation of scans and task runs and the independent outcome verifier. He recommended testing authorized real-world pages and comparing results with an axe-only baseline. | Added the spring evaluation question below and retained the v1.0.0 fixture boundary. |

For spring evaluation, which barriers appear in a permitted persona task run that an axe-only scan misses? Authorized real-world pages can supply scan evidence. The released task runner continues to operate on approved fixtures.
