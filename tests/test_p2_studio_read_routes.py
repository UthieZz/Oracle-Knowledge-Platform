"""P2 Studio local read-route HTTP contract tests.

Locks the three routes expected by studio/src/services/localApiStore.ts:
  GET  /api/dashboard
  GET  /api/knowledge-objects
  POST /api/search

Uses the real SQLiteKnowledgeReader against a temporary DB. No mocks on the
persistence/retrieval boundary. Fail-closed behavior for missing scope is
required by ADR-0001.
"""

from __future__ import annotations

import sqlite3
import sys
import io
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from okc.server import app as server_app


@pytest.fixture
def client():
    server_app.app.config["TESTING"] = True
    with server_app.app.test_client() as c:
        yield c


@pytest.fixture
def populated_db(tmp_path, monkeypatch):
    db_path = tmp_path / "test_okp.db"
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE knowledge_objects (
            object_id TEXT PRIMARY KEY,
            tenant_id TEXT NOT NULL,
            silo_id TEXT NOT NULL,
            source_platform TEXT NOT NULL,
            title TEXT,
            content TEXT,
            raw_json TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    rows = [
        ("obj-1", "tenant-a", "silo-a", "chatgpt", "Alpha title", "alpha content about foo", "{}", "2026-01-01T00:00:00"),
        ("obj-2", "tenant-a", "silo-a", "gemini", "Beta title", "beta content about bar", "{}", "2026-01-02T00:00:00"),
        ("obj-3", "tenant-b", "silo-b", "chatgpt", "Gamma title", "gamma content", "{}", "2026-01-03T00:00:00"),
    ]
    cur.executemany(
        "INSERT INTO knowledge_objects VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(server_app, "DB_PATH", str(db_path))
    return db_path


def test_dashboard_returns_scoped_stats(client, populated_db):
    resp = client.get("/api/dashboard?tenant_id=tenant-a&silo_id=silo-a")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["knowledge_objects"] == 2
    assert body["platforms"] == 2
    assert body["conversations"] == 0


def test_dashboard_fail_closed_on_missing_scope(client, populated_db):
    resp = client.get("/api/dashboard")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["knowledge_objects"] == 0
    assert body["platforms"] == 0


def test_knowledge_objects_returns_scoped_list(client, populated_db):
    resp = client.get("/api/knowledge-objects?tenant_id=tenant-a&silo_id=silo-a&limit=10")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["count"] == 2
    ids = {o["id"] for o in body["objects"]}
    assert ids == {"obj-1", "obj-2"}
    # Cross-scope object is absent
    assert "obj-3" not in ids


def test_knowledge_objects_cross_tenant_empty(client, populated_db):
    resp = client.get("/api/knowledge-objects?tenant_id=tenant-x&silo_id=silo-a")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["count"] == 0
    assert body["objects"] == []


def test_search_returns_matching_results(client, populated_db):
    resp = client.post(
        "/api/search",
        json={"query": "foo", "tenant_id": "tenant-a", "silo_id": "silo-a", "limit": 10},
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["count"] == 1
    assert body["results"][0]["id"] == "obj-1"
    assert "foo" in body["results"][0]["snippet"] or "foo" in body["results"][0]["content"]


def test_search_fail_closed_missing_query_or_scope(client, populated_db):
    # missing query
    resp = client.post(
        "/api/search",
        json={"tenant_id": "tenant-a", "silo_id": "silo-a"},
    )
    assert resp.status_code == 200
    assert resp.get_json()["count"] == 0

    # missing scope
    resp = client.post("/api/search", json={"query": "foo"})
    assert resp.status_code == 200
    assert resp.get_json()["count"] == 0


def test_empty_db_returns_empty(client, tmp_path, monkeypatch):
    empty = tmp_path / "empty.db"
    empty.touch()
    monkeypatch.setattr(server_app, "DB_PATH", str(empty))
    resp = client.get("/api/dashboard?tenant_id=t&silo_id=s")
    assert resp.status_code == 200
    assert resp.get_json()["knowledge_objects"] == 0


def test_upload_compile_read_with_hard_defaults(client, tmp_path, monkeypatch):
    """Locks the local pilot default scope alignment.

    Upload omits tenant/silo → server hard-defaults to tenant_default/silo_default.
    Compile persists KnowledgeObjects under that scope.
    Read with the matching scope (what Studio LocalApiStore now defaults to)
    returns the compiled objects. This prevents the empty Knowledge Objects view.
    """
    upload_dir = tmp_path / "uploads"
    db_path = tmp_path / "pilot.db"
    monkeypatch.setenv("OKC_UPLOAD_DIR", str(upload_dir))
    server_app.UPLOAD_DIR = upload_dir
    monkeypatch.setattr(server_app, "DB_PATH", str(db_path))
    monkeypatch.delenv("OKP_TENANT_ID", raising=False)
    monkeypatch.delenv("OKP_SILO_ID", raising=False)

    content = b"# Default scope pilot\nThis knowledge object must appear under tenant_default/silo_default.\n"
    data = {"file": (io.BytesIO(content), "pilot.md")}
    upload = client.post("/api/import/upload", data=data, content_type="multipart/form-data")
    assert upload.status_code == 200
    job_id = upload.get_json()["job_id"]

    job = server_app._get_job(job_id)
    assert job["tenant_id"] == "tenant_default"
    assert job["silo_id"] == "silo_default"

    # Run pipeline synchronously (endpoint starts a thread)
    server_app._run_pipeline(job_id)
    job = server_app._get_job(job_id)
    assert job["status"] == "completed", job.get("message")

    resp = client.get(
        "/api/knowledge-objects?tenant_id=tenant_default&silo_id=silo_default&limit=10"
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["count"] >= 1
    titles = [o.get("title", "") for o in body["objects"]]
    assert any("Default scope pilot" in t or "pilot" in t.lower() for t in titles)

    # Wrong scope remains empty
    wrong = client.get("/api/knowledge-objects?tenant_id=default&silo_id=default")
    assert wrong.get_json()["count"] == 0

