# Synth A11y

**AI-Driven Synthetic User Testing Platform**

Tejas Ghodke and Sarvesh Pol, Computer Science

CS 5001 Senior Design Project I, University of Cincinnati

Faculty advisor: Renkai Ma, Assistant Professor, School of Information Technology

**Contents**

1. [Team names, advisor, and abstract](#team)
2. [Project Description](#description)
3. [User Stories and Design Diagrams](#stories)
4. [Project Tasks and Timeline](#tasks)
5. [ABET Concerns Essay](#abet)
6. [PPT Slideshow](#slides)
7. [Self-Assessment Essays](#self-assessment)
8. [Professional Biographies](#biographies)
9. [Budget and donated items](#budget)
10. [Appendix](#appendix)

## <a id="team"></a>Team names including the advisor, and a project abstract of at most 400 ASCII characters

**Team**

- Tejas Ghodke, Computer Science, University of Cincinnati. Email: ghodketg@mail.uc.edu
- Sarvesh Pol, Computer Science, University of Cincinnati. Email: polsr@mail.uc.edu

**Advisor**

Renkai Ma, Assistant Professor, School of Information Technology, University of Cincinnati. Email: mark@ucmail.uc.edu

**Abstract.** Synth A11y is a local prototype for one operator. It stores evidence of possible barriers on one authorized page, runs one defined task under one constrained interaction profile on a reviewed fixture, and reports a verified barrier, an inconclusive result, and a tool failure as different outcomes. It does not certify WCAG compliance and it does not test human participants.

Repository: [github.com/ghodketejas/a11y-persona-tester](https://github.com/ghodketejas/a11y-persona-tester)

When reading a standalone PDF, open the repository README to follow the links to other project files.

The repository includes a static landing page configured for [GitHub Pages](https://ghodketejas.github.io/a11y-persona-tester/). The application runs locally.

## <a id="description"></a>Project Description

The project description is [Project-Description.md](Project-Description.md). The root file is the current academic description.

Synth A11y investigates a gap between a rule finding and a task result. A rule scan can store possible barriers on a page the operator is allowed to test. A separate task run asks whether one defined task finishes under one constrained profile. The report keeps a verified barrier, an inconclusive result, and a tool failure in different fields.

The delivered prototype is a local Python process. FastAPI serves a loopback API and one vanilla HTML, CSS, and JavaScript page. Playwright drives a local Chromium browser. SQLite stores scans, personas, task runs, and saved reports. The scanner uses vendored axe-core 4.14.1 together with the project's own probes. An optional Gemini call is off unless the operator opts in. There is no account system and no hosted multi-user service.

Three built-in profiles, `keyboard`, `screen_reader`, and `low_vision`, approximate interaction constraints. A generic scan may store a persona id as metadata. That id does not change the scan probes. A task run is a different path: one catalog task, one active profile, one executor, a Scope Guard, and an independent verifier. Task runs use the seven reviewed fixtures. They do not accept an operator-supplied public URL.

Version 1.0.0 is the annotated tag on commit `022d6b7` (29 November 2026). [Project-Description.md](Project-Description.md) records the release history, including Linux CI run `46335651760` with 833 passed and 1 warning on that commit, offline agreement of 21 of 21 deterministic pairs and 21 of 21 test-double pairs, and a historical keyboard live sample of 5 of 7. The separate December 8 [course test run](Test_Plan.md) exercised all 42 cases. Forty-one passed and the dashboard case still needs a timed human observation.

Installation, the no-key demonstration, and the limits of those measurements are in the [Appendix](#appendix).

## <a id="stories"></a>User Stories and Design Diagrams

Stories, use cases, and acceptance criteria are in [User_Stories.md](User_Stories.md). The set is US-01 through US-04, UC-01, UC-02, and AC-US01-01 through AC-US04-03.

| ID | Role | What the story asks for |
|---|---|---|
| US-01 | Accessibility QA engineer | Save evidence of possible barriers on one authorized page. |
| US-02 | Accessibility QA engineer | Record a verified outcome for one defined task under one constrained profile. |
| US-03 | Accessibility consultant | Keep a verified barrier, an inconclusive result, and a tool failure apart. |
| US-04 | Site operator | Keep a task on an approved target, or refuse it before it leaves that target. |

UC-01 is the task evaluation in US-02. UC-02 is the refusal in US-04.

### Design set

High-level design D0 is [Design_Diagrams/D0_High_Level_Design.md](Design_Diagrams/D0_High_Level_Design.md) ([PDF](Design_Diagrams/D0_High_Level_Design.pdf)). It names internal components C1 through C8, external parties E2 through E4, interfaces I1 through I18, and decisions DL-01 through DL-06. The same identifier means the same thing in D1 and D2.

| Figure | File |
|---|---|
| Block diagram | [Design_Diagrams/D0_Block_Diagram.png](Design_Diagrams/D0_Block_Diagram.png) |
| Generic scan flow | [Design_Diagrams/D0_Data_Flow_Scan.png](Design_Diagrams/D0_Data_Flow_Scan.png) |
| Persona task flow | [Design_Diagrams/D0_Data_Flow_Task.png](Design_Diagrams/D0_Data_Flow_Task.png) |
| Report flow | [Design_Diagrams/D0_Data_Flow_Report.png](Design_Diagrams/D0_Data_Flow_Report.png) |

Detailed design D1 is [Design_Diagrams/D1_Detailed_Design.md](Design_Diagrams/D1_Detailed_Design.md) ([PDF](Design_Diagrams/D1_Detailed_Design.pdf)). It specifies C3 Persona Task Runner, C4 Scope Guard, and C5 Results Store, storage decisions SD-01 through SD-08, Algorithm 1 (bounded task-run execution), and Algorithm 2 (scope authorization). Figures: [task-run flow](Design_Diagrams/D1_Task_Run_Flow.png), [data model](Design_Diagrams/D1_Data_Model.png).

Detailed design D2 is [Design_Diagrams/D2_Detailed_Design.md](Design_Diagrams/D2_Detailed_Design.md) ([PDF](Design_Diagrams/D2_Detailed_Design.pdf)). It specifies C1 Test Setup Portal, C2 Persona Library, C6 Findings Prioritizer, C7 Report Dashboard, C8 Accessibility Scanner, the integration glue, edge cases EC-01 through EC-20, and decisions DR-01 through DR-08. Figure: [error paths](Design_Diagrams/D2_Error_Paths.png).

| ID | Name | Purpose |
|---|---|---|
| C1 | Test Setup Portal | Accept a loopback request and dispatch it. |
| C2 | Persona Library | Hold profiles and decide whether one proposed action fits the selected profile. |
| C3 | Persona Task Runner | Produce a verified outcome for one reviewed fixture task under one active profile. |
| C4 | Scope Guard | Allow or refuse a task location or action before the browser acts. |
| C5 | Results Store | Persist scans, profiles, task runs, and reports in local SQLite. |
| C6 | Findings Prioritizer | Build a comparative report from stored records. |
| C7 | Report Dashboard | Present scans, task runs, and reports in the local page. |
| C8 | Accessibility Scanner | Check one authorized page or one supported demo target. |

Requirements are [Requirements_Document.md](Requirements_Document.md), version 1.2: REQ-01 through REQ-13, NFR-01 through NFR-04, and CON-01 through CON-08. Must rows are REQ-01, REQ-03, REQ-04, REQ-06, and NFR-02. Won't rows are REQ-11, REQ-12, and REQ-13. Those three are exclusions. The prototype does not add the account system, the public-URL task runner, or the certification study that those rows rule out.

The technical specification is [Technical_Specification.md](Technical_Specification.md), version 1.3. [Test_Plan.md](Test_Plan.md) records the outcome of each of the 42 course cases run on December 8.

### Report selection behavior

The dashboard stops before sending an empty selection. The report API accepts `{}` with HTTP 200, unavailable completion and no verified barrier. A missing well-formed ID produces an omission at HTTP 200. An invalid body returns HTTP 422; an oversized body returns HTTP 413. D2 EC-02, EC-03, EC-14 and DR-01 document these cases. TC-018 through TC-020 passed on December 8.

OQ-01 covers the priorities and five-minute usability target. TC-031 observed the completed scan and findings through browser automation in 1.881 seconds. Human identification time still needs a first-time operator trial. The team confirmed the five-minute target, activation of saved custom profiles and acceptance of the v1.0.0 scan DNS limitation on 11 December.

### Traceability matrix

The table is Technical Specification version 1.3, Table 6, copied here so this report can be read on its own. Column Status uses that document's word `Designed`: the named design element specifies the behavior or the exclusion. It is not a test result. The recorded execution status of each cited case is in [Test_Plan.md](Test_Plan.md). Constraint rows are included so CON-01 through CON-08 are not left outside the map. They are limits inherited from the constraints essay, not a second requirements list.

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

REQ-11 names the Design D0 Section 6 exclusion on purpose. That exclusion is the design for "no accounts." REQ-12 and REQ-13 are the same kind of row: the test checks that the excluded behavior is absent. No cited case is missing from the test plan, and every TC-001 through TC-042 appears in at least one row.

## <a id="tasks"></a>Project Tasks and Timeline

The task list is [Tasklist.md](Tasklist.md). Planning sources are [Planning/Milestones.md](Planning/Milestones.md), [Planning/Timeline.md](Planning/Timeline.md), [Planning/Effort_Matrix.md](Planning/Effort_Matrix.md) ([workbook](Planning/Effort_Matrix.xlsx)), [Planning/WBS.md](Planning/WBS.md), and [Planning/Risk_Register.md](Planning/Risk_Register.md).

Project week 1 is the week of 9 September 2026. Later weeks in the plan are counted from the Monday of that week. The allocation below is the plan. It is not a log of hours already worked.

Ten tasks, T1 through T10, use a 60 percent share for the lead and 40 percent for review. Weights give a planned workload of 50 percent for Tejas Ghodke and 50 percent for Sarvesh Pol. The longest planned chain is T8, T6, T2, T1, T4, T5, from 21 September 2026 to 12 November 2026.

| Task | Module | Planned lead |
|---|---|---|
| T1 | C1 Test Setup Portal | Tejas Ghodke |
| T2 | C3 Persona Task Runner | Tejas Ghodke |
| T3 | C6 Findings Prioritizer | Sarvesh Pol |
| T4 | C7 Report Dashboard | Sarvesh Pol |
| T5 | Integration and glue | Tejas Ghodke |
| T6 | C2 Persona Library | Sarvesh Pol |
| T7 | C4 Scope Guard | Tejas Ghodke |
| T8 | C5 Results Store | Sarvesh Pol |
| T9 | C8 Accessibility Scanner | Tejas Ghodke |
| T10 | Cross-component limit checks | Sarvesh Pol |

The task plan carries forward the component owners from Design D0. Tejas Ghodke owns the portal (C1), task runner (C3), Scope Guard (C4), and scanner (C8). Sarvesh Pol owns the persona library (C2), results store (C5), findings prioritizer (C6), and dashboard (C7).

[Project-Description.md](Project-Description.md) records an overall contribution of 50 percent for each member. That figure is the stated overall split. It is not a weekly hour total.

Milestones M1 through M19 and risks R1 through R7 are in the planning files. M1 through M15 follow course targets. M16 through M18 follow planned task ends. M19 is tag v1.0.0 on 29 November 2026. Reachable commits in this checkout are dated 29 November 2026 and 1 December 2026. Those dates are commit timestamps. This report does not move that history back onto the planned weeks. The notebooks separate the two records.

R7 addresses the risk of treating an empty HTTP 200 report as evidence that a page is accessible. The planned report cases check the selection, findings and completion fields.

## <a id="abet"></a>ABET Concerns Essay

The constraints essay is [Constraints_Essay.md](Constraints_Essay.md). It discusses ethical, security, and economic limits. Requirements version 1.2 assigns CON-01 through CON-08 from that essay. The essay text was not rewritten for this report.

Ethical limits: the built-in profiles approximate interaction constraints. They do not simulate people with disabilities, replace a participant study, or stand in for WCAG certification. A report keeps a heuristic finding, a verified task barrier, and an inconclusive result in separate labels. A profile denial is not labeled as a person's failed experience.

Security and privacy limits: persona task runs use synthetic sample text on reviewed fixtures. The generic scan is a separate workflow for an authorized page. Scope Guard and the persona policy both accept a proposal before the browser acts. The scan URL check is not the task guard, and a later DNS answer can still disagree with the browser (CON-04, OQ-03). The API has no login. The documented start uses `127.0.0.1`. The application does not itself refuse a different bind address.

Economic limits: the prototype is one local process and uses Python, FastAPI, Playwright, SQLite, and vendored axe-core 4.14.1. Deterministic planning is the default and needs no API key. An opt-in model run is capped at 30 calls. Each catalog task run is capped at 20 seconds, with a 15-second launch allowance around the outer wait.

The later ethics statement is [Ethics_Statement.md](Ethics_Statement.md). Attribution for reused components is [NOTICE](NOTICE). NOTICE names those components. It does not grant reuse of the project. There is no `LICENSE` file. The team has not chosen a project license. Dependency licenses, including MPL-2.0 for axe-core, stay with those dependencies.

The signed team contract and advisor evaluation are kept with the course submissions.

## <a id="slides"></a>PPT Slideshow

The slideshow for this report is the final-named deck:

- [Presentation/SynthA11y_Presentation_Final.pptx](Presentation/SynthA11y_Presentation_Final.pptx)
- [Presentation/SynthA11y_Presentation_Final.pdf](Presentation/SynthA11y_Presentation_Final.pdf)
- [Presentation/Run_Sheet.md](Presentation/Run_Sheet.md)

The final deck has 17 slides. Slide 8 covers next semester. The embedded Maple Library demo on slide 10 leads directly to Thank you on slide 17. Six hidden slides support questions. Each presenter has five minutes.

An earlier draft is kept separately and is not the deck named above:

- [Presentation/SynthA11y_Presentation_Draft.pptx](Presentation/SynthA11y_Presentation_Draft.pptx)
- [Presentation/SynthA11y_Presentation_Draft.pdf](Presentation/SynthA11y_Presentation_Draft.pdf)

[Presentation/Advisor_Feedback.md](Presentation/Advisor_Feedback.md) is the feedback record. It records the December 8 Teams meeting and the two spring recommendations from the returned advisor evaluation. The revised course draft reflects both recommendations.

## <a id="self-assessment"></a>Self-Assessment Essays

Each student submits a separate assessment through Canvas. Peer ratings and personal reflections remain private.

## <a id="biographies"></a>Professional Biographies

- [Bios/tejas-ghodke.md](Bios/tejas-ghodke.md), Tejas Ghodke, on `main` at `0ad1f12` (pull request #11). The repository copy has no phone number.
- [Bios/sarvesh-pol.md](Bios/sarvesh-pol.md), Sarvesh Pol, on `main` at `1180fe5` (pull request #10).

## <a id="budget"></a>Budget, meaning expenses to date or a statement that there have been none, plus the value and source of donated items

We incurred no project expenses and received no donated goods or services. Total expenses and the total value of donations were both $0.

## <a id="appendix"></a>Appendix, with references, repository links, meeting notes, and evidence of 45 hours of effort per member

### References

- Deque Systems, Inc., axe-core 4.14.1, [github.com/dequelabs/axe-core](https://github.com/dequelabs/axe-core). Vendored under `synth-a11y/app/vendor/axe-core/` with its own license files. Findings are heuristics, not a WCAG certificate.
- [NOTICE](NOTICE) and [Ethics_Statement.md](Ethics_Statement.md) for the dependency inventory.
- [Project-Description.md](Project-Description.md) for the recorded release history and CI run numbers cited above.

### Repository links

- Application repository: [github.com/ghodketejas/a11y-persona-tester](https://github.com/ghodketejas/a11y-persona-tester)
- Static landing page: [ghodketejas.github.io/a11y-persona-tester](https://ghodketejas.github.io/a11y-persona-tester/)
- Design notebooks: [notebooks/ghodke_notebook.md](notebooks/ghodke_notebook.md) and [notebooks/pol_notebook.md](notebooks/pol_notebook.md)

### Meeting notes

On December 8, 2026, Tejas Ghodke and Sarvesh Pol presented Synth A11y to Professor Renkai Ma on Microsoft Teams for about ten minutes. In his written evaluation, Professor Ma recommended comparing Synth A11y with axe alone on authorized websites and meeting more consistently. We accepted both recommendations. In spring we will compare findings on the same pages and review progress with him every two weeks.

### Evidence of 45 hours per member

Tejas Ghodke and Sarvesh Pol each spent approximately 100 hours on Synth A11y, according to the team's retrospective estimate. The two design notebooks reconstruct 14 weeks from deadlines, assigned work and dated project records. The estimated 24 to 40 hours per person cover document preparation alone. Development, testing, meetings and presentations fall outside that estimate. We did not keep weekly timesheets.

### Installation and demonstration

The notes below are the operating instructions for the local prototype. They describe the software that is in this checkout. They do not add a feature beyond that software.

### Quick start (local app)

The scanner uses FastAPI + Playwright and must run on your machine. The GitHub Pages site is only a static landing page - it is not the running application.

Requires **Python 3.11+**. This candidate was installed and tested on Windows 11 (build 10.0.26300) with Python 3.13.0. GitHub Actions runs Ubuntu with Python 3.12. Python 3.11 and macOS were not re-run for 1.0.0. Linux commands below match the CI workflow; they were not repeated on a second local machine.

#### Windows (PowerShell)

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

#### macOS / Linux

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

Stop the server with Ctrl+C in that terminal. The documented command binds to loopback (`127.0.0.1`). Do not pass `--host 0.0.0.0`.

#### No-key demonstration

Leave `GEMINI_API_KEY` unset, or set it to an empty string in the shell before startup so a local `.env` cannot override it (`load_dotenv` does not override existing variables). Use a temporary database if you do not want to touch an existing `scan_results.db`:

```powershell
cd synth-a11y
$env:GEMINI_API_KEY = ''
$env:DATABASE_PATH = Join-Path $env:TEMP 'synth-a11y-demo.sqlite3'
$env:EVIDENCE_DIR = Join-Path $env:TEMP 'synth-a11y-demo-evidence'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

On http://127.0.0.1:8000, with planner **Deterministic**:

| Step | Expected |
|---|---|
| Scan `demo://accessible`, target `Contact us` | Legacy 0, combined rows 0, axe violations 0 |
| Scan `demo://inaccessible`, target `Contact us` | Legacy 7, combined rows 14, axe violations 6. Combined rows overlap across engines and are not unique violations |
| Task `nav-contact-accessible` as `keyboard` | `success` |
| Task `nav-contact-inaccessible` as `keyboard` | `accessibility_barrier` |
| Task `form-request-accessible` as `keyboard` | `success` |
| Task `info-hours-missing-information` as `keyboard` | `not_observed` |
| Results report from those stored records | Priorities and exports come from the saved snapshot. Demo-scan pages and task-fixture pages are different fixture families, so their association is `no_link` |
| History, then JSON / HTML / CSV | The download is the report that was on screen. Changing the checkbox selection turns export off until you generate again |
| Restart the server with the same `DATABASE_PATH` | The scan, task run, and saved report are still listed |

AI planner mode without a key is refused (HTTP 503) before a browser starts. An injected test double is not available from this dashboard. Do not describe a test-double run as a live model result. The Checkpoint 9 live keyboard sample is preserved as historical evidence; do not re-run it to refresh the numbers.

#### Local dashboard

Open http://127.0.0.1:8000. The header moves between six views. The page keeps what you already typed when you switch views, and the address bar hash (`#scan`, `#personas`, `#tasks`, `#results`, `#history`) is updated so Back returns to the previous view.

| View | What you do there |
|---|---|
| Overview | See how many recent records the server returned, then start a scan or a task. A failed count stays "unavailable"; it is not shown as zero. |
| Scan website | Generic scanner. Buttons fill `demo://inaccessible` and `demo://accessible`. Any other target must be a public http(s) URL you are allowed to test. The target label only checks Tab reach. Persona checkboxes are metadata and do not change the scan. |
| Personas | Read built-in and custom profiles, including effective restrictions. Custom profiles can only remove actions, keys, or range that the selected base already has. AI drafts stay inactive until you review and accept them. Discard asks for confirmation. Built-ins cannot be edited. |
| Task runs | Pick one active persona and one catalog task. Deterministic planning is the default. AI mode is a separate opt-in and is unavailable until the server reports a configured provider. Ready does not prove a live call will succeed. |
| Results | Scan findings, the task outcome, or a comparative report. Counts come from the stored record. The page does not recompute priorities or completion. |
| History and exports | Reopen recent scans (limit 50), task runs (limit 50), and saved reports (limit 30). Opening a report does not create a new one. |

Scan and task requests are synchronous. The page shows idle, validating, running, completed, or error, plus elapsed time measured in the browser. It does not show a percentage, the current browser step, or a cancel control. Those are not available. If the network fails, refresh history before trying again. The page does not retry on its own. One task run at a time; a second request receives HTTP 429.

Exports of a comparative report download the saved snapshot on screen (`GET /api/reports/{id}/export`). If you change the checkboxes after that, the export buttons turn off until you generate again, so a download cannot be mistaken for the new selection. If the browser cannot finish the request, the page says that it does not know whether the server received it, and it does not retry. If a response arrives but the file cannot be read, the page says the report responded and the download could not be read. A single task run can be saved as a one-run comparative report from its outcome. Scan JSON is the scan currently open in the page. Screenshots are loaded only from the same-origin evidence routes for that record.

To check the dashboard itself, the suite includes `tests/test_dashboard_browser.py`. It launches the app on loopback with a temporary database, drives Chromium with the keyboard, and runs the vendored axe-core build. That is an automated self-check, not a certification and not a test with assistive technology or disabled users.

#### Automated tests

```powershell
cd synth-a11y
.\.venv\Scripts\python.exe -m pytest -q
```

Tests stay offline: empty Gemini key, temp SQLite DB, temp evidence dir, controlled HTML fixtures only. No live Gemini or external-site calls: AI-planner tests use in-process test doubles and a mocked HTTP transport. URL/DNS safety tests use mocked resolvers (no live DNS).

Checkpoint 9 close-out on this Windows machine (build 10.0.26300, Python 3.13.0, v0.9.0): **830 passed, 1 skipped** (the skip is a directory-symlink test that needs a privilege Windows may not grant), 1 Starlette `TestClient` warning, 317.08s. Merged Checkpoint 9 on `main` (`44376b7`, pull request #8) then passed Linux CI run `46330200057`: **831 passed, 1 warning**, 194.85s, no skip (the symlink test runs on Ubuntu). The page does not use document-level overflow clipping to hide wide content. Wide tables scroll inside their own regions. Dashboard axe found no violations; each view had one incomplete `color-contrast` result on the decorative `.logo-mark`, which is not counted as a pass. The declared colors `#0f5c3d` on `#e7f3ec` compute to about 7.04:1, and the mark is `aria-hidden`. A results table that used `aria-label` on a generic scroll `div` produced an extra incomplete `aria-prohibited-attr` finding; that wrapper is now `role="group"`, and the comparison view's remaining incomplete result is the logo mark. v1.0.0 candidate, clean virtualenv, same Windows machine, Python 3.13.0: **832 passed, 1 skipped**, 1 Starlette `TestClient` warning, 358.13s. The skip is the directory-symlink test. That run is two tests above the Checkpoint 9 Windows count: the public budget stays at the catalog defaults, and an evidence error must not store a local path.

#### Optional Gemini (summary, persona drafts, AI task planner)

1. Copy `synth-a11y/.env.example` to `synth-a11y/.env`.
2. Set `GEMINI_API_KEY` in that file (never commit `.env`). The default model is `gemini-3.5-flash-lite`. Optional: `AGENT_GEMINI_MODEL` for the task planner only, and `AGENT_AI_DISABLED=1` to turn the planner off. A Gemini 2.5 Flash id still sends `thinkingBudget` 0. Gemini 3 ids send `thinkingLevel` `MINIMAL`, and the output cap adds 256 tokens so thinking does not use up the 256-token reply budget. The app does not switch models when a call fails. The published free tier is "free of charge," which is not a promise of quota. Free-tier prompts may be used to improve Google's products. Do not turn on billing from these instructions. This release does not call Gemini. The measured sample is in the section **What the tests show - and what they do not**.
3. Restart the server. The app loads `.env` on startup and does **not** override variables already set in your shell.

Without a key:
- Scans and deterministic task runs still work
- AI summary returns `not_configured`
- Persona generation returns `not_configured` (HTTP 503)
- AI-planned task runs are refused with HTTP 503 before any browser starts; nothing is sent anywhere

Evidence screenshots and page HTML are **not** sent to Gemini. Persona generation sends only a bounded requirements string plus the supported base-profile schema/vocabulary. Set `PERSONA_AI_DISABLED=1` to force-disable generation even if a key exists.

AI persona drafts are **never auto-activated** - accept them in the UI/API after review, or discard them.

#### Troubleshooting

| Problem | What to try |
|---|---|
| `Chromium is not installed` | `python -m playwright install chromium` |
| PowerShell blocks `Activate.ps1` | Use `.\.venv\Scripts\python.exe ...` or `RUN_WINDOWS.bat` |
| Port 8000 in use | Stop the other process or choose another `--port` on `127.0.0.1` |
| Server left running | Ctrl+C in the terminal that started uvicorn |
| Private / localhost URL rejected | Expected - only public http(s) URLs or `demo://` fixtures |
| AI summary / persona draft unavailable | Confirm `.env` under `synth-a11y/` and restart; or leave AI off |
| AI planner option greyed out / HTTP 503 | Expected without a key; the dashboard shows the reason (`not_configured`, `disabled`, `misconfigured`) |
| axe engine error | Ensure `synth-a11y/app/vendor/axe-core/axe.min.js` is present (vendored; no CDN) |

### Persona library & policy (since 0.3.0)

Built-in stable ids: `keyboard`, `screen_reader`, `low_vision`.

| Concern | Behavior |
|---|---|
| Profile schema | Pydantic-validated capabilities separate from explanatory text |
| Policy evaluator | Pure allow/deny with stable reason codes (`POST /api/policy/evaluate`) |
| Custom profiles | Narrow a built-in base only (monotonic; no capability escalation) |
| AI drafts | Opt-in JSON generation → local validation → draft → user accept/discard |
| Scan selection | Optional `persona_ids`; stored as metadata; **does not** change generic scan execution |
| Task runner | Every task-run action/observation is checked by this evaluator **and** the Scope Guard (see below) |

#### Useful API routes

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

### Task runs & Scope Guard (since 0.4.0)

A **task run** executes one catalog task as one persona against an offline synthetic fixture and records a trace. By default the steps come from a **scripted, deterministic** planner (no AI, no network); from 0.5.0 an **AI planner** can be chosen per run instead (see [AI planner](#ai-planner-opt-in-050)). The browser is a contained Chromium page; the fixtures are served from memory at the synthetic origin `https://task-fixtures.invalid`.

#### How a proposal is authorized

Every proposed action or observation goes through one executor path, in this order:

1. Re-validate a frozen copy of the proposal (strict schema).
2. Reject stale proposals (wrong run id / sequence).
3. Budget gate (steps, interactions, observations, denied attempts, elapsed time).
4. **Persona decision** (persona policy evaluator, with a snapshot-digest tamper check).
5. **Scope Guard decision** (approved fixture documents only; action-class, key, text-value and viewport allowlists; external navigation and network egress always denied).
6. Evidence limit and implemented-action check.
7. Execute through the browser gateway, then verify the page is still inside scope.
8. Append to the trace.

The effective permission is the **intersection** of persona and scope: either layer can deny, and a denied proposal never reaches the browser. Success is **not** decided by the planner (scripted or AI) - a separate trusted probe re-reads the page and verifies the task's success conditions.

#### Task catalog

| Task type | Task ids (accessible / inaccessible / other) | Expected on the designed fixtures |
|---|---|---|
| Navigation | `nav-contact-accessible`, `nav-contact-inaccessible` | success / accessibility_barrier |
| Synthetic form | `form-request-accessible`, `form-request-inaccessible` | success / accessibility_barrier |
| Information retrieval | `info-hours-accessible`, `info-hours-inaccessible`, `info-hours-missing-information` | success / accessibility_barrier / not_observed |

Form values are synthetic sample text only. Never enter real personal data; the Scope Guard denies text that is not on the task's approved list.

#### Terminal statuses

`success`, `accessibility_barrier` (only when a probe confirms it, with evidence), `not_observed` (neither success nor a barrier could be established, for example the requested fact is absent or the keyboard evidence was insufficient), `policy_denied` (persona lacks a required capability), `scope_denied`, `timeout`, `step_limit`, `execution_error`, `cancelled`, and for AI runs only `planner_error` (the AI planner stopped without a valid decision - never a site result).

A persona that merely lacks a capability yields `policy_denied` - it is **never** reported as a site barrier or as success. A verified success is decided before any planner claim is considered, and a planner's claim that a required step was blocked counts only when the trace shows a denial of an action the task type needs, attempted with the task's own keys or sample text and with no permitted alternative (or a Scope Guard pre-flight refusal of the operation the task needs on that very control: typing into a required field, or activating the required link or submit button - typing into a button, or activating a text field, never counts).

Information-retrieval answers must equal the reviewed value **and** be the value a permitted accessibility-tree observation pairs with the requested label; the same text appearing elsewhere on the page is not enough. The record keeps the two apart: `observed.observed_fact` is what a permitted observation showed for the label (read by the verifier), and `observed.claimed_value` is the planner's answer, shown in the dashboard as a claim, not as evidence.

Keyboard barriers need evidence that does not depend on how the planner sequenced its actions:

- **Not keyboard reachable:** one unbroken, fully observed Tab cycle. Every Tab press is followed by a focus reading, nothing that can move focus (other keys, typing) happens in between, and the cycle ends on a stop it already recorded. Stops are identified by their position in the document, not by their label, so re-reading focus or two controls with the same name cannot fake a finished traversal. A viewport change restarts the cycle.
- **Not keyboard operable:** Enter and Space were each delivered while the trusted pre-flight read showed the probed control itself had focus, and the page state did not change.

Anything short of that ends as `not_observed`.

#### Actions: implemented vs unsupported

| Implemented | Return `UNSUPPORTED` today |
|---|---|
| `key_press`, `text_entry`, `viewport_configure` (width), `observe_aria_snapshot`, `observe_focus_state`, `observe_screenshot` | pointer actions, DOM focus/click, scroll, zoom, `observe_semantic`, `observe_visual_layout` |

#### API

| Method | Path | Notes |
|---|---|---|
| GET | `/api/tasks` | Catalog with scope, limits, limitations and planner readiness (`planner_modes`) |
| POST | `/api/task-runs` | Body `{"task_id": "...", "persona_id": "...", "planner_mode": "deterministic"}`; `planner_mode` is optional (`"ai"` opts in); nothing else is accepted; 1 KiB cap; one run at a time (429 if busy); AI without a ready provider → 503 |
| GET | `/api/task-runs?limit=` | Recent runs (1-50) |
| GET | `/api/task-runs/{run_id}` | Full record: outcome, counts, trace, evidence links |
| GET | `/api/task-runs/{run_id}/evidence/{evidence_id}` | Screenshot PNG (`no-store`); requires the persona **and** scope to have permitted screenshots |

Example:

```json
POST /api/task-runs
{ "task_id": "form-request-accessible", "persona_id": "keyboard" }
```

Expected: `success` after 10 trace steps (6 interactions, 4 observations, 0 denials). The same task as a `keyboard` persona without `text_entry` ends `policy_denied` with the denied attempt in the trace. In the dashboard use **Task runs**.

#### Evidence and retention

What is stored, where, and for how long:

| Data | Location | Contents | Limits | Retention |
|---|---|---|---|---|
| Task-run record | `task_runs` table in the SQLite file named by `DATABASE_PATH` (default `./scan_results.db`) | Task, persona snapshot, effective scope, decisions, trace, outcome, counts, planner mode and (AI runs) sanitized planner diagnostics. Typed text is stored only as a length (plus the value when it is one of the task's synthetic samples). No page HTML, prompts or model replies; observation summaries hold at most 300 characters of accessibility-tree text from the fixture. | 256 KiB per record; 200 trace events; ≤ 60 steps per run | **Kept until you delete it** |
| Screenshots | `EVIDENCE_DIR/<run_id>/<evidence_id>.png` (default `./evidence`) | Bounded PNG of the fixture page, only when the persona and the task scope both permit screenshots | ≤ 6 per run, ≤ 2.5 MB each | **Kept until you delete it** |

There is **no automatic pruning or expiry**, and no API to delete a run. To remove stored task runs, stop the app and delete the database file and the evidence folder (or delete individual run folders). Both locations are gitignored and must never be committed. The evidence endpoint serves a screenshot only while the stored record shows that the persona *and* the scope permitted it, and only for ids that exist in that run's own record.

Stored records are re-validated every time they are read. A row whose trace, counts, decisions or evidence disagree with each other (for example, tampered counts or a gap in the trace sequence) is treated as absent rather than shown. This is an integrity check against accidental corruption or casual edits, not protection against someone who can already modify the database and the code.

Generic scans keep their own evidence policy (see `retention_policy` in a scan report).

#### Security limitations (read before extending)

Task runs and the legacy scanner are for **local, single-user use** on `127.0.0.1`. The API has no authentication and must not be exposed to a network.

- **No OS-level sandbox.** Containment relies on Chromium + Playwright request/WebSocket interception, a CSP, a trusted init script, blocked service workers/downloads/popups, a `MAP * ~NOTFOUND` host-resolver backstop for redirect hops, and `--force-webrtc-ip-handling-policy=disable_non_proxied_udp` (without it a page script could send UDP to an arbitrary address through WebRTC; this was reproduced against a loopback listener and the flag stops it). A Chromium vulnerability is outside what these controls address.
- **Only reviewed fixtures are supported.** The Scope Guard decides from exact URLs and typed actions, but the trusted probes (focused-element facts, success checks) read the page's own DOM. A deliberately hostile fixture could try to mislead them, so never add fixtures from untrusted sources.
- **Task runs are offline-only.** External targets are refused, not discouraged. Authorized external-site runs would need a separate scope-approval design.
- **Unimplemented actions** (pointer, DOM focus/click, scroll, zoom, semantic and visual-layout observations) are denied as `UNSUPPORTED`, never partially performed.
- **Legacy scanner (generic scans of public URLs).** Public-URL validation is stricter in 0.4.0 (IPv6 embeddings, numeric hosts, ports, userinfo, mixed DNS answers) but still has a DNS-rebinding time-of-check window, and page scripts on public sites are untrusted. Scan only sites you own or are authorized to test.
- **Teardown is not time-bounded.** Browser and driver shutdown is shielded from cancellation (both task runs and the legacy scanner) but has no timeout, so a hung browser could keep a request open.
- **One task run at a time.** A second request while a run is active gets HTTP 429.
- **AI mode shares data with a third party.** Only the items listed under [AI planner](#ai-planner-opt-in-050) are sent, and only for runs where AI mode was explicitly chosen; the planner/executor boundary is in-process (see the AI planner limits).

### AI planner (opt-in, 0.5.0)

Checkpoint 6 lets a model plan task runs. The model can only **propose one step at a time**; the same executor, persona policy, Scope Guard and trusted verifier as a deterministic run decide what runs and what the result is. Deterministic planning stays the default, and AI mode never falls back to it silently.

#### Turning it on, and what is shared

1. Configure `GEMINI_API_KEY` in `synth-a11y/.env` (see [Optional Gemini](#optional-gemini-summary-persona-drafts-ai-task-planner)) and restart.
2. In **Task runs** choose **AI planner**, or send `"planner_mode": "ai"` to `POST /api/task-runs`.

Without a key, or with `AGENT_AI_DISABLED=1` or an invalid model id, an AI request is refused with HTTP 503 (`AI_PLANNER_NOT_CONFIGURED`, `AI_PLANNER_DISABLED`, `AI_PLANNER_MISCONFIGURED`) before any browser starts. Deterministic runs never read the key or build a provider. `/api/health` and `/api/tasks` report readiness, never the key.

| Sent to the provider (AI mode only) | Never sent |
|---|---|
| Task goal and user-visible details (destination label, the synthetic sample values with their field labels, or the requested fact label) | Task ids, fixture names or paths, expected results, the scripted strategy, success conditions, barrier rules |
| The persona's effective permissions and remaining budgets | Probe selectors, element identities, trusted pre-flight facts, local paths |
| Observations the executor returned after persona **and** scope approval: accessibility-tree text (link targets replaced by `[same-site page]` / `[other address]`) and focus readings | Screenshots (only their byte size), page HTML, real data, credentials, the API key (sent only as an HTTPS header) |

Requests go only to the reviewed endpoint `https://generativelanguage.googleapis.com/v1beta/models/<model>:generateContent`; the model id must match `[a-z0-9][a-z0-9.-]{0,63}`, so configuration cannot redirect them. The request uses Gemini structured output (`responseMimeType` + `responseSchema`), no tools, and one candidate. Thinking follows the model id: Gemini 2.5 Flash sends `thinkingBudget` 0, and Gemini 3 ids, including the default `gemini-3.5-flash-lite`, send `thinkingLevel` `MINIMAL`. The output cap adds 256 tokens when thinking shares that cap. There is no fallback to another model or provider.

#### Trust boundary

```
model provider ──reply text──► strict parser (size, JSON, duplicate keys, finite protocol)
                                  │ exactly one action, or a stop
                                  ▼
                   AI planner adapter (fixed reply-type → executor-action table)
                                  │ typed proposal; PlannerHandle stamps run id + sequence
                                  ▼
  TaskExecutor: budget → persona policy → Scope Guard → pre-flight → gateway → containment → trace
                                  │                                              │
                                  ▼                                              ▼
                 contained Chromium (offline fixture)            trusted verifier (independent probes)
                                                                                 │
                                                                                 ▼
                                                        validated record (SQLite) + local evidence
```

Model output is data only. It is never evaluated or imported, never used as a selector, URL or script, and cannot call tools. The system prompt tells the model that page text is untrusted, but that is defense in depth: the parser and the executor gates hold even when a model obeys instructions injected into a page (tested with a test double that follows injected text on an inert synthetic page).

#### Reply protocol

`{"kind": "action", "action": "key_press", "key": "Tab"}`, `text_entry` (`text`), `viewport_configure` (`viewport_width` only), `observe_aria_snapshot`, `observe_focus_state`, `observe_screenshot`, or `{"kind": "stop", "stop_reason": "...", "answer": "..."}` with `answer` only for `answer_found`. Rejected before anything runs: extra or unknown fields, nulls, nested objects, duplicate keys, NaN/Infinity, wrong types (`"320"`, `true`), out-of-range values, unsupported actions (pointer, DOM, scroll, zoom, navigation), unknown keys or stop reasons, action+stop mixtures, fenced or trailing text, malformed Unicode (such as lone surrogates), replies over 2 KB. Other provider output is untrusted too: a failure code that is not a stable code becomes `PROVIDER_UNEXPECTED_ERROR`, and implausible token counts (negative, non-integer, above 10 million) are recorded as not reported. A model cannot supply a run id, sequence, persona, scope, budget, URL, selector or success flag. An optional one-line `rationale` is length-checked and then discarded.

#### Budgets and endings

The 0.4.0 task limits are unchanged and include provider latency: 20 s elapsed per run, 40 steps, 25 interactions, 30 observations, 4 denied attempts. Provider limits only add to them: 30 calls; per decision one retry for a transient error and one repair for an invalid reply (2 retries and 3 repairs per run at most); 10 s per call, cut to the run's remaining time; 32 KB requests; 256 output tokens; 64 KB responses. Each request carries the last 12 steps (only the newest two accessibility-tree texts in full, older ones marked as omitted) plus a cumulative `run_summary`, so pruning never erases progress. An observation cut at 4,000 characters, including after link redaction, is marked `truncated`. A planner that repeats an identical step three times, or learns nothing new for 12 steps, is stopped; ordinary Tab-and-read traversals and typing different sample values do not trigger this.

| How the run ends | Status |
|---|---|
| The model stops | normal verification: `success`, `accessibility_barrier`, `policy_denied` / `scope_denied`, or `not_observed` |
| Provider error, invalid replies after the repair, call budget, no progress | `planner_error` with a stable code (for example `PROVIDER_RATE_LIMITED`, `PLANNER_INVALID_OUTPUT`, `PLANNER_NO_PROGRESS`) |
| The run's own time runs out while planning | `timeout` (`PLANNER_TIME_LIMIT`) |
| Executor budget, containment or browser failure | as in 0.4.0 (`step_limit`, `scope_denied`, `timeout`, `execution_error`) |
| Cancellation during a provider call or an action | `cancelled`, recorded once; an action still in flight is never reported as done (a cancellation that arrives while the record is being saved takes effect after the complete record is written) |

A planner failure is never a website result, and it is terminal: a run whose planner did not finish is not reported as success or as a barrier, even if the page happened to reach the goal state.

#### Stored AI metadata

Task-run schema **1.1** is additive: `planner_mode` (`deterministic` or `ai`) and, for AI runs only, `agent`: provider and model labels, provenance (`live_provider`, or `injected_test_double` for in-process test doubles and mocked transports), how the planner ended, the model's stop claim (shown as advisory), counts of calls, retries, repairs, rejected replies, provider errors and interrupted calls, provider-reported token usage (null when not reported; not a cost figure) and the budget in force. Prompts, planner inputs, raw replies, rationales, headers, keys and reasoning text are never stored. Schema 1.0 records from 0.4.0 still load and display as deterministic runs. As before, records are validated on write and on every read; AI metadata that does not add up (for example calls that do not match decisions, or AI metadata on a deterministic run) makes the row count as absent.

#### What the tests show - and what they do not

Automated tests never call a live provider. AI-mode tests use test doubles (`synth-a11y/tests/ai_fakes.py`, not reachable through the API) and the real Gemini adapter on a mocked HTTP transport. On 2026-11-29 the offline matrix was 21/21 for the deterministic planner and 21/21 for the observation-driven test double, on the seven reviewed tasks and three built-in profiles. The same double completed three layout variants where the scripted planner returned `not_observed`. This shows the integration and the guards work. **It does not measure what a real model can do.**

A separate keyboard-only live sample, one attempt each for the same seven tasks on `gemini-3.5-flash-lite`, is historical Checkpoint 9 evidence. It was not repeated for 1.0.0. Exact status agreement with the frozen reference was **5/7** attempts. Excluding the provider failure, agreement was **5/6**. Two attempts were verified `success`, two were verified `accessibility_barrier`, two were `not_observed` (one of those matches the missing-information reference), and one was `planner_error`. Accessible navigation stayed `not_observed` (`TARGET_NOT_REACHED_UNCONFIRMED`) and is inconclusive. Inaccessible navigation ended `planner_error` / `PROVIDER_SERVER_ERROR` and was not rerun. Conditional barrier detection on the four runs that finished `success` or `accessibility_barrier` was TP=2, TN=2, FP=0, FN=0, so precision and recall are 1.0 **on that subset of 4 only**, not on all 7 attempts.

That sample sent **74** evaluation calls. The provider reported 72,077 input tokens, 2,861 output tokens, and 74,938 total tokens. There were 3 provider errors and 2 retries, and no policy or scope denials. No cost was reported. Thinking-token counts were absent from the responses, which does not prove they were zero. An earlier successful smoke was separate: 2 calls and 1,301 reported total tokens. An earlier `gemini-2.5-flash` smoke returned HTTP 404 and is not part of the scored 7. AI Studio showed 76 requests for 3.5 Flash-Lite, including the smoke; that screenshot corroborates account usage and is not task-level proof.

The live sample used a 210 second run ceiling, a 20 second per-call window, and a 12 request/minute pace. Catalog defaults stay 20 seconds per run and 10 seconds per call, with a 0.5 second rate-limit backoff. `POST /api/task-runs` accepts only `task_id`, `persona_id`, and optional `planner_mode`. It cannot set those research timings. Active provider time and pacing wait were recorded separately when the harness measured them. The first two live task-run traces were not persisted and cannot be reconstructed; their summary rows stay. Five later attempts have traces. Those files are private and are not in this repository.

Repeat the offline matrix with a labels file you have already checked, and a new empty output folder:

```powershell
cd synth-a11y
$env:GEMINI_API_KEY = ''
.\.venv\Scripts\python.exe scripts\evaluate_offline.py matrix --labels PATH --output PATH
```

`--live` stops before any provider call. `inspect` records keyboard and aria-snapshot probes and does not score them.

#### Limits of the AI planner

- The boundary between planner code and the executor is an API boundary inside one Python process, not memory isolation or a sandbox against malicious Python. The untrusted part is the model's output, which is handled purely as data; planner code is reviewed like the rest of the app.
- Reviewed offline fixtures only. The AI planner does not make external sites safe to automate, and external task runs are still refused.
- Provider latency counts toward the run budget, so slow live responses can end a run as `timeout`. Catalog tasks stay at 20 seconds and the public planner budget stays at 10 seconds per call. The paced live sample used a 210 second ceiling and a 20 second per-call window so a 12 request/minute pace could finish a 30-call run. That change lived in the private harness, which copied the task limits in process. Persona policy, the Scope Guard, and the verifier do not change with that ceiling.
- The dashboard does not add a job queue, cancellation, or a live step stream. v1.0.0 does not add an installer, a container deployment, or a public service.

#### Planner boundary (audited, applies to both planners)

- The handle's public surface is exactly `act`, `persona_allows`, `task` and `persona`. The AI planner builds its model input from a whitelisted brief, not from the full task definition.
- Nothing reachable through the public attributes of the handle, its results or its observations is a page, context, browser, gateway, executor, sandbox, probe or fixture-site object (tested), and the agent package imports nothing from the browser, executor, storage or database layers (tested).
- `act` supplies the run id and sequence itself; any unknown parameter makes a proposal invalid before any decision layer runs.
- Keyboard barriers are judged from the executed trace and trusted element identity, so an arbitrary action sequence cannot manufacture one (adversarial sequences are tested).

### Accessibility engine (unchanged core from 0.2.0)

- **Legacy DOM heuristics** - labels, alt text, headings, custom controls
- **axe-core 4.14.1** - vendored offline (MPL-2.0); see `synth-a11y/THIRD_PARTY_NOTICES.txt`
- **WCAG mapping** - conservative tag mapping; **not** certification
- **Keyboard / semantics / reflow / evidence** - same Checkpoint 3 probes
- **Report schema** - still **2.0** (additive `persona_selection` field only)

### What is in this repository

```
README.md                      Project overview (this file)
.gitignore                     Ignore rules for local/private files
docs/                          GitHub Pages landing site
synth-a11y/                    App (FastAPI, Playwright, personas, task runner + Scope Guard, opt-in AI planner, results reporting, axe vendor, dashboard, tests)
synth-a11y/THIRD_PARTY_NOTICES.txt
User_Stories.md                User stories and use cases
Design_Diagrams/               Design D0, D1, and D2
Requirements_Document.md       Requirements, version 1.2
Technical_Specification.md     Technical specification, version 1.3, traces to requirements version 1.2
Test_Plan.md                   Test and validation plan
Tasklist.md                    Task list
Planning/                      Milestones, timeline, effort, WBS, and risks
```

#### Documentation index

These links are paths in this checkout. They are not a claim that every file is already on the public repository.

- [User stories](User_Stories.md)
- [Design D0](Design_Diagrams/D0_High_Level_Design.md)
- [Design D1](Design_Diagrams/D1_Detailed_Design.md)
- [Design D2](Design_Diagrams/D2_Detailed_Design.md)
- [Requirements Document](Requirements_Document.md), version 1.2
- [Technical Specification](Technical_Specification.md), version 1.3, which cites Requirements Document version 1.2
- [Test and Validation Plan](Test_Plan.md)
- [Ethics and Responsible-Use Statement](Ethics_Statement.md)
- [Third-party attribution](NOTICE)

Design figures stay in `Design_Diagrams/` and are linked, not copied into the requirements or the specification.

### Results reporting (0.6.0, shown in the 1.0.0 dashboard)

Checkpoint 7 turns stored scan reports and task-run records into a reproducible results report (report schema **1.0**, separate from scan schema 2.0 and task-run schema 1.1). Checkpoint 8 displays that report and adds a bounded read-only list of saved snapshots. It does not change dedup, priority, or metric rules.

#### Workflow

1. Run scans and/or offline task runs as before (deterministic default, optional AI planner).
2. Open **Results** on the dashboard, or call the reporting API.
3. Select explicit stored scan ids and task-run ids (bounded: 20 scans, 50 runs).
4. Choose **Generate and save report**. The page stores that snapshot and exports only that snapshot. Changing the checkboxes disables export until you save again. History can reopen the same snapshot; a stale membership returns HTTP 409 and is not rebuilt.

#### Endpoints

| Method | Path | Role |
|---|---|---|
| `POST` | `/api/reports/generate` | Build a report from a selection (read-only; `persist` optional) |
| `POST` | `/api/reports` | Same as generate; use `persist: true` to store an immutable snapshot |
| `GET` | `/api/reports?limit=` | Recent saved reports as metadata only (1-30). Does not rebuild a report |
| `GET` | `/api/reports/{id}` | Load a saved snapshot (fails closed if membership is stale) |
| `POST` | `/api/reports/export` | Export JSON / HTML / CSV for a selection (API clients; the dashboard uses the saved-snapshot route) |
| `GET` | `/api/reports/{id}/export` | Export a saved snapshot |

#### Metric definitions

- **Task completion rate** = independently verified `success` / all selected attempted runs. Empty denominator → unavailable (not 0%).
- Optional **success among evaluable** = success / (success + accessibility_barrier + not_observed), labeled separately; errors and restrictions are not silently dropped from the primary rate.
- Outcome counts include every terminal status. `policy_denied`, `scope_denied`, `timeout`, `step_limit`, `planner_error`, `cancelled`, `execution_error` and `not_observed` are outcomes, not accessibility violations.
- Barrier precision and recall use only rows whose reference and observed status are both `success` or `accessibility_barrier`. Everything else is excluded and named. Those rates are not the overall agreement rate.
- Planner provenance cohorts (`deterministic`, `injected_test_double`, `live_provider`) are separate. Test doubles are never labeled as live AI performance.

#### Dedup, priority and linkage

- Dedup identity: structured JSON over `kind`, `engine`, `rule_id`, `page_key` (path plus the raw query, fragment dropped; parameter order and encoding are kept), and `target_digest` (SHA-256 of the full selector/barrier target - never a truncated selector). Title, severity or WCAG tags alone never merge rows. Uncertain targets stay distinct. Legacy and axe engines stay separate. Differently ordered query parameters stay different pages unless you have evidence they mean the same request.
- Priority tiers (distinct from severity): **P1** verified task barriers; **P2** serious+WCAG or scans with a **confirmed** evidence-supported barrier association; **P3** serious without WCAG or moderate+WCAG; **P4** other confirmed; **PU** unknown. `possible` associations do not upgrade priority. AI claims never upgrade priority.
- Issue↔barrier links require compatible page identity plus related semantics; shared evidence can raise a link to `confirmed`, otherwise `possible`, `no_link` or `insufficient_evidence`. Co-occurrence is not causal proof. CP3 demo fixtures and CP5/6 task fixtures typically do not share page identity.

#### Exports and import

- JSON includes schema/provenance/selection/findings/groups/priorities/associations/outcomes/metrics/limitations and evidence API references (no filesystem paths, secrets, prompts, raw provider replies or screenshot bytes).
- HTML is self-contained, escaped, CSP `default-src 'none'` with inline styles only.
- CSV neutralizes spreadsheet formula injection and quotes multiline cells.
- **Findings import is deferred** - no required import format is specified for Checkpoint 7; only verified local observations are ranked.

#### Offline reproducibility

Reporting aggregates existing stored records and reviewed fixtures. Automated tests cover normalization, dedup/priority/links, metrics/comparisons, export safety, API bounds and an end-to-end offline sample. The Checkpoint 9 offline matrix is the measured test-double and deterministic result (21/21 and 21/21). The live keyboard sample is a separate cohort and is not a test-double result. Older saved reports keep the `app_version` they were generated with.

### Current capabilities

- Real Chromium page load with legacy heuristics + vendored axe-core
- Structured persona library with policy validation
- Optional constrained AI persona **drafts** (review before use)
- Deterministic persona-constrained task runs on offline fixtures (navigation, synthetic form, information retrieval) with Scope Guard, independent verification, and stored traces
- Opt-in AI planner for the same task runs (provider-agnostic interface, Gemini adapter, strict one-step protocol, bounded budgets, `planner_error` status, sanitized diagnostics). One keyboard live sample is recorded above. It is not a general measure of model reliability.
- Local dashboard for scan setup, persona review, task runs, evidence, comparisons, history, and snapshot export
- Comparative results reporting over stored scans and task runs (dedup, priority, linkage, metrics, comparisons, recommendations, JSON/HTML/CSV export)
- Keyboard Tab/Shift+Tab probes and fixture activation checks
- Narrow-viewport overflow checks (640px and 320px)
- SQLite scan history + persona library + task-run + results-report persistence + JSON download + local evidence
- Optional Gemini summary of issue categories (if `GEMINI_API_KEY` is set)

### Responsible use

Only scan sites you own or are authorized to test. Do not use real credentials, payment flows, or sensitive private data. Findings are limited automated heuristics for further investigation - **not** WCAG certification. Do not treat synthetic personas as simulations of real people with disabilities.

### Release record

Annotated tag `v1.0.0` points at commit `022d6b7` (29 November 2026). In this checkout, `main` is `0ad1f12`, which adds the two professional biographies after that tag. Application files under `synth-a11y/` match the tagged tree. The tag marks the local prototype. It is not a hosted deployment and not a WCAG certification. There is still no project-wide license file. Vendored axe-core 4.14.1 remains MPL-2.0. Scan schema 2.0, task-run schema 1.1, and report schema 1.0 are the schemas this report describes.
