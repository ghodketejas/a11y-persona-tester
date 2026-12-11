# Run Sheet

Team Oral Presentation

Tejas Ghodke and Sarvesh Pol

Computer Science, University of Cincinnati

CS 5001 Senior Design Project I

Synth A11y

The ten-minute talk includes ten content slides and a short closing. Slide Show advances from the demo on slide 10 to Thank you on slide 17. Slides 11 through 16 are hidden backup material for questions.

## 1. Speaking roles

Either teammate can open as Presenter A. Alternate on successive visible slides. The timing plan gives each presenter five minutes.

Sarvesh Pol keeps time. Tejas Ghodke checks the embedded demo and the offline copy. The Q&A owners are listed in Section 4.

## 2. Slide timing

| Slide | Title | Speaker | Start | Seconds | Cue | Hand-off |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Synth A11y | Presenter A | 00:00 | 50 | Problem and purpose | First, a quick introduction to our team. |
| 2 | Team and faculty advisor | Presenter B | 00:50 | 45 | Team and advisor | Here is the scope we set for the project. |
| 3 | Project abstract | Presenter A | 01:35 | 65 | Compare two shop scans | Our four user stories explain how those two kinds of evidence get into a report. |
| 4 | User stories and system design | Presenter B | 02:40 | 75 | Three paths and four stories | Three constraints shaped those design choices. |
| 5 | Major project constraints | Presenter A | 03:55 | 55 | Ethics, scope and cost | We tested the release against those boundaries. |
| 6 | What the tests showed | Presenter B | 04:50 | 65 | Automated and live results | That leaves a short list of things we want to finish before Expo. |
| 7 | What’s ready for Expo? | Presenter A | 05:55 | 50 | Ready for Expo | Here is how we’d build on that release next semester. |
| 8 | Our plan for next semester | Presenter B | 06:45 | 50 | Spring usability trial, repair view and retest | Our existing division of work gives us a starting point for that plan. |
| 9 | Division of work | Presenter A | 07:35 | 65 | Planned 50/50 split | Here is the same keyboard task on the two versions of Maple Library. |
| 10 | Can a keyboard reach Contact? | Presenter B | 08:40 | 65 | Play the 48-second demo | That’s the example we’ll build on next semester. |
| 17 | Thank you | Presenter A | 09:45 | 15 | Invite questions | What questions do you have for us? |
|  | Timed talk | Both | 10:00 | 600 | 11 visible slides | Q&A begins |

## 3. Spoken notes

### Slide 1

Speaker: Presenter A  
Seconds: 50  
Start: 00:00  
Role in the 10-minute talk.

Spoken:  
A rule scan can list possible failures on a page. Imagine opening a library website where the Contact link is right there on the screen. It works with a mouse. Can someone using only a keyboard reach it and open the same page? That question is why we built Synth A11y. Our goal is specific. We give a local operator saved evidence of possible barriers on one authorized page, a separately verified outcome for one defined task under one constrained interaction profile, and a report that keeps verified barriers, inconclusive results, and tool failures distinct. We’ll come back to that Contact link in the demo.

Handoff: First, a quick introduction to our team.

Sources: Requirements_Document.md, section 2. User_Stories.md profile limits.

### Slide 2

Speaker: Presenter B  
Seconds: 45  
Start: 00:50  
Role in the 10-minute talk.

Spoken:  
Our team is Tejas Ghodke and Sarvesh Pol. We are both Computer Science students at the University of Cincinnati. Our faculty advisor is Professor Renkai Ma, Assistant Professor in the School of Information Technology. The slide lists our university addresses if anyone would like to follow up. We recently presented the prototype to Professor Ma. The demo follows a page scan, a keyboard task, and the report that connects each result to the evidence we kept. Those same examples are in today’s presentation.

Handoff: Here is the scope we set for the project.

Sources: Bios/tejas-ghodke.md, Bios/sarvesh-pol.md, Project-Description.md, and the team’s advisor presentation.

### Slide 3

Speaker: Presenter A  
Seconds: 65  
Start: 01:35  
Role in the 10-minute talk.

