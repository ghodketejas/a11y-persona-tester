"""Synth A11y local FastAPI backend and HTML dashboard."""
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .ai_summary import summarize
from .database import get_scan, list_scans, save_scan
from .personas import PERSONAS
from .scanner import ScanError, scan_site

ROOT = Path(__file__).parent
APP_DIR = ROOT.parent
# Load optional local secrets from synth-a11y/.env without overriding real env vars.
load_dotenv(APP_DIR / ".env", override=False)

app = FastAPI(title="Synth A11y Accessibility Tester", version="0.1.0")
app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")


class ScanRequest(BaseModel):
    url: str = Field(min_length=6, max_length=2048)
    task_target: str = Field(default="", max_length=100)
    use_ai: bool = False


@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/health")
def health():
    return {"ok": True, "app": "Synth A11y", "version": "0.1.0"}


@app.get("/api/personas")
def personas():
    return PERSONAS


@app.get("/api/scans")
def scans():
    return list_scans()


@app.get("/api/scans/{scan_id}")
def scan_detail(scan_id: str):
    scan = get_scan(scan_id)
    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found")
    return scan


@app.post("/api/scans")
async def create_scan(req: ScanRequest):
    try:
        result = await scan_site(req.url.strip(), req.task_target.strip())
    except ScanError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if req.use_ai:
        result["ai_summary"], result["ai_status"] = await summarize(result)
    return save_scan(result)
