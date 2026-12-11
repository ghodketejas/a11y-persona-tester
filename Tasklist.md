# Task List

**Synth A11y**

CS 5001 Senior Design Project I, University of Cincinnati

Tejas Ghodke and Sarvesh Pol, Computer Science

Project week 1 is the week of 9 September 2026.

Plan target for this packet: 28 October 2026, 11:59 pm.

We are Tejas Ghodke and Sarvesh Pol, Computer Science, University of Cincinnati. Our project is Synth A11y, a local prototype for synthetic accessibility checks. This packet is our task list, milestone list, timeline, effort matrix, work breakdown structure, and risk register for CS 5001.

Project week 1 is the week of 9 September 2026. Later weeks count from the Monday of that week. The weeks and percents in this plan are our planning estimates. They are not a log of hours we have already worked. Release v1.0.0 is the tagged local prototype on 29 November 2026.

## 1. Task list

We each lead five tasks, and we set the weights so the planned workload is equal. Tejas Ghodke leads the portal (C1), the task runner (C3), the scope guard (C4), the scanner (C8), and integration. Sarvesh Pol leads the persona library (C2), the results store (C5), the findings prioritizer (C6), the dashboard (C7), and the limit checks. Scanning and guarded task execution sit with Tejas. Personas, reporting, and the dashboard sit with Sarvesh.

On every task the lead holds 60 percent and the other of us holds 40 percent for review. Each statement below is one verb-first outcome, names one module, and has one primary owner. The same sentence, module, and owner appear in the timeline, the effort matrix, and the work breakdown structure.

The sentences below are the canonical task statements.

T1. Develop loopback dispatch for scan, persona, task-run, and report requests. (Module: C1 Test Setup Portal). Owner: Tejas Ghodke.

T2. Develop bounded execution of one reviewed fixture task under one active persona. (Module: C3 Persona Task Runner). Owner: Tejas Ghodke.

T3. Rank stored findings so a confirmed task barrier stays distinct from other outcomes. (Module: C6 Findings Prioritizer). Owner: Sarvesh Pol.

T4. Present scan results, task-run results, and saved reports in the local page. (Module: C7 Report Dashboard). Owner: Sarvesh Pol.

T5. Integrate the scan, task, and report paths in one local process. (Module: Integration and glue). Owner: Tejas Ghodke.

T6. Develop built-in, custom, and draft personas and the action-policy decision. (Module: C2 Persona Library). Owner: Sarvesh Pol.

T7. Refuse a task target or action that leaves the approved fixture scope. (Module: C4 Scope Guard). Owner: Tejas Ghodke.

T8. Persist scans, personas, task runs, and reports in one local SQLite file. (Module: C5 Results Store). Owner: Sarvesh Pol.

T9. Scan one authorized page or one local demo fixture without running a persona task. (Module: C8 Accessibility Scanner). Owner: Tejas Ghodke.

T10. Validate address limits, fixture refusals, and optional model failures. (Module: Cross-component limit checks). Owner: Sarvesh Pol.

| Task ID | Task statement | Module | Primary owner |
| --- | --- | --- | --- |
| T1 | Develop loopback dispatch for scan, persona, task-run, and report requests. | C1 Test Setup Portal | Tejas Ghodke |
| T2 | Develop bounded execution of one reviewed fixture task under one active persona. | C3 Persona Task Runner | Tejas Ghodke |
| T3 | Rank stored findings so a confirmed task barrier stays distinct from other outcomes. | C6 Findings Prioritizer | Sarvesh Pol |
| T4 | Present scan results, task-run results, and saved reports in the local page. | C7 Report Dashboard | Sarvesh Pol |
| T5 | Integrate the scan, task, and report paths in one local process. | Integration and glue | Tejas Ghodke |
| T6 | Develop built-in, custom, and draft personas and the action-policy decision. | C2 Persona Library | Sarvesh Pol |
| T7 | Refuse a task target or action that leaves the approved fixture scope. | C4 Scope Guard | Tejas Ghodke |
| T8 | Persist scans, personas, task runs, and reports in one local SQLite file. | C5 Results Store | Sarvesh Pol |
| T9 | Scan one authorized page or one local demo fixture without running a persona task. | C8 Accessibility Scanner | Tejas Ghodke |
| T10 | Validate address limits, fixture refusals, and optional model failures. | Cross-component limit checks | Sarvesh Pol |
