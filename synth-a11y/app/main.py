"""Synth A11y local FastAPI backend and HTML dashboard."""
import asyncio
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError, field_validator

from .ai_summary import summarize
from .database import get_scan, list_scans, save_scan
from .personas import PERSONAS, evaluate_action, list_builtin_summaries
from .personas.generate import generate_persona_draft
from .personas.library import (
    accept_persona,
    create_custom_persona,
    discard_persona,
    get_persona,
    get_persona_detail,
    list_library,
    resolve_selected_personas,
    selection_metadata,
)
from .personas.schema import (
    CustomPersonaRequest,
    GeneratePersonaRequest,
    PolicyEvaluateRequest,
    ProposedAction,
)
from .scanner import APP_VERSION, ScanError, retention_policy, scan_site
from .scanner.evidence import is_safe_id, safe_evidence_path
from .scanner.fixtures import list_fixture_urls
from .tasks import storage as task_storage
from .tasks.api_views import (
    evidence_file_for_run,
    planner_modes_payload,
    task_catalog_payload,
    task_run_detail_payload,
)
from .reporting.contracts import (
    MAX_REQUEST_BODY_BYTES,
    REPORT_SCHEMA_VERSION,
    ExportRequest,
    ReportRequest,
)
from .reporting.exports import EXPORT_FILENAMES, EXPORT_MEDIA_TYPES, export_csv_findings, export_html, export_json
from .reporting.service import build_results_report
from .reporting.storage import (
    ReportStorageError,
    list_results_report_summaries,
    load_results_report,
    save_results_report,
)
from .tasks.models import TASK_RUN_SCHEMA_VERSION, TaskRunRequest
from .tasks.runner import TaskRunRefused, run_task

ROOT = Path(__file__).parent
MAX_TASK_RUN_BODY_BYTES = 1024
_task_run_lock = asyncio.Lock()
APP_DIR = ROOT.parent
# Load optional local secrets from synth-a11y/.env without overriding real env vars.
load_dotenv(APP_DIR / ".env", override=False)

app = FastAPI(title="Synth A11y Accessibility Tester", version=APP_VERSION)
app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")


