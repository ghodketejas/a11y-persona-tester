# Ethics and Responsible-Use Statement

CS 5001 Senior Design, University of Cincinnati

Tejas Ghodke and Sarvesh Pol

Synth A11y is a local accessibility-testing prototype, not a hosted certification service and not a study of human participants. Version 1.0.0 is one Python process on the operator's machine. A generic scan, a persona review, a catalog task, and a report are separate paths. Persona metadata stored on a scan does not make that scan a task run. A `screen_reader` profile limits actions. It does not run a screen reader or stand in for a person.

The [constraints essay](Constraints_Essay.md) addresses ethical, security and economic limits. Requirements Document version 1.2 traces these limits through CON-01 to CON-08. Technical Specification version 1.3 identifies the stack. Installed versions describe the inspected environment.

## Privacy summary

Table 1 lists the data that crosses the D0 interfaces. Rows combine items only when the lifecycle is the same. The application has no consent dialog and stores no consent record. The scan page tells the operator to test a site they own or are allowed to test. That sentence is not authorization from a site owner, not consent from a person named on a page, and not agreement to send data to Google. An optional model call is a separate choice: `use_ai`, a persona draft, or `planner_mode` `ai`.

An operator can type personal information into persona requirements or scan a page that contains it. The application does not detect that content. Catalog tasks reject an address, a credential, and a payment. Their samples are `Sample Person`, `sample.person@example.test`, and `Sat 10:00-14:00` on reviewed fixtures. Fixture pages and public scan targets are different paths.

The summary call sends at most 25 finding ids, impacts, and titles, not page HTML. The planner sends a task brief, a capability summary, redacted accessibility-tree text, focus facts, and sample values. Link targets become a category. Screenshot bytes are not sent. A planner screenshot is a size, not an image. Typed text is stored as a length unless it is a catalog sample. Report exports omit screenshot bytes and filesystem paths. The scan JSON download is the open scan document, including bounded HTML snippets and the accessibility tree.

No job deletes rows, and this repository states no Google retention period. The README notes that free-tier prompts may be used to improve Google's products. That note was not re-checked against the provider for this statement. End-of-project disposal is not implemented. The operator can stop the process and delete the SQLite file and the evidence directory. The team has not recorded a required disposal step.

A rule finding, a verified task barrier, and an inconclusive outcome stay in different fields. `planner_error`, `timeout`, and `not_observed` are not accessibility barriers. A profile result does not measure a disabled person's experience, certify WCAG, or replace testing with people.

**Table 1. Data crossing the design interfaces.**

| Data item | Source | Purpose | Consent | Storage | Access | Retention |
|---|---|---|---|---|---|---|
| Scan URL, task label, up to five persona ids, `use_ai` | Operator on I1 and I2 | Generic scan. Persona ids do not change the probes | Instruction text only. No stored consent | `scans` row and schema 2.0 JSON | Local API, no login | Until the database file is deleted |
| Findings, title, language, keyboard, reflow, and semantics | Page on I7 and I8 | Heuristic and axe results, plus a bounded tree | None from people on the page | Same JSON. HTML up to 240 characters. Tree up to 6,000 characters. 25 names up to 120 | Local API and scan JSON download | Same file. No automatic deletion |
| Scan screenshots | Chromium on I7 | At most four size-capped PNGs | None stored | Evidence directory, not the SQL row | Safe-id route. Relative paths only | Manual deletion of that directory |
| Persona text and capability limits | Built-in source, or operator text on I4 and I18 | Constrain later actions. Drafts stay inactive until accepted | No consent record. Accept is a local status | Built-ins in code. Custom rows in `personas` | Local API | Until discard or file deletion. Discard does not purge old scans |
| Catalog ids and fixture HTML | Reviewed repository files | Seven offline tasks. Clients cannot submit a definition | Synthetic samples, not personal data | Source tree and a copy in the task-run document | Readers of the repo. API returns ids, not the recipe | Until the team removes the files |
| Task-run state, trace, outcome, and planner counts | Runner on I10, I11, I13, and I15 | Record what was allowed, what ran, and the verifier result | None stored | `task_runs` JSON, schema 1.1, at most 256 KiB | Local API. A bad integrity check is hidden | No delete route. Until the file is deleted |
| Task screenshots | Task browser on I13 | At most six PNGs if persona and scope both allow them | None stored | Evidence directory for that run | Served only if the stored record still allows the id | Manual deletion |
| Browser memory for one run | Local Chromium | Load a page, then close the context | Not a stored choice | Cookies and DOM in the process only | That scan or task process | Gone when the context closes, unless a PNG or JSON copy was saved |
| Report snapshot and downloads | Stored ids on I6 and I16 | Aggregate records. No browser and no model call | None stored | `results_reports` if persist is true. Downloads on the operator's machine | Local export. CSV neutralizes formula characters | Saved reports do not expire |
| Model request and API key | Operator opt-in on I12, I17, or I18 | Summary, persona draft, or one planning step | Opt-in is not data-subject consent | Key in the environment or gitignored `.env`. Prompts and raw replies are not stored on a task run | HTTPS header to the Google generateContent host. Key is not copied into the result | No local expiry. Provider retention is not set here |

