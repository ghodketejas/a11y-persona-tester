# Constraints Essay

| Field | Value |
|---|---|
| Project | AI-Driven Synthetic User Testing Platform (Synth A11y) |
| Team members | Tejas Ghodke and Sarvesh Pol |
| Course | University of Cincinnati, Senior Design, Fall 2026, CS5001 |

## Ethical

Ethical limits apply to Synth A11y because its built-in profiles, keyboard, screen_reader, and low_vision, approximate interaction constraints and do not simulate people with disabilities.

That limit shapes the viable solution: the local prototype may study task completion on reviewed fixtures, and it may not replace a participant study or stand in for WCAG certification.

The proposed check is a labeling rule: a report keeps a heuristic rule finding, a verified task barrier, and an inconclusive result in separate labels.

A reader can check that rule by confirming that a profile denial is not labeled as a person's failed experience.

## Security

Security and privacy apply because persona task runs are limited to synthetic sample text on reviewed fixtures, while the generic page scan is a separate workflow whose project rule is to test only an authorized site.

Scope Guard is the named policy that, together with the persona policy, must accept a proposal before the browser acts, and Scope Guard denies external navigation and text outside the approved list.

The checkable rule is that task execution accepts only the seven reviewed fixture tasks and rejects a target outside that catalog before a browser action.

## Economic

Economic limits apply because Synth A11y is a local prototype built with free and open tools, including Python, FastAPI, Playwright, SQLite, and vendored axe-core 4.14.1, and it is not a hosted service.

Deterministic planning is the default and needs no API key, while an opt-in AI run is capped at 30 model calls and each catalog task run is capped at 20 seconds.

A reader can check both limits by starting a deterministic run with no API key and by confirming that an opt-in AI run stops at 30 calls instead of switching planners in silence.

Broader AI observation or unrestricted browsing would raise task coverage, but it would also raise privacy, cost, and scope risk, so the implemented prototype limits AI planning to an opt-in mode on the approved fixture catalog.
