"""P2 Studio ↔ local OKC API contract verification.

Locks the actual response shapes of the endpoints expected by
studio/src/services/apiService.ts. Does not claim authentication
or multi-tenant authorization (local pilot accepts client-supplied
tenant/silo and falls back to defaults).

Known mismatch (recorded, not papered over):
  Client IngestResponse interface expects file_path, tenant_id, silo_id.
  Server returns {job_id, status, message}. Job stores the scope internally.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from okc.server import app as server_app


@pytest.fixture
def client():
    server_app.app.config["TESTING"] = True
    with server_app.app.test_client() as c:
        yield c
    with server_app._jobs_lock:
        server_app._jobs.clear()


def test_upload_returns_job_id_status_message(client, tmp_path, monkeypatch):
    """POST /api/import/upload returns the actual contract used by the server."""
    monkeypatch.setenv("OKC_UPLOAD_DIR", str(tmp_path))
    # Force re-read of UPLOAD_DIR if module-level; tests use the live module.
    server_app.UPLOAD_DIR = tmp_path

    data = {
        "file": (io.BytesIO(b"# P2 contract test\n"), "contract.md"),
        "tenant_id": "contract-tenant",
        "silo_id": "contract-silo",
    }
    resp = client.post(
        "/api/import/upload",
        data=data,
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert set(body.keys()) >= {"job_id", "status", "message"}
    assert body["status"] == "idle"
    assert body["job_id"].startswith("job_")
    # Explicitly does NOT return the fields the TS interface currently declares
    assert "file_path" not in body
    assert "tenant_id" not in body
    assert "silo_id" not in body

    # Scope is stored on the job
    job = server_app._get_job(body["job_id"])
    assert job is not None
    assert job["tenant_id"] == "contract-tenant"
    assert job["silo_id"] == "contract-silo"
    assert Path(job["file_path"]).exists()


def test_upload_rejects_missing_file(client):
    resp = client.post("/api/import/upload", data={}, content_type="multipart/form-data")
    assert resp.status_code == 400
    assert "file" in resp.get_json().get("error", "")


def test_upload_rejects_unsupported_extension(client, tmp_path, monkeypatch):
    monkeypatch.setenv("OKC_UPLOAD_DIR", str(tmp_path))
    server_app.UPLOAD_DIR = tmp_path
    data = {"file": (io.BytesIO(b"exe"), "bad.exe")}
    resp = client.post("/api/import/upload", data=data, content_type="multipart/form-data")
    assert resp.status_code == 400
    assert "unsupported extension" in resp.get_json().get("error", "")


def test_compile_requires_job_id(client):
    resp = client.post("/api/compile", json={})
    assert resp.status_code == 400
    assert "job_id" in resp.get_json().get("error", "")


def test_compile_unknown_job(client):
    resp = client.post("/api/compile", json={"job_id": "job_does_not_exist"})
    assert resp.status_code == 404


def test_status_returns_contract_fields(client):
    job_id = "job_contract_status"
    server_app._set_job(
        job_id,
        status="running",
        progress=42,
        message="Compiling",
        tenant_id="t",
        silo_id="s",
    )
    resp = client.get(f"/api/pipeline/status?job_id={job_id}")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["job_id"] == job_id
    assert body["status"] == "running"
    assert body["progress"] == 42
    assert body["message"] == "Compiling"
    # Matches PipelineStatus interface
    assert set(body.keys()) >= {"job_id", "status", "progress", "message"}


def test_status_missing_job_id(client):
    resp = client.get("/api/pipeline/status")
    assert resp.status_code == 400


def test_upload_defaults_scope_when_omitted(client, tmp_path, monkeypatch):
    """Client-supplied scope is optional; falls back to env or hard defaults."""
    monkeypatch.setenv("OKC_UPLOAD_DIR", str(tmp_path))
    server_app.UPLOAD_DIR = tmp_path
    monkeypatch.delenv("OKP_TENANT_ID", raising=False)
    monkeypatch.delenv("OKP_SILO_ID", raising=False)

    data = {"file": (io.BytesIO(b"x"), "note.txt")}
    resp = client.post("/api/import/upload", data=data, content_type="multipart/form-data")
    assert resp.status_code == 200
    job_id = resp.get_json()["job_id"]
    job = server_app._get_job(job_id)
    assert job["tenant_id"] == "tenant_default"
    assert job["silo_id"] == "silo_default"