## Security summary

**Default credentials.** There is no account store and no seeded password. REQ-11 says the system will not authenticate an operator. There is no default login because there is no login.

**Unauthenticated endpoints.** Every `/api` route and the dashboard answer without a token. On the documented `127.0.0.1` address, any local process can call them. The application does not check the bind address, so another interface would expose the same routes. No CORS middleware is installed. That stops another origin from reading the response in a browser script. It is not authentication.

**Secrets in source control.** The key belongs in `synth-a11y/.env`, which the application gitignore excludes. A local `.env` exists and was not opened. In the tracked example file, `GEMINI_API_KEY=` ends at a newline at HEAD `0ad1f12` and at tag `v1.0.0`. On 5 December 2026 a read-only search covered 306 unique blobs from 39 reachable commits and the reflog. It looked for private-key headers and for Google, OpenAI, GitHub, AWS, and Slack key shapes. It found none. Hits on the example file were the next `GEMINI_MODEL` line, because the pattern treated the newline as whitespace. A test contains a three-letter token plus punctuation, as a fixture. Objects missing from this clone were outside the search. A negative search is not proof that no secret exists.

There is no session token and no token lifetime. The dashboard is plain HTTP on loopback. Model calls use HTTPS to a fixed host, and the model id must match a short pattern. There is no general rate limit. A second task run receives HTTP 429 while the process lock is held. A provider status 429 backs off for half a second inside the run clock. Catalog runs also stop at 20 seconds and, if the planner is on, 30 model calls. Those bounds are not a quota for a public host. This release is not suitable for public hosting.

Scan targets must be public `http` or `https` on port 80 or 443. Private and loopback answers are rejected first. DNS lookup stops at 6 seconds, and a later DNS change can still disagree with Chromium. That gap is CON-04. Task runs do not use it. They accept seven fixture ids, and the Scope Guard denies any other origin, path, key, or text before the browser acts. The browser is not an operating-system sandbox. SQLite and evidence files have only the operating-system permissions of the account that owns them.

Malformed JSON is HTTP 422. An oversized task body is HTTP 413. Interface I6 accepts an empty JSON object at HTTP 200. A missing well-formed ID is an omission at HTTP 200. A missing provider refuses an AI task with HTTP 503 before a browser starts and does not switch planners. After a run starts, provider failure is `planner_error` or `timeout`, not `accessibility_barrier`. A failed summary sets `ai_status` and still saves the scan.

**Table 2. Self-audit answers.**

| Question | Answer | Mechanism or gap | Evidence or action |
|---|---|---|---|
| Default credentials | None exist | No account store | REQ-11 and the route list |
| Unauthenticated endpoints | Yes, all of them | No login and no token | `app/main.py` |
| Secrets in source control | No key shape found. Example key line is empty. Local `.env` was not read | Gitignore plus the blob search | Human checks the ignored file and any host copy |
| Auth and token lifetime | Not applicable | No token is issued | Do not invent a lifetime |
| Network and TLS | Loopback HTTP. Model calls use HTTPS | Bind address is not enforced. DNS rebinding remains on scans | Do not expose the process |
| Rate limiting | No general limit | One-run lock, provider backoff, 30 calls, 20 seconds | Not a hosted quota |
| Storage and access | Local files, no app access control | SQLite and the evidence directory | Delete the files manually |
| Validation | Body bounds, URL checks, Scope Guard | Not an OS sandbox | An empty selection has no evidence of a barrier |
| Provider failure | Separate from a page barrier | 503 before start. Later, `planner_error` or `timeout` | Do not relabel those outcomes |

## Licensing summary

Table 3 is an inventory, not a legal opinion. Ranges come from `synth-a11y/requirements.txt`. Installed versions come from the local environment on Python 3.13.0. A clean install can resolve another patch inside the same range. Continuous integration installs the ranges on Python 3.12. Transitive rows follow those requirements on this machine, including Uvicorn's `standard` extra and excluding extras that were not requested. FastAPI 0.165.0 declares `opentelemetry-api` with no extra marker, so it is installed even though the application does not import it.

There is no `LICENSE` file at the root or under `synth-a11y`. A dependency license does not license the project, and a public GitHub repository does not grant reuse. The team has not chosen MIT, Apache-2.0, GPL, or any other project license. Until that choice is made, the project source carries no reuse grant.