Spoken:  
Synth A11y is a local loopback prototype. It gives one operator saved evidence of possible barriers on one authorized page, a separately verified outcome for one defined task under one constrained interaction profile, and a report that keeps the result classes distinct. A generic scan and a persona task run stay separate. Built-in profiles approximate keyboard, screen-reader, and low-vision constraints. Optional AI stays off unless we opt in. The two shop scans illustrate what those words mean. We kept the settings the same. The scanner returned fourteen finding rows for the inaccessible version and zero for the accessible version. Zero means these checks found nothing on that run. We still need a separate task to find out whether someone can reach a particular control.

Handoff: Our four user stories explain how those two kinds of evidence get into a report.

Sources: Requirements_Document.md, section 2 and CON-01. README, scope and validation limits. Saved demo shop scan results.

### Slide 4

Speaker: Presenter B  
Seconds: 75  
Start: 02:40  
Role in the 10-minute talk.

Spoken:  
Four stories set the scope. US-01 asks us to save evidence from a page we are authorized to test. US-02 asks whether one defined task finishes under one profile, with a verified outcome. US-03 asks the report to keep a verified barrier, an inconclusive result, and a tool failure apart. US-04 asks a task to stay on the approved fixture and to be refused when it would leave. The portal starts three paths. The scanner saves its findings in SQLite. The profile labels a scan and limits which actions a task can try. On the task path, the Persona Library and Scope Guard both have to allow a step before the browser acts. A separate verifier checks what happened. On the report path, the Findings Prioritizer reads the saved evidence and the dashboard displays the result. An optional AI planner may propose the next step. The same local checks still decide whether it can run.

Handoff: Three constraints shaped those design choices.

Sources: User_Stories.md US-01 through US-04. Design D0 component table. D1 covers C3, C4, and C5. D2 covers C1, C2, C6, C7, and C8.

### Slide 5

Speaker: Presenter A  
Seconds: 55  
Start: 03:55  
Role in the 10-minute talk.

Spoken:  
Three constraints from our essay shaped the design. Ethically, the built-in profiles approximate keyboard, screen-reader, and low-vision constraints. Only a person can tell us about their own experience, so we describe exactly what the browser observed. For security, a task run accepts only the seven reviewed fixtures. The persona policy and the scope guard both have to allow a step before the browser acts. A generic scan is a separate check of an authorized page. Economically, we use local, free tools. Deterministic planning needs no API key. An opt-in task run stops at thirty model calls, and each catalog task stops at twenty seconds. Records stay on the machine until the operator deletes them.

Handoff: We tested the release against those boundaries.

Sources: Constraints_Essay.md. Requirements CON-01 through CON-08. Ethics_Statement.md retention and license sections. Design D2 records the scan address gap. D0 I6 distinguishes the empty API body from the empty UI selection.

### Slide 6

Speaker: Presenter B  
Seconds: 65  
Start: 04:50  
Role in the 10-minute talk.

Spoken:  
The prototype we are showing is local release 1.0.0. The release CI run passed 833 tests and recorded one warning. Offline, seven tasks and three profiles make 21 pairs. Deterministic runs matched the reference on 21 of 21, and the test double also matched on 21 of 21. An expected barrier also counts as a match. In a separate historical live Gemini sample, five of seven keyboard attempts matched the reference. Accessible navigation stayed inconclusive, and inaccessible navigation ended on a provider error. We did not repeat that sample for the release, and the first two live traces were not saved. On December 8 we ran all 42 course cases. Forty-one passed. The remaining dashboard timing check used an automated browser and still needs a human trial.

Handoff: That leaves a short list of things we want to finish before Expo.

Sources: README section on what the tests show. Project-Description.md release 1.0.0 paragraph, CI run 46335651760, commit 022d6b7. Test_Plan.md status column.

### Slide 7

Speaker: Presenter A  
Seconds: 50  
Start: 05:55  
Role in the 10-minute talk.

Spoken:  
Release 1.0.0 already does the three parts of the goal. It scans an authorized page, verifies a scoped task, and keeps the result classes apart in a saved report. The excerpt on the right is an optional Gemini summary from the shop we scanned. It grouped the missing image description and unlabeled fields for a reader deciding where to start. The scanner had already saved those observations. Our remaining work includes timing a human dashboard trial and settling the ethics and licensing decisions. We have presented the prototype to our advisor and are waiting for his feedback.

