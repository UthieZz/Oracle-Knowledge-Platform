"""Regression: SQLite export and query integrity contracts.

Locks:
- Tenant/silo isolation (no cross-boundary reads).
- Missing or unreadable DB returns empty collections (pilot-safe).
- Empty package export succeeds.
- Search is scoped to the requesting tenant/silo.
- Special characters in search do not raise.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from okc.exporters.sqlite_exporter import SQLiteExporter
from okc.models.knowledge_package import (
    KnowledgeObject,
    KnowledgePackage,
    Provenance,
)
from okc.server.sqlite_reader import SQLiteKnowledgeReader


def _prov(tenant: str = "t1", silo: str = "s1") -> Provenance:
    return Provenance(
        source_platform="local",
        source_file="source.txt",
        source_record_ids=["src:msg-1"],
        tenant_id=tenant,
        silo_id=silo,
    )


def _obj(object_id: str = "obj1", title: str = "Alpha Title", content: str = "alpha content body", tenant: str = "t1", silo: str = "s1") -> KnowledgeObject:
    return KnowledgeObject(
        object_id=object_id,
        title=title,
        content=content,
        provenance=_prov(tenant, silo),
        evidence=[],
    )


def test_tenant_silo_isolation_on_list_and_search(tmp_path: Path):
    """Objects exported for t1/s1 are invisible to t2/s2 and visible only to matching identity."""
    pkg = KnowledgePackage(package_id="pkg-test", objects=[_obj(title="Secret Alpha", content="classified payload")])
    db = str(tmp_path / "iso.db")
    SQLiteExporter(db).export(pkg, tenant_id="t1", silo_id="s1")

    reader = SQLiteKnowledgeReader(db)

    # Matching identity sees the object
    hits = reader.list_knowledge_objects("t1", "s1")
    assert len(hits) == 1
    assert hits[0]["object_id"] == "obj1"
    assert "Secret Alpha" in hits[0]["title"]

    # Other tenant/silo sees nothing
    assert reader.list_knowledge_objects("t2", "s2") == []
    assert reader.list_knowledge_objects("t1", "s2") == []
    assert reader.list_knowledge_objects("t2", "s1") == []

    # Search is also isolated
    search_hits = reader.search("t1", "s1", "classified")
    assert len(search_hits) == 1
    assert reader.search("t2", "s2", "classified") == []
    assert reader.search("t1", "s2", "Secret") == []


def test_missing_db_returns_empty(tmp_path: Path):
    """Missing DB file is treated as empty (no exception)."""
    missing = str(tmp_path / "does_not_exist.db")
    reader = SQLiteKnowledgeReader(missing)
    assert reader.list_knowledge_objects("t1", "s1") == []
    assert reader.search("t1", "s1", "anything") == []
    assert reader.db_readable() is False
    assert reader.get_dashboard_stats("t1", "s1")["knowledge_objects"] == 0


def test_corrupt_db_returns_empty(tmp_path: Path):
    """Corrupt/unreadable SQLite file does not raise; returns empty collections."""
    bad = tmp_path / "corrupt.db"
    bad.write_bytes(b"this is not a sqlite database at all")
    reader = SQLiteKnowledgeReader(str(bad))
    assert reader.list_knowledge_objects("t1", "s1") == []
    assert reader.search("t1", "s1", "q") == []
    assert reader.db_readable() is False


def test_empty_package_export_succeeds(tmp_path: Path):
    """Empty package export creates a usable DB and subsequent reads return empty."""
    pkg = KnowledgePackage(package_id="pkg-test", objects=[])
    db = str(tmp_path / "empty.db")
    SQLiteExporter(db).export(pkg, tenant_id="t1", silo_id="s1")

    reader = SQLiteKnowledgeReader(db)
    assert reader.list_knowledge_objects("t1", "s1") == []
    assert reader.db_readable() is True
    # Tables exist but are empty
    with sqlite3.connect(db) as conn:
        count = conn.execute("SELECT COUNT(*) FROM knowledge_objects").fetchone()[0]
    assert count == 0


def test_search_special_characters_do_not_raise(tmp_path: Path):
    """Search terms containing SQL-like characters are treated as literals and do not error."""
    pkg = KnowledgePackage(package_id="pkg-test", objects=[_obj(title="Normal", content="plain text")])
    db = str(tmp_path / "special.db")
    SQLiteExporter(db).export(pkg, tenant_id="t1", silo_id="s1")

    reader = SQLiteKnowledgeReader(db)
    # These should not raise; parameterized queries protect against injection
    for term in ["%", "_", "' OR 1=1 --", "'; DROP TABLE knowledge_objects; --", "alpha"]:
        hits = reader.search("t1", "s1", term)
        assert isinstance(hits, list)


def test_mismatched_provenance_refuses_export(tmp_path: Path):
    """Exporter refuses the whole export when any object provenance does not match target."""
    from okc.exporters.sqlite_exporter import SQLiteExportError

    pkg = KnowledgePackage(package_id="pkg-test", objects=[
        _obj(object_id="good", tenant="t1", silo="s1"),
        _obj(object_id="bad", tenant="other", silo="s1"),
    ])
    db = str(tmp_path / "refuse.db")
    with pytest.raises(SQLiteExportError):
        SQLiteExporter(db).export(pkg, tenant_id="t1", silo_id="s1")

    # No partial write: DB either absent or empty of the bad object
    if Path(db).exists():
        with sqlite3.connect(db) as conn:
            count = conn.execute("SELECT COUNT(*) FROM knowledge_objects").fetchone()[0]
        assert count == 0