MPL-2.0 covers vendored axe-core and installed `certifi`. It is file-level copyleft, not a permissive license and not GPL. Those files keep their notices, and source for the covered files has to remain available. `LICENSE` and `LICENSE-3RD-PARTY.txt` already sit beside axe-core and must stay there. The third-party file keeps MIT and ISC notices. No decision is recorded to replace axe-core or to publish the project under a named license.

The local Playwright directory contains Chromium 159.0.8154.6 and an ffmpeg build. Neither binary is committed. Chromium's notice is the BSD-style Chromium terms plus a large third-party file, not one SPDX id. The ffmpeg directory includes LGPL-2.1. The application source does not call ffmpeg. Redistributing that browser directory would carry those notices. That choice is open. GitHub Actions `actions/checkout@v7` and `actions/setup-python@v7` are in the workflow. Their license texts are not in this repository, so no SPDX id is stated for them.

**Table 3. Dependencies, datasets, and reused material.**

| Name | Version | License identifier | Class | Obligation |
|---|---|---|---|---|
| FastAPI | `>=0.115,<1`. Installed 0.165.0 | MIT | Permissive | Keep the copyright and permission notice |
| Uvicorn | `>=0.30,<1`, extra `standard`. Installed 0.55.0 | BSD-3-Clause | Permissive | Keep the notice |
| Playwright | `>=1.50,<2`. Installed 1.65.2 | Apache-2.0 | Permissive | Keep the license and notices |
| httpx | `>=0.27,<1`. Installed 0.29.0 | BSD-3-Clause | Permissive | Keep the notice |
| Pydantic | `>=2,<3`. Installed 2.14.4 | MIT | Permissive | Keep the notice |
| python-dotenv | `>=1.0,<2`. Installed 1.2.4 | BSD-3-Clause | Permissive | Keep the notice |
| pytest | `>=8,<10`. Installed 9.2.0 | MIT | Permissive, tests | Keep the notice. Not the running app |
| pytest-asyncio | `>=0.24,<2`. Installed 1.5.0 | Apache-2.0 | Permissive, tests | Keep the notice |
| axe-core | Vendored 4.14.1 exactly | MPL-2.0 | Weak copyleft | Keep LICENSE and the third-party notice |
| certifi | Transitive 2026.11.20 | MPL-2.0 | Weak copyleft | Keep its notice if redistributed |
| Other installed closure | Starlette 1.10.0, httpcore 1.0.9, idna 3.20, Click 8.5.1, websockets 17.4, anyio 4.16.0, h11 0.16.0, httptools 0.9.0, PyYAML 6.0.4, watchfiles 1.3.0, annotated-types 0.8.0, pydantic-core 2.50.5, typing-inspection 0.4.5, annotated-doc 0.0.7, iniconfig 2.3.1, pluggy 1.7.0, Pygments 2.21.0, opentelemetry-api 1.45.2, typing-extensions 4.16.0 | BSD-3-Clause, MIT, Apache-2.0, BSD-2-Clause, or PSF-2.0 | Permissive | Keep each notice. Packaging is Apache-2.0 OR BSD-2-Clause. greenlet 3.5.6 is MIT AND PSF-2.0. colorama 0.4.6 says BSD License, with no SPDX id |
| Chromium | Local 159.0.8154.6. Not committed | Chromium BSD-style terms plus bundled notices | Mixed | Do not collapse the binary to one license |
| ffmpeg | Local ffmpeg-1013. Not committed and not called | LGPL-2.1 text in that directory | Weak copyleft | Applies if that binary is redistributed |
| Python and SQLite | Python 3.13.0 and SQLite 3.45.3 locally. CI uses Python 3.12 | PSF-2.0. SQLite blessing | Other | Not a license for the project |
| Project source | No project-wide license | None chosen | Unlicensed | No reuse grant until the team selects one |
| Datasets and fonts | No external dataset and no font files | Not applicable | Project fixtures. CSS names system fonts | Segoe UI, Arial, and generic families are named, not embedded |

## Attribution list

Deque Systems, Inc. publishes axe-core 4.14.1. Its source, `LICENSE`, `LICENSE-3RD-PARTY.txt` and `PROVENANCE.txt` are kept under `synth-a11y/app/vendor/axe-core/`. The scanner uses the bundled copy. AXE is a Deque trademark. [Upstream source](https://github.com/dequelabs/axe-core).

Table 3 lists packages from PyPI and the locally installed Playwright browser. The project supplies seven task fixtures, two demo pages and one inline SVG. The dashboard uses local HTML, JavaScript and CSS. The root [NOTICE](NOTICE) points to the original license texts. No adapted tutorial or separate dataset is identified in the source records.

## AI-use disclosure

"Generative AI tools may be used for drafting and code assistance but not for the design decisions or written analysis that are assessed in this course."

ChatGPT was used for planning and writing, and Cursor helped with coding.