Handoff: Here is how we’d build on that release next semester.

Sources: Test_Plan.md, Ethics_Statement.md, and the saved demo shop scan with its optional Gemini summary. Advisor feedback is pending.

### Slide 8

Speaker: Presenter B  
Seconds: 50  
Start: 06:45  
Role in the 10-minute talk.

Spoken:  
We’d start next semester by sitting down with someone who hasn’t used the dashboard. Can they find the scan status and explain the summary or error within five minutes? Where they hesitate will tell us which labels or steps need work. Our main proposed feature is a repair comparison. A developer could open the original keyboard run beside the retest and see exactly when Contact became reachable. Before Expo, we’d rerun all twenty-one task and profile pairs and save the repaired Contact example so visitors can see the difference offline.

Handoff: Our existing division of work gives us a starting point for that plan.

Sources: Test_Plan.md, TC-031 and NFR-03. Existing seven-task, three-profile benchmark and Maple Library keyboard evidence. The repair comparison is a proposed spring feature.

### Slide 9

Speaker: Presenter A  
Seconds: 65  
Start: 07:35  
Role in the 10-minute talk.

Spoken:  
This is our planned division of work. One group covers the portal, fixture task runner, local integration, scope guard, and scanner. The other covers findings ranking, the results dashboard, the persona library, local storage, and resource-limit checks. The names on the slide identify each lead. For an individual task, the plan assigns sixty percent to the lead and forty percent to the teammate reviewing it. The task weights bring the planned workload to fifty percent each. Those percentages describe how we allocated responsibility. They are not a record of hours. When we review a change to the runner, we can check that the dashboard still reports what the underlying browser evidence shows. The Contact example brings both sides together. The runner needs a dependable keyboard trace, and the dashboard needs to make the outcome clear to whoever will fix it.

Handoff: Here is the same keyboard task on the two versions of Maple Library.

Sources: Tasklist.md and Planning/Effort_Matrix.md. The lead groups are from the A08 work plan.

### Slide 10

Speaker: Presenter B  
Seconds: 65  
Start: 08:40  
Role in the 10-minute talk.

Spoken:  
The walkthrough starts with the two shop scans we saw earlier. For the task, we select the keyboard profile, choose Navigate to Contact, and keep the deterministic planner. The first library page has a Contact link. Tab moves focus to it and Enter opens the Contact page. The verifier checks the destination. On the second version, Contact still looks clickable, but a full Tab cycle skips it. A separate check confirms the control is there and visible. That is enough evidence to record a keyboard barrier. The saved report shows that one of the two runs reached Contact. The shop scan contributes its own findings separately. A developer can now put Contact back in the tab order and rerun exactly this task to check the repair. The results apply to these pages and this profile.

Handoff: That’s the example we’ll build on next semester.

Sources: User_Stories.md, UC-01, AC-US02-01 and AC-US02-02. Saved shop scans, Maple Library keyboard runs and their comparison report. Slide 12 contains stills of the keyboard results.

### Slide 17

Speaker: Presenter A  
Seconds: 15  
Start: 09:45  
Role in the 10-minute talk.

Spoken:  
Thank you for your time. We look forward to showing the repair and the retest at Expo next semester.

Handoff: What questions do you have for us?

Sources: Team presentation closing.

### Backup slides

Open these hidden slides when they help answer a question.

### Slide 11

Speaker: Either presenter, if asked  
Seconds: 0  
Backup. Not part of the 600-second talk.

Spoken:  
We alternate through the ten content slides and the Thank You slide. The recording uses the same deck and leaves out the question period. We test both voices and include the embedded demo. The deck link and the video link go in the Senior Design Team Table after the files are posted. Each of us also submits on Canvas. The same presentation travels on a USB drive or in an offline folder for the classroom computer.

Sources: Assignment 13 prompt. Senior Design Team Table, column G.

### Slide 12

Speaker: Either presenter, if asked  
Seconds: 0  
Backup. Not part of the 600-second talk.

