# Synth A11y

**AI-Driven Synthetic User Testing Platform**

CS 5001 Senior Design Project I, University of Cincinnati

## Team

- Tejas Ghodke, Computer Science, ghodketg@mail.uc.edu. [Professional biography](Bios/tejas-ghodke.md)
- Sarvesh Pol, Computer Science, polsr@mail.uc.edu. [Professional biography](Bios/sarvesh-pol.md)
- Faculty advisor: Renkai Ma, Assistant Professor, School of Information Technology, mark@ucmail.uc.edu.

**Topic area.** Software engineering, web accessibility and AI-assisted synthetic user testing.

**Project description.** Synth A11y combines browser-based accessibility scans of authorized pages with separately verified tasks on reviewed fixtures. Three constrained interaction profiles and an optional AI planner support local investigation of possible barriers.

## Initial project proposal

### Objectives

1. Investigate whether constrained synthetic accessibility personas can provide additional task-level evidence alongside rule-based accessibility checks.
2. Build a local prototype that keeps generic rule scans and persona-governed task runs as separate workflows.
3. Study keyboard-only use, an approximation of screen-reader-compatible interaction, and low-vision needs on ordinary tasks such as finding information and completing a form.
4. Produce evidence a reviewer can inspect, with claims limited to what the check or the task trace supports.

### Planned approach

The team plans to combine browser automation, a vendored rules library (axe-core), persona policies that allow or deny actions, optional AI assistance, and a local reporting view. Deterministic task steps are the default. AI planning and AI persona drafts stay off unless someone explicitly opts in, and generated persona drafts are not treated as active until a person accepts them.

Generic scans may attach persona names as metadata. That metadata does not change how the rule scan runs. A persona task run is a separate attempt to complete one defined task under that persona's limits.

The planned product is a local prototype. The public GitHub Pages site is a static landing page, not a hosted application. The plan does not include a human participant study, real assistive technology, production hosting, or a claim of WCAG certification. Personas approximate selected interaction constraints. They do not simulate actual disabilities, and they do not validate every accessibility requirement.

Evaluation is limited to authorized pages and synthetic fixtures, using synthetic sample text only.

## Project description

### (a) Project abstract and problem statement

Automated accessibility checks can identify possible violations. They do not necessarily establish whether a user can complete a task under particular interaction constraints. Synth A11y is a senior design investigation of that gap. The prototype pairs rule-based checks with separate, persona-governed task attempts and records the evidence from both.

### (b) Inadequacy of current solutions

Rule-based checks, including scans that use a library such as axe-core, report possible failures of technical rules. A list of those findings does not, by itself, show whether a defined task can be finished when interaction is constrained (for example, keyboard only). Manual review with real assistive technology and real participants can address that question. This project does not conduct that kind of study, and it does not claim to replace it.

### (c) Technical background

The implementation uses Python, FastAPI, Playwright, SQLite, HTML/CSS/JavaScript, vendored axe-core, and an optional Gemini API. The app runs locally. Built-in persona profiles cover keyboard-only use, a screen-reader-compatible interaction approximation based on accessibility semantics rather than a real screen reader, and low-vision needs. Persona policy can deny an action before it reaches the browser. Task success is checked separately from the planner's claim. Optional AI support is opt-in. Tests are not a certification, and a test double is not a live model result.

### (d) Team approach to the problem

The team of two will keep the investigation bounded. Rule scans and persona task runs stay separate. Reports should distinguish a possible rule violation, a verified task outcome, an inconclusive result, and a case where the persona was not allowed to attempt the action. The prototype stays local. Claims stay inside what the evidence shows: not disability simulation, not real assistive technology, and not WCAG certification.

The owner confirms overall responsibility and contribution of 50% for Tejas Ghodke and 50% for Sarvesh Pol. That figure is overall. It is not a log of hours, and it does not assign particular past tasks or design components.

## Current implementation and verified software history

This section records verified software history. It is not the initial Canvas team-formation text. Course milestones and actual release history are different records. Nothing here is a claim that Assignment 2 was submitted on its original course date.

Version **1.0.0** (Checkpoint 10, merged as pull request #9 at `022d6b7`; post-merge CI run `46335651760` succeeded with 833 tests and 1 warning on Linux; annotated tag `v1.0.0`; release https://github.com/ghodketejas/a11y-persona-tester/releases/tag/v1.0.0) is the same local prototype. It is not a hosted app. Scan schema 2.0, task-run schema 1.1, and report schema 1.0 stay compatible.

Version **0.9.0** (Checkpoint 9, merged as pull request #8 at `44376b7`; post-merge CI run `46330200057` succeeded with 831 tests and 1 warning on Linux) records offline benchmarks for the seven reviewed tasks and three built-in profiles. Deterministic and injected test-double runs matched the reference labels on all 21 cells each. A keyboard-only live run with `gemini-3.5-flash-lite` covered all seven tasks: five matched the reference, accessible navigation was inconclusive, and inaccessible navigation ended on a provider server error. Report page identity keeps raw query order and encoding. That live sample was not repeated for 1.0.0.

Version **0.7.0** (Checkpoint 8, merged as pull request #7 at `89c1719`; post-merge CI run `46317587321` succeeded with 820 tests on Linux) makes the existing scan, persona, task, and comparative-report workflows usable from the local dashboard. It adds a bounded list of saved reports.

Version **0.6.0** (Checkpoint 7, merged as pull request #6 at `004f777`; post-merge CI run `46306949067` succeeded with 813 tests on Linux) adds evidence-grounded comparative reporting over stored scans and task runs: deduplicated findings, transparent priorities, issue-to-barrier associations when evidence supports them (confirmed links only raise priority), explicit completion metrics, matched persona/planner comparisons, remediation recommendations and safe JSON/HTML/CSV exports. Reporting is read-only and does not launch browsers or model providers. Findings import is deferred.

Version **0.5.0** (Checkpoint 6, merged via PR #5 at `f3554d5`) added an opt-in AI planner: a provider-agnostic interface with a Gemini adapter, a strict one-step protocol, and an observe-plan-validate-execute loop through the same persona policy, Scope Guard and executor as the scripted planner. Deterministic planning remains the default. Automated tests use test doubles and a mocked transport only; live Gemini behaviour has not been verified yet. No external sites are exercised. Screen-reader operation remains an approximation (aria_snapshot / semantics), not real assistive technology. Results are an accessibility-testing approximation, not disability simulation and not WCAG certification.

The Checkpoint 6 sentences above describe that version, including the note that live Gemini behavior had not been verified then. The 0.9.0 paragraph records a later keyboard-only live sample. That sample was not repeated for 1.0.0, and it is not a general verification of every live Gemini behavior.

## Technologies

Python, FastAPI, Playwright, SQLite, HTML/CSS/JavaScript, vendored axe-core, and optional Gemini API.

## Repository

https://github.com/ghodketejas/a11y-persona-tester
