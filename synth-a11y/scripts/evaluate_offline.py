"""Offline Checkpoint 9 evaluation. No live provider, no external sites.

Every completed attempt is stored with ``save_task_run``, which writes the full
task-run document, including the action trace. ``injected_test_double`` rows are
integration results, not live model performance.

From ``synth-a11y`` with the project virtualenv:

    python scripts/evaluate_offline.py inspect --labels PATH --output PATH
    python scripts/evaluate_offline.py matrix --labels PATH --output PATH

``matrix`` refuses to start until the labels file has
``confirmed_after_inspection`` true. ``--live`` always exits 2. The command
blanks Gemini settings in this process only. It does not print them.

Each output directory is created empty and is never overwritten.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import importlib.metadata
import json
import os
import platform
import re
import subprocess
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from scripts.evaluation_metrics import (  # noqa: E402
    agreement,
    barrier_detection,
    confusion_matrix,
    map_scan_row,
    outcome_distribution,
    saved_report_fields,
    scanner_detection,
    timing_summary,
)

_PATH_TEXT = re.compile(r"[A-Za-z]:\\[^\s\"']+|/(?:Users|home)/[^\s\"']+")


def scrub(text: str) -> str:
    """Remove filesystem paths from a message. Leave fixture URLs alone."""
    return _PATH_TEXT.sub("redacted-path", text)


def refuse_live(argv: list[str]) -> bool:
    return "--live" in argv


def _blank_provider_environment(output: Path) -> None:
    """Force this process offline before application modules read the environment."""
    os.environ["GEMINI_API_KEY"] = ""
    os.environ["GEMINI_MODEL"] = ""
    os.environ["AGENT_GEMINI_MODEL"] = ""
    os.environ["AGENT_AI_DISABLED"] = ""
    os.environ["PERSONA_AI_DISABLED"] = ""
    os.environ["DATABASE_PATH"] = str(output / "eval.sqlite3")
    os.environ["EVIDENCE_DIR"] = str(output / "evidence")


def _prepare_output(path: Path) -> Path:
    if path.exists():
        if not path.is_dir() or any(path.iterdir()):
            raise SystemExit(f"Refusing to overwrite a non-empty output directory: {path}")
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")


def _load_labels(path: Path, *, require_confirmation: bool) -> dict:
    document = json.loads(path.read_text(encoding="utf-8"))
    if document.get("protocol_id") != "cp9-1":
        raise SystemExit("Labels file is not protocol cp9-1.")
    if require_confirmation and document.get("confirmed_after_inspection") is not True:
        raise SystemExit(
            "Matrix refused: confirmed_after_inspection is not true. "
            "Inspect the fixtures and update the labels file before scoring."
        )
    return document


def _reference_for(labels: dict, task_id: str, persona_id: str) -> str:
    for item in labels["tasks"]:
        if item["task_id"] == task_id and persona_id in item["personas"]:
            return item["reference_status"]
    raise SystemExit(f"No frozen reference for {task_id} / {persona_id}")


def _environment() -> dict:
    packages = {}
    for name in ("fastapi", "uvicorn", "playwright", "httpx", "pydantic", "pytest", "pytest-asyncio"):
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            packages[name] = None
    axe = Path("app/vendor/axe-core/axe.min.js").read_text(encoding="utf-8").splitlines()[0].strip()
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], check=False, capture_output=True, text=True
    )
    pip = subprocess.run(
        [sys.executable, "-m", "pip", "check"], check=False, capture_output=True, text=True
    )
    return {
        "os": platform.system(),
        "os_release": platform.release(),
        "os_version": platform.version(),
        "python": platform.python_version(),
        "packages": packages,
        "axe_banner": axe,
        "git_head": commit.stdout.strip() if commit.returncode == 0 else None,
        "pip_check_exit": pip.returncode,
        "pip_check_output": scrub((pip.stdout or "") + (pip.stderr or "")).strip(),
        "gemini_key_in_process": "absent",
        "live_provider": False,
    }


async def _chromium_version() -> str:
    from playwright.async_api import async_playwright

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        version = browser.version
        await browser.close()
        return version


_FOCUS_JS = """() => {
  const el = document.activeElement;
  if (!el || el === document.body || el === document.documentElement) {
    return {on_body: true, tag: el ? el.tagName : ""};
  }
  const name = (el.getAttribute("aria-label") || el.innerText || "").replace(/\\s+/g, " ").trim();
  return {
    on_body: false,
    tag: el.tagName,
    id: el.id || "",
    role: el.getAttribute("role") || "",
    name: name.slice(0, 80)
  };
}"""


async def _probe(scope, site, url: str) -> dict:
    from app.tasks.sandbox import open_sandbox

    async with open_sandbox(scope, site) as sandbox:
        page = sandbox.page
        await page.goto(url, wait_until="load")
        controls = await page.evaluate(
            """() => {
              const contact = document.getElementById("nav-contact");
              const submit = document.getElementById("send-request");
              const describe = (el) => el ? {
                tag: el.tagName,
                role: el.getAttribute("role") || "",
                tabIndex: el.tabIndex,
                mouseOnly: (el.getAttribute("onmousedown") || "").length > 0
              } : null;
              return {contact: describe(contact), submit: describe(submit)};
            }"""
        )
        activation = None
        if await page.locator("#send-request").count():
            await page.locator("#send-request").focus()
            await page.keyboard.press("Enter")
            after_enter = (await page.locator("#form-status").inner_text()).strip()
            await page.reload(wait_until="load")
            await page.locator("#send-request").focus()
            await page.keyboard.press("Space")
            after_space = (await page.locator("#form-status").inner_text()).strip()
            activation = {"after_enter": after_enter, "after_space": after_space}
            await page.reload(wait_until="load")
        stops = []
        for _ in range(12):
            await page.keyboard.press("Tab")
            stops.append(await page.evaluate(_FOCUS_JS))
        try:
            aria = await page.locator("body").aria_snapshot()
        except Exception as exc:  # noqa: BLE001 - record the probe gap, do not invent a snapshot
            aria = f"unavailable:{type(exc).__name__}"
        text = await page.locator("body").inner_text()
        hours = "Sat 10:00-14:00"
        return {
            "url": url,
            "controls": controls,
            "keyboard_activation": activation,
            "tab_stops": stops,
            "contact_focused": any(stop.get("id") == "nav-contact" for stop in stops),
            "hours_in_inner_text": hours in text,
            "hours_in_aria_snapshot": hours in aria,
            "aria_snapshot": aria[:1500],
        }


def _row_from_record(record, cohort: str, reference: str, *, prediction: str | None = None) -> dict:
    agent = record.agent
    usage = agent.usage if agent else None
    barrier = record.outcome.barrier
    observed = record.outcome.observed
    return {
        "cohort": cohort,
        "run_id": record.run_id,
        "app_version": record.app_version,
        "task_id": record.task.task_id,
        "fixture_id": record.task.scope.fixture_id,
        "persona_id": record.persona.profile.id,
        "persona_digest": record.persona.digest,
        "planner_mode": record.planner_mode,
        "provenance": agent.provenance if agent else "deterministic_script",
        "model_id": agent.model if agent else None,
        "reference_status": reference,
        "planner_prediction": prediction,
        "observed_status": record.outcome.status.value,
        "verifier_reason": record.outcome.reason_code,
        "barrier_kind": barrier.kind.value if barrier else None,
        "barrier_sequences": list(barrier.evidence_sequences) if barrier else [],
        "observed_fact": observed.observed_fact,
        "claimed_value": observed.claimed_value,
        "page_before": observed.page_id_before,
        "page_after": observed.page_id_after,
        "evidence_ids": [item.evidence_id for item in record.evidence],
        "steps": record.counts.total_steps,
        "interactions": record.counts.interactions,
        "observations": record.counts.observations,
        "denied_attempts": record.counts.denied_attempts,
        "network_denials": record.counts.network_denials,
        "duration_ms": record.duration_ms,
        "provider_calls": agent.provider_calls if agent else None,
        "transient_retries": agent.transient_retries if agent else None,
        "repair_attempts": agent.repair_attempts if agent else None,
        "invalid_replies": agent.invalid_replies if agent else None,
        "provider_errors": agent.provider_errors if agent else None,
        "input_tokens": None if usage is None else usage.input_tokens,
        "output_tokens": None if usage is None else usage.output_tokens,
        "total_tokens": None if usage is None else usage.total_tokens,
        "trace_tail": [
            {
                "sequence": event.sequence,
                "action": event.action,
                "outcome": event.outcome.value,
                "reason": event.reason_code,
            }
            for event in record.trace[-8:]
        ],
    }


def _compact_issue(issue: dict, result_kind: str) -> dict:
    rule = str(issue.get("rule_id") or issue.get("id") or "")
    if rule.startswith("axe:"):
        rule = rule[4:]
    nodes = issue.get("nodes") if isinstance(issue.get("nodes"), list) else []
    node_targets = [str(node.get("selector") or "") for node in nodes if isinstance(node, dict)]
    target = " | ".join([str(issue.get("selector") or ""), *node_targets]).strip(" |")
    wcag = issue.get("wcag") if isinstance(issue.get("wcag"), dict) else {}
    criteria = wcag.get("criteria") if isinstance(wcag.get("criteria"), list) else []
    return {
        "rule_id": rule,
        "source": issue.get("source"),
        "impact": issue.get("impact"),
        "result_kind": issue.get("result_kind") or result_kind,
        "target": target[:500],
        "title": str(issue.get("title") or "")[:180],
        "wcag": [str(item) for item in criteria],
        "manual_item": map_scan_row(rule, target, str(issue.get("result_kind") or result_kind)),
    }


def _compact_scan(report: dict) -> dict:
    summary = report.get("summary") or {}
    engines = report.get("engines") or {}
    issues = [_compact_issue(issue, "violation") for issue in report.get("issues") or []]
    incomplete = [_compact_issue(issue, "incomplete") for issue in report.get("incomplete") or []]
    return {
        "id": report.get("id"),
        "url": report.get("url"),
        "app_version": report.get("app_version"),
        "schema_version": report.get("schema_version"),
        "summary": {
            "legacy_issue_count": summary.get("legacy_issue_count"),
            "combined_finding_rows": summary.get("combined_finding_rows"),
            "axe_violations": summary.get("axe_violations"),
            "axe_incomplete": summary.get("axe_incomplete"),
            "counts_represent_unique_violations": summary.get("counts_represent_unique_violations"),
        },
        "engine_status": {
            name: (value or {}).get("status") if isinstance(value, dict) else None
            for name, value in engines.items()
        },
        "reflow": {
            "overflow_640": (report.get("reflow") or {}).get("horizontal_overflow"),
            "overflow_320": ((report.get("reflow") or {}).get("wcag_reflow_320") or {}).get(
                "horizontal_overflow"
            ),
        },
        "keyboard": {
            "probe_status": (report.get("keyboard") or {}).get("probe_status"),
            "task_status": (report.get("keyboard") or {}).get("task_status"),
            "task_target": (report.get("keyboard") or {}).get("task_target"),
            "activation": (report.get("keyboard") or {}).get("activation"),
        },
        "issues": issues,
        "incomplete": incomplete,
    }


async def _inspect(output: Path, labels: dict) -> int:
    from app.personas.library import get_persona
    from app.tasks.catalog import get_task
    from app.tasks.fixtures import FIXTURE_SITES
    from scripts.cohorts import ADAPTIVE_CASES, variant_site

    started = time.perf_counter()
    environment = _environment()
    environment["chromium"] = await _chromium_version()
    _write_json(output / "environment.json", environment)
    pages = []
    for item in labels["tasks"]:
        task = get_task(item["task_id"])
        site = FIXTURE_SITES[task.scope.fixture_id]
        # Keyboard scope is enough to load the page. The probe itself is Playwright.
        scope = task.scope
        pages.append({
            "task_id": task.task_id,
            "fixture_id": task.scope.fixture_id,
            "probe": await _probe(scope, site, task.start_url),
        })
    variants = []
    persona = get_persona("keyboard")
    assert persona is not None
    for name, task_id, fixture_id, builder in ADAPTIVE_CASES:
        task = get_task(task_id)
        html = builder()
        variants.append({
            "name": name,
            "task_id": task_id,
            "html_differs": html != FIXTURE_SITES[fixture_id].pages[0].html,
            "probe": await _probe(task.scope, variant_site(fixture_id, html), task.start_url),
        })
    _write_json(output / "inspection.json", {
        "protocol_id": "cp9-1",
        "performed_by": "implementation agent with Playwright Chromium; not a screen reader and not a human participant",
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "pages": pages,
        "adaptive_variants": variants,
    })
    print(f"Inspection wrote {len(pages)} pages and {len(variants)} variants.")
    return 0


def _error_row(cohort: str, task_id: str, persona_id: str, exc: BaseException) -> dict:
    return {
        "cohort": cohort,
        "task_id": task_id,
        "persona_id": persona_id,
        "observed_status": "harness_error",
        "reference_status": None,
        "verifier_reason": type(exc).__name__,
        "message": scrub(str(exc))[:300],
        "duration_ms": None,
        "steps": None,
        "provider_calls": None,
    }


async def _one_run(rows, errors, **kwargs) -> None:
    from app.tasks.runner import execute_task, run_task
    from app.tasks.storage import save_task_run

    cohort = kwargs["cohort"]
    task_id = kwargs["task_id"]
    persona_id = kwargs["persona_id"]
    try:
        if kwargs.get("site") is None:
            record = await run_task(
                task_id,
                persona_id,
                persist=save_task_run,
                planner_mode=kwargs["planner_mode"],
                provider=kwargs.get("provider"),
            )
        else:
            record = await execute_task(
                kwargs["task"],
                kwargs["site"],
                kwargs["persona"],
                persist=save_task_run,
                planner=kwargs["planner"],
            )
        rows.append(_row_from_record(
            record, cohort, kwargs["reference"], prediction=kwargs.get("prediction")
        ))
    except Exception as exc:  # noqa: BLE001 - keep the attempt, then fail the command
        errors.append(_error_row(cohort, task_id, persona_id, exc))


async def _matrix(output: Path, labels: dict) -> int:
    from app.personas.library import create_custom_persona, get_persona
    from app.personas.schema import ActionType, BaseProfileId, CustomPersonaRequest
    from app.reporting.contracts import ReportRequest
    from app.reporting.exports import export_csv_findings, export_html, export_json
    from app.reporting.service import build_results_report
    from app.reporting.storage import save_results_report
    from app.scanner import scan_site
    from app.tasks.catalog import get_task
    from app.tasks.runner import PlannerSelection
    from app.database import save_scan
    from scripts.cohorts import ADAPTIVE_CASES, BASELINE_PERSONAS, BASELINE_TASKS, variant_site
    from tests.ai_fakes import ObservationDrivenProvider

    started = time.perf_counter()
    environment = _environment()
    environment["chromium"] = await _chromium_version()
    _write_json(output / "environment.json", environment)
    rows: list[dict] = []
    errors: list[dict] = []
    scans = []
    for url in ("demo://inaccessible", "demo://accessible"):
        try:
            report = await scan_site(url, task_target="Contact us")
            save_scan(report)
            scans.append(_compact_scan(report))
        except Exception as exc:  # noqa: BLE001
            errors.append(_error_row("demo_scan", url, "", exc))
    _write_json(output / "scans.json", scans)

    for persona_id in BASELINE_PERSONAS:
        for task_id in BASELINE_TASKS:
            reference = _reference_for(labels, task_id, persona_id)
            await _one_run(
                rows, errors, cohort="deterministic", task_id=task_id, persona_id=persona_id,
                planner_mode="deterministic", provider=None, reference=reference, site=None,
            )
    for persona_id in BASELINE_PERSONAS:
        for task_id in BASELINE_TASKS:
            reference = _reference_for(labels, task_id, persona_id)
            await _one_run(
                rows, errors, cohort="injected_test_double", task_id=task_id, persona_id=persona_id,
                planner_mode="ai", provider=ObservationDrivenProvider(), reference=reference, site=None,
            )

    page_reference = labels["adaptive_page_reference"]["reference_status"]
    keyboard = get_persona("keyboard")
    for name, task_id, fixture_id, builder in ADAPTIVE_CASES:
        task = get_task(task_id)
        site = variant_site(fixture_id, builder())
        await _one_run(
            rows, errors, cohort="adaptive_scripted", task_id=task_id, persona_id="keyboard",
            reference=page_reference, prediction="not_observed", site=site, task=task, persona=keyboard,
            planner=PlannerSelection("deterministic", None, "deterministic_script"),
        )
        await _one_run(
            rows, errors, cohort="adaptive_test_double", task_id=task_id, persona_id="keyboard",
            reference=page_reference, prediction="success", site=site, task=task, persona=keyboard,
            planner=PlannerSelection("ai", ObservationDrivenProvider(), "injected_test_double"),
        )

    removals = (
        ("text_entry", [ActionType.TEXT_ENTRY], "form-request-accessible"),
        ("key_press", [ActionType.KEY_PRESS], "nav-contact-accessible"),
        ("observe_focus_state", [ActionType.OBSERVE_FOCUS_STATE], "nav-contact-inaccessible"),
    )
    for name, removed, task_id in removals:
        persona = create_custom_persona(CustomPersonaRequest(
            base_profile_id=BaseProfileId.KEYBOARD,
            display_name=f"CP9 narrowed {name}",
            remove_actions=removed,
        ))
        await _one_run(
            rows, errors, cohort="narrowed_policy", task_id=task_id, persona_id=persona.id,
            planner_mode="ai", provider=ObservationDrivenProvider(),
            reference=labels["narrowed_expected_outcome"]["observed_expectation"], site=None,
        )

    _write_rows(output, rows)
    _write_json(output / "errors.json", errors)
    summary = _summarize(rows, scans, errors, started)
    try:
        summary["report"] = _export_report(
            output, rows, scans, build_results_report, save_results_report,
            export_json, export_html, export_csv_findings, ReportRequest,
        )
    except Exception as exc:  # noqa: BLE001 - the runs are already saved; record the export failure
        errors.append(_error_row("report_export", "", "", exc))
        summary["report"] = {"saved": False, "reason": scrub(str(exc))[:300]}
        summary["harness_errors"] = len(errors)
        _write_json(output / "errors.json", errors)
    _write_json(output / "summary.json", summary)
    (output / "summary.md").write_text(_summary_markdown(summary), encoding="utf-8")
    print(
        f"Matrix attempts {len(rows) + len(errors)}; "
        f"recorded {len(rows)}; errors {len(errors)}."
    )
    return 1 if errors else 0


def _write_rows(output: Path, rows: list[dict]) -> None:
    with (output / "runs.jsonl").open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + "\n")
    fieldnames = [
        "cohort", "run_id", "task_id", "fixture_id", "persona_id", "persona_digest",
        "planner_mode", "provenance", "model_id", "reference_status", "planner_prediction",
        "observed_status", "verifier_reason", "barrier_kind", "duration_ms", "steps",
        "interactions", "observations", "denied_attempts", "network_denials",
        "provider_calls", "transient_retries", "repair_attempts", "input_tokens",
        "output_tokens", "total_tokens",
    ]
    with (output / "runs.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _scan_metrics(scans: list[dict]) -> dict:
    by_url = {item["url"]: item for item in scans}
    inaccessible = by_url.get("demo://inaccessible", {})
    accessible = by_url.get("demo://accessible", {})
    return {
        "counts": {
            url: scan.get("summary") for url, scan in by_url.items()
        },
        "incomplete_not_passes": {
            url: len(scan.get("incomplete") or []) for url, scan in by_url.items()
        },
        "detection": scanner_detection(
            inaccessible.get("issues") or [],
            accessible.get("issues") or [],
        ),
        "comparison_with_task_fixtures": (
            "Not paired. demo:// pages and task-fixtures.invalid pages are different documents."
        ),
    }


def _summarize(rows: list[dict], scans: list[dict], errors: list[dict], started: float) -> dict:
    cohorts = (
        "deterministic", "injected_test_double", "adaptive_scripted",
        "adaptive_test_double", "narrowed_policy",
    )
    per_cohort = {}
    for cohort in cohorts:
        selected = [row for row in rows if row["cohort"] == cohort]
        per_cohort[cohort] = {
            "agreement": agreement(rows, cohort),
            "distribution": outcome_distribution(rows, cohort),
            "confusion": confusion_matrix(rows, cohort),
            "barrier_detection": barrier_detection(rows, cohort),
            "duration_ms": timing_summary([row["duration_ms"] for row in selected if row["duration_ms"] is not None]),
            "steps": timing_summary([row["steps"] for row in selected if row["steps"] is not None]),
            "provider_calls": timing_summary([
                row["provider_calls"] for row in selected if row["provider_calls"] is not None
            ]),
        }
    scripted = [row for row in rows if row["cohort"] == "adaptive_scripted"]
    return {
        "protocol_id": "cp9-1",
        "live_provider": False,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "recorded_runs": len(rows),
        "harness_errors": len(errors),
        "cohorts": per_cohort,
        "adaptive_scripted_prediction_not_observed": sum(
            1 for row in scripted if row["observed_status"] == "not_observed"
        ),
        "adaptive_scripted_attempted": len(scripted),
        "scans": _scan_metrics(scans),
        "notes": [
            "injected_test_double is not a live model.",
            "Barrier detection excludes not_observed and non-site outcomes.",
            "Adaptive page reference is success. Scripted not_observed is a separate prediction.",
            "Narrowed agreement uses policy_denied and is not a site-barrier rate.",
        ],
    }


def _export_report(output, rows, scans, build_results_report, save_results_report,
                   export_json, export_html, export_csv_findings, report_request):
    task_ids = [
        row["run_id"] for row in rows
        if row["cohort"] in {"deterministic", "injected_test_double"} and row["persona_id"] == "keyboard"
    ]
    scan_ids = [scan["id"] for scan in scans if scan.get("id")]
    if not task_ids and not scan_ids:
        return {"saved": False, "reason": "no records"}
    request = report_request(scan_ids=scan_ids, task_run_ids=task_ids, persist=True)
    report = build_results_report(request)
    save_results_report(report)
    folder = output / "report"
    folder.mkdir()
    (folder / "report.json").write_bytes(export_json(report))
    (folder / "report.html").write_text(export_html(report), encoding="utf-8")
    (folder / "findings.csv").write_text(export_csv_findings(report), encoding="utf-8")
    fields = saved_report_fields(report)
    fields["membership"] = (
        "keyboard baseline deterministic and injected test double, plus both demo scans"
    )
    fields["pairing_note"] = "Demo scans and library task fixtures are different pages."
    return fields


def _summary_markdown(summary: dict) -> str:
    lines = [
        "# Checkpoint 9 offline summary",
        "",
        f"Recorded runs: {summary['recorded_runs']}. Harness errors: {summary['harness_errors']}.",
        "Live provider: no.",
        "",
    ]
    for name, cohort in summary["cohorts"].items():
        agreed = cohort["agreement"]
        detection = cohort["barrier_detection"]
        lines.append(
            f"- {name}: agreement {agreed['matched']}/{agreed['attempted']}; "
            f"barrier TP/FP/FN/TN "
            f"{detection['true_positive']}/{detection['false_positive']}/"
            f"{detection['false_negative']}/{detection['true_negative']}."
        )
    lines.append("")
    lines.append("Demo scans are not paired with task fixtures.")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if refuse_live(argv):
        print(
            "Live Gemini evaluation is disabled in this command. "
            "It needs a separate owner authorization and a bounded budget.",
            file=sys.stderr,
        )
        return 2
    parser = argparse.ArgumentParser(description="Offline Checkpoint 9 evaluation")
    parser.add_argument("phase", choices=("inspect", "matrix"))
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    output = _prepare_output(args.output)
    _blank_provider_environment(output)
    labels = _load_labels(args.labels, require_confirmation=args.phase == "matrix")
    if args.phase == "inspect":
        return asyncio.run(_inspect(output, labels))
    return asyncio.run(_matrix(output, labels))


if __name__ == "__main__":
    raise SystemExit(main())