Spoken:  
These are stills from the same keyboard task shown in the walkthrough. The accessible version took focus and Enter opened Contact. On the second version, a full Tab cycle skipped a control that a separate check found visible. The verifier recorded a keyboard barrier. The saved comparison report includes both navigation runs. One of the two reached its destination. The underlying trace and the exported snapshot give us the same evidence if video playback is unavailable.

Sources: Saved Maple Library keyboard task evidence and exported comparison report. User_Stories.md, UC-01.

### Slide 13

Speaker: Either presenter, if asked  
Seconds: 0  
Backup. Not part of the 600-second talk.

Spoken:  
Release CI run 46335651760 on commit 022d6b7 reported 833 passed and 1 warning on Linux. The offline denominator is seven tasks times three profiles, which is 21 pairs. Deterministic planning matched on 21 of 21, and the test double matched on 21 of 21. The test double is not a live model. The historical live keyboard sample is one attempt on each of the seven tasks, with exact status agreement on 5 of 7. It was not repeated for release 1.0.0, and it is not a general accuracy rate. On December 8 we ran all 42 course cases. Forty-one passed. The dashboard timing check used an automated browser and still needs a human trial.

Sources: README Checkpoint 9 matrices and the live keyboard paragraph. Project-Description.md. Test_Plan.md.

### Slide 14

Speaker: Either presenter, if asked  
Seconds: 0

Spoken:  
The data model shows the four stored record types and their logical relationships. Identifiers carried in report snapshots do not create SQL foreign-key constraints.

Sources: Design_Diagrams/D1_Detailed_Design.md.

### Slide 15

Speaker: Either presenter, if asked  
Seconds: 0

Spoken:  
A task starts with the selected profile and catalog fixture. The persona policy and scope guard evaluate each proposed action before the browser acts. The independent verifier checks the final observation, and the store records the outcome with its evidence.

Sources: Design_Diagrams/D1_Detailed_Design.md.

### Slide 16

Speaker: Either presenter, if asked  
Seconds: 0

Spoken:  
The figure covers empty report selections, browser failures and invalid requests. An empty selection in the dashboard sends no request. An empty valid API object returns an empty snapshot with HTTP 200. Browser failures appear as tool errors so a reader can tell them apart from verified accessibility barriers.

Sources: Design_Diagrams/D2_Detailed_Design.md.

## 4. Question plan

Five minutes. The owner answers. Two of these questions are open: the live-model accuracy claim, and the license, ethics confirmations, and advisor comments. The retention choice and the scan address gap are also open. A confident guess is not an answer.