class ScanRequest(BaseModel):
    url: str = Field(min_length=6, max_length=2048)
    task_target: str = Field(default="", max_length=100)
    use_ai: bool = False
    # Optional deliberate selection. Recorded as metadata only in Checkpoint 4.
    persona_ids: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("persona_ids")
    @classmethod
    def _validate_persona_ids(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in values:
            text = (item or "").strip()
            if not text or len(text) > 64:
                raise ValueError("each persona id must be 1-64 characters")
            cleaned.append(text)
        return cleaned


@app.get("/")
def index():
    return FileResponse(
        ROOT / "static" / "index.html",
        headers={
            "Content-Security-Policy": (
                "default-src 'self'; img-src 'self'; style-src 'self'; script-src 'self'; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
            ),
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/health")
def health():
    return {
        "ok": True,
        "app": "Synth A11y",
        "version": APP_VERSION,
        "fixtures": list_fixture_urls(),
        "evidence_policy": retention_policy(),
        "persona_policy": {
            "schema_version": "1.0",
            "enforcement": (
                "Persona policy and the Scope Guard are enforced on every action of a task run, "
                "whether the deterministic or the opt-in AI planner proposed it. Generic scans are "
                "not persona-constrained task runs."
            ),
        },
        "task_runner": {
            "mode": "offline_fixture",
            "external_runs": "refused",
            "schema_version": TASK_RUN_SCHEMA_VERSION,
            "planner_modes": planner_modes_payload(),
        },
        "reporting": {
            "schema_version": REPORT_SCHEMA_VERSION,
            "read_only": True,
            "import": "deferred",
        },
    }


@app.get("/api/personas")
def personas():
    """Built-in profiles with additive Checkpoint 4 fields (legacy-compatible ids)."""
    return list_builtin_summaries()


@app.get("/api/personas/library")
def personas_library():
    """Built-ins plus persisted custom and AI draft/active profiles."""
    return list_library(include_discarded=False)


@app.get("/api/personas/{persona_id}")
def persona_detail(persona_id: str):
    detail = get_persona_detail(persona_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Persona not found")
    return detail


@app.post("/api/personas/custom")
def personas_custom(req: CustomPersonaRequest):
    try:
        profile = create_custom_persona(req)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return profile.to_public_summary()


@app.post("/api/personas/generate")
async def personas_generate(req: GeneratePersonaRequest):
    profile, status, reason = await generate_persona_draft(req)
    if profile is None:
        code = 422 if status == "rejected" else 503
        raise HTTPException(
            status_code=code,
            detail={"status": status, "reason": reason, "persona": None},
        )
    return {
        "persona": profile.to_public_summary(),
        "status": status,
        "reason": reason,
    }


@app.post("/api/personas/{persona_id}/accept")
def personas_accept(persona_id: str):
    try:
        profile = accept_persona(persona_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return profile.to_public_summary()


@app.delete("/api/personas/{persona_id}")
def personas_discard(persona_id: str):
    try:
        profile = discard_persona(persona_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return profile.to_public_summary()


@app.post("/api/policy/evaluate")
def policy_evaluate(req: PolicyEvaluateRequest):
    profile = get_persona(req.persona_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Persona not found")
    proposal = ProposedAction(action=req.action, **req.explicit_parameters())
    decision = evaluate_action(profile, proposal)
    return decision.model_dump(mode="json")


@app.get("/api/scans")
def scans(limit: int = Query(default=30, ge=1, le=50)):
    """Recent scans only. Older rows remain stored and are not deleted here."""
    return list_scans(limit)


@app.get("/api/scans/{scan_id}")
def scan_detail(scan_id: str):
    scan = get_scan(scan_id)
    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found")
    return scan


@app.get("/api/scans/{scan_id}/evidence/{evidence_id}")
def scan_evidence(scan_id: str, evidence_id: str):
    """Serve a captured screenshot for a known scan. Paths are validated."""
    if not is_safe_id(scan_id) or not is_safe_id(evidence_id):
        raise HTTPException(status_code=400, detail="Invalid evidence identifiers")
    scan = get_scan(scan_id)
    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found")
    known = {
        item.get("id")
        for item in (scan.get("evidence") or [])
        if item.get("status") == "captured" and item.get("id")
    }
    if evidence_id not in known:
        raise HTTPException(status_code=404, detail="Evidence not found for this scan")
    try:
        path = safe_evidence_path(scan_id, evidence_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Evidence file missing")
    # Fixed media type + safe filename; never echo absolute local paths.
    return FileResponse(
        path,
        media_type="image/png",
        filename=f"{evidence_id}.png",
        content_disposition_type="inline",
    )


@app.post("/api/scans")
async def create_scan(req: ScanRequest):
    try:
        selected = resolve_selected_personas(req.persona_ids)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        result = await scan_site(req.url.strip(), req.task_target.strip())
    except ScanError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    # Keep report.personas as built-in summaries for schema compatibility.
    result["personas"] = PERSONAS
    meta = selection_metadata(selected)
    if meta is not None:
        result["persona_selection"] = meta
    else:
        result["persona_selection"] = None
    if req.use_ai:
        result["ai_summary"], result["ai_status"] = await summarize(result)
    return save_scan(result)


# --- Checkpoint 5: deterministic offline task runs --------------------------------


async def _read_task_run_request(request: Request) -> TaskRunRequest:
    """Bounded body read + strict validation. Only identifiers are accepted."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_TASK_RUN_BODY_BYTES:
        raise HTTPException(status_code=413, detail="Request body too large")
    raw = await request.body()
    if len(raw) > MAX_TASK_RUN_BODY_BYTES:
        raise HTTPException(status_code=413, detail="Request body too large")
    try:
        return TaskRunRequest.model_validate_json(raw)
    except ValidationError as exc:
        problems = [
            {"field": ".".join(str(p) for p in err["loc"]), "message": err["msg"]}
            for err in exc.errors(include_url=False, include_input=False, include_context=False)
        ]
        raise HTTPException(status_code=422, detail=problems) from exc


@app.get("/api/tasks")
def task_catalog():
    """Reviewed task catalog (offline fixtures only). Read-only."""
    return task_catalog_payload()


@app.post("/api/task-runs")
async def create_task_run(request: Request):
    """Run a catalog task as an active persona.

    Body: ``task_id``, ``persona_id`` and optional ``planner_mode`` ("deterministic" by
    default, or "ai" as an explicit opt-in). Nothing else is accepted.
    """
    req = await _read_task_run_request(request)
    if _task_run_lock.locked():
        raise HTTPException(status_code=429, detail="A task run is already in progress")
    async with _task_run_lock:
        try:
            record = await run_task(
                req.task_id, req.persona_id, persist=task_storage.save_task_run, planner_mode=req.planner_mode
            )
        except TaskRunRefused as exc:
            raise HTTPException(
                status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}
            ) from exc
    return task_run_detail_payload(record)


@app.get("/api/task-runs")
def task_runs(limit: int = Query(default=20, ge=1, le=50)):
    return {"runs": [record.to_summary() for record in task_storage.list_task_runs(limit)]}


@app.get("/api/task-runs/{run_id}")
def task_run_detail(run_id: str):
    if not is_safe_id(run_id):
        raise HTTPException(status_code=400, detail="Invalid run id")
    record = task_storage.load_task_run(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Task run not found")
    return task_run_detail_payload(record)


@app.get("/api/task-runs/{run_id}/evidence/{evidence_id}")
def task_run_evidence(run_id: str, evidence_id: str):
    """Serve a screenshot only if this run's persona AND scope permitted it."""
    if not is_safe_id(run_id) or not is_safe_id(evidence_id):
        raise HTTPException(status_code=400, detail="Invalid evidence identifiers")
    record = task_storage.load_task_run(run_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Task run not found")
    try:
        path = evidence_file_for_run(record, evidence_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Evidence not found for this run") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FileResponse(
        path,
        media_type="image/png",
        filename=f"{evidence_id}.png",
        content_disposition_type="inline",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


# --- Checkpoint 7: results reporting (read-only aggregation) ----------------------


async def _read_bounded_json(request: Request, model_type):
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_REQUEST_BODY_BYTES:
        raise HTTPException(status_code=413, detail="Request body too large")
    raw = await request.body()
    if len(raw) > MAX_REQUEST_BODY_BYTES:
        raise HTTPException(status_code=413, detail="Request body too large")
    try:
        return model_type.model_validate_json(raw)
    except ValidationError as exc:
        problems = [
            {"field": ".".join(str(p) for p in err["loc"]), "message": err["msg"]}
            for err in exc.errors(include_url=False, include_input=False, include_context=False)
        ]
        raise HTTPException(status_code=422, detail=problems) from exc


def _generate_report_or_422(req: ReportRequest) -> dict:
    try:
        report = build_results_report(req)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if req.persist:
        try:
            save_results_report(report)
        except ReportStorageError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    return report


@app.post("/api/reports/generate")
async def reports_generate(request: Request):
    """Build a results report from explicit stored scan and task-run ids (read-only)."""
    req = await _read_bounded_json(request, ReportRequest)
    return _generate_report_or_422(req)


@app.post("/api/reports")
async def reports_create(request: Request):
    """Generate a report; set persist=true to store an immutable membership snapshot."""
    req = await _read_bounded_json(request, ReportRequest)
    return _generate_report_or_422(req)


@app.get("/api/reports")
def reports_list(limit: int = Query(default=20, ge=1, le=30)):
    """Recent saved reports as validated metadata. Does not rebuild a report."""
    return {"reports": list_results_report_summaries(limit), "limit": limit}


@app.get("/api/reports/{report_id}")
def reports_detail(report_id: str):
    if not is_safe_id(report_id):
        raise HTTPException(status_code=400, detail="Invalid report id")
    try:
        report = load_results_report(report_id, verify_membership=True)
    except ReportStorageError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    return report


@app.post("/api/reports/export")
async def reports_export(request: Request):
    """Export a freshly generated report as JSON, HTML or CSV (safe filenames only)."""
    req = await _read_bounded_json(request, ExportRequest)
    report = _generate_report_or_422(
        ReportRequest(
            scan_ids=req.scan_ids,
            task_run_ids=req.task_run_ids,
            persist=False,
        )
    )
    try:
        if req.format == "json":
            body = export_json(report)
        elif req.format == "html":
            body = export_html(report).encode("utf-8")
        else:
            body = export_csv_findings(report).encode("utf-8")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(
        content=body,
        media_type=EXPORT_MEDIA_TYPES[req.format],
        headers={
            "Content-Disposition": f'attachment; filename="{EXPORT_FILENAMES[req.format]}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/reports/{report_id}/export")
def reports_export_saved(report_id: str, format: str = Query(default="json")):
    if not is_safe_id(report_id):
        raise HTTPException(status_code=400, detail="Invalid report id")
    if format not in EXPORT_MEDIA_TYPES:
        raise HTTPException(status_code=422, detail="format must be json, html or csv")
    try:
        report = load_results_report(report_id, verify_membership=True)
    except ReportStorageError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    try:
        if format == "json":
            body = export_json(report)
        elif format == "html":
            body = export_html(report).encode("utf-8")
        else:
            body = export_csv_findings(report).encode("utf-8")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(
        content=body,
        media_type=EXPORT_MEDIA_TYPES[format],
        headers={
            "Content-Disposition": f'attachment; filename="{EXPORT_FILENAMES[format]}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
