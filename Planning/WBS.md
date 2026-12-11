# Work Breakdown Structure

Synth A11y. Tejas Ghodke and Sarvesh Pol. CS 5001.

The breakdown has two levels: a phase, then a work package that holds one task. Every task identifier appears once, with the same statement and the same owner. Package order is a grouping. The start order is the Depends on column in Table 1.

| Phase | Work package | Task ID | Task statement | Primary owner |
| --- | --- | --- | --- | --- |
| A. Foundations | WP-A1 Results Store | T8 | Persist scans, personas, task runs, and reports in one local SQLite file. | Sarvesh Pol |
| A. Foundations | WP-A2 Persona Library | T6 | Develop built-in, custom, and draft personas and the action-policy decision. | Sarvesh Pol |
| A. Foundations | WP-A3 Scope Guard | T7 | Refuse a task target or action that leaves the approved fixture scope. | Tejas Ghodke |
| B. Pipelines | WP-B1 Accessibility Scanner | T9 | Scan one authorized page or one local demo fixture without running a persona task. | Tejas Ghodke |
| B. Pipelines | WP-B2 Persona Task Runner | T2 | Develop bounded execution of one reviewed fixture task under one active persona. | Tejas Ghodke |
| C. Operator surface | WP-C1 Findings Prioritizer | T3 | Rank stored findings so a confirmed task barrier stays distinct from other outcomes. | Sarvesh Pol |
| C. Operator surface | WP-C2 Test Setup Portal | T1 | Develop loopback dispatch for scan, persona, task-run, and report requests. | Tejas Ghodke |
| C. Operator surface | WP-C3 Report Dashboard | T4 | Present scan results, task-run results, and saved reports in the local page. | Sarvesh Pol |
| D. Integration and limits | WP-D1 Integration and glue | T5 | Integrate the scan, task, and report paths in one local process. | Tejas Ghodke |
| D. Integration and limits | WP-D2 Limit checks | T10 | Validate address limits, fixture refusals, and optional model failures. | Sarvesh Pol |
