import os
from pathlib import Path

os.environ["DATABASE_PATH"] = str(Path(__file__).parent / "test_scans.sqlite3")

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.scanner import DEMO_URL, validate_public_url

client = TestClient(app)


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_home_served():
    response = client.get("/")
    assert response.status_code == 200
    assert "Synth A11y" in response.text


@pytest.mark.parametrize("url", [
    "http://localhost:8000", "http://127.0.0.1", "http://10.0.0.1",
    "http://192.168.1.1", "file:///etc/passwd", "http://example.com:8888",
])
def test_block_nonpublic_url(url):
    with pytest.raises(ValueError):
        validate_public_url(url, resolve_dns=False)


def test_demo_scan():
    response = client.post("/api/scans", json={"url": DEMO_URL, "task_target": "Contact us"})
    assert response.status_code == 200, response.text
    result = response.json()
    kinds = {x["id"] for x in result["issues"]}
    assert "html-lang" in kinds
    assert "image-alt" in kinds
    assert "form-label" in kinds
    assert "heading-order" in kinds
    assert "custom-control" in kinds
    assert result["keyboard"]["task_status"] == "reachable"
    assert result["summary"]["total_issues"] >= 5
    assert client.get("/api/scans/"+result["id"]).status_code == 200
    assert any(x["id"]==result["id"] for x in client.get("/api/scans").json())