| No. | Question | Owner | Answer |
| --- | --- | --- | --- |
| 1 | Do these profiles simulate a disability or certify WCAG? | Tejas Ghodke | No. The built-in profiles approximate keyboard, screen-reader, and low-vision constraints. They do not simulate a person, drive a real screen reader, or certify WCAG. CON-01 and REQ-13 state that limit. The report limitation says there is no WCAG certification and no representative disabled-user claim. |
| 2 | Why is a persona on a scan not a task run? | Sarvesh Pol | A generic scan and a persona task run are separate paths. On a scan, a persona id is metadata and does not govern the probes. A task run uses one catalog task, one active profile, Scope Guard, and an independent verifier. TC-004 and TC-006 confirmed the distinction with a real scan and an unchanged task-run list. |
| 3 | What evidence do you have for the AI planner? | Tejas Ghodke | The demo uses deterministic planning and needs no API key. Checkpoint 9 offline pairs were 21 of 21 for the deterministic planner and 21 of 21 for a test double, on seven tasks and three profiles. The test double is not a live model. A historical live keyboard sample agreed on 5 of 7 attempts and was not repeated for release 1.0.0. That 5 of 7 is not a general accuracy rate. We have not resolved a live-model accuracy claim. Next step: leave that sample historical and do not rerun it to refresh the number. |
| 4 | What does Scope Guard stop, and is the scan check the same control? | Sarvesh Pol | A task run accepts only the seven reviewed fixtures. The persona policy and Scope Guard both have to allow a step before the browser acts. External navigation and network egress stay denied. A generic scan uses a separate authorized-page check. A later address lookup can still disagree with that check. We do not claim that check is complete SSRF protection. Whether that gap stays accepted is open. Next step: the team confirms the acceptance or names a later control. This talk does not schedule a code change. |
| 5 | What data do you keep, and for how long? | Tejas Ghodke | The fixture demo uses synthetic sample text on local pages. Records sit in one SQLite file and an evidence directory on the operator machine. They stay until the operator deletes them. No disposal job is implemented. Opt-in Gemini can send a bounded request to Google. This project does not set the provider retention period, and prompts are not stored on the task-run row. End-of-project disposal is not chosen. Next step: record a deletion step before any real page is tested. The ethics confirmations are still unsigned. |
| 6 | Is the application publicly hosted? | Sarvesh Pol | No. The server binds to loopback. There is no identity provider and no account login. The GitHub repository holds the source and the v1.0.0 package. That repository is not a running service, and we do not assume every reviewer can open the URL. |
| 7 | Do 833 passing tests mean the 42 validation cases passed? | Sarvesh Pol | No. Release CI run 46335651760 on commit 022d6b7 reported 833 passed and 1 warning on Linux. That is the automated suite. The December 8 course run recorded 41 passes and one partial result for human dashboard timing. |
| 8 | What is still unresolved before the end of the term? | Tejas Ghodke | We have not chosen a project license, and the ethics confirmations are unsigned. Advisor comments are not in this deck. We presented the prototype to our advisor. We are waiting for his feedback and will review it when it arrives. CS 5002 execution remains future work. The saved release report is available for the Expo fallback. |
| 9 | What will you show if Chromium fails at Expo? | Tejas Ghodke | Stop the live run. Show a report export that includes the keyboard pair, nav-contact-accessible and nav-contact-inaccessible, with the deterministic planner, and read the report limitation. The private release snapshot already contains both rows. Open the local HTML before presenting. We will not type credentials or start a task on a public URL. |
| 10 | How is the work divided, and is that measured hours? | Sarvesh Pol | The Week 8 plan gives the lead 60 percent of a task and the reviewer 40 percent. The task weights bring the planned workload to 50 percent each. These are not logged hours and not a record of who wrote earlier checkpoints. Design D0 stewardship differs for C4, C6, C7, and C8. Next step: agree which column is the planning lead before the final report treats either column as history. |
| 11 | Can a task run browse an arbitrary website? | Tejas Ghodke | No. Task runs stay on the seven reviewed fixtures. An extra address is refused before the browser acts. A generic scan is a different check of a page the operator is authorized to test. The demo will not enter credentials, payments, or a public task URL. |
| 12 | Who sets the outcome when the planner is wrong? | Sarvesh Pol | One executor path runs a proposed step only after the persona policy and Scope Guard allow it. An independent verifier sets the outcome. A verified barrier, an inconclusive result, and a tool or planner failure stay in different labels. Optional AI may propose a step. It does not open the page, declare success, or write the row. One task run at a time: a second request receives HTTP 429. |

## 5. Rehearsal log

Enter a row only after both speakers have rehearsed the ten content slides and the closing slide. Leave the row blank until that pass exists.

| Date | Attendees | Tejas seconds | Sarvesh seconds | Total | Overruns | Edits | Next action |
| --- | --- | --- | --- | --- | --- | --- | --- |
|  |  |  |  |  |  |  |  |

## 6. Rehearsal checklist

- Open the final PowerPoint in presenter view and start on slide 1.
- Present slides 1 through 10, then let Slide Show advance to slide 17, Thank you. Use the hidden slides during questions.
- Start the clock at the first word. The targets are the start times in the table above.
- The timekeeper cues a hand-off that runs more than 10 seconds past its target.
- Stop at 10:00. Write each speaker's actual seconds only after this pass.
- Record a 15-second voice check from each speaker and play it back before the real take.
- If the pass exceeds 10 minutes, cut a sentence from the longest section. Do not speak faster.
- Confirm the microphone, playback of the demo on slide 10, and the transition to Thank you on slide 17.
- If the embedded video cannot play, use the stills on slide 12 and the saved report.
- Leave the rehearsal log blank when this checklist is only being read.
