"""Synth A11y local FastAPI backend and HTML dashboard."""
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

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

ROOT = Path(__file__).parent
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
    return FileResponse(ROOT / "static" / "index.html")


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
                "Checkpoint 4 validates profiles and evaluates proposed actions "
                "programmatically. Generic scans are not persona-constrained task runs."
            ),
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
    proposal = ProposedAction(
        action=req.action,
        key=req.key,
        text=req.text,
        viewport_width=req.viewport_width,
        zoom_percent=req.zoom_percent,
        scroll_delta_y=req.scroll_delta_y,
    )
    decision = evaluate_action(profile, proposal)
    return decision.model_dump(mode="json")


@app.get("/api/scans")
def scans():
    return list_scans()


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
