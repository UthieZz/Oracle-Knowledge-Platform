"""Regression tests for EvidenceSpan preservation through compilation and SQLite.

Locks:
- PackageCompiler deep-copies EvidenceSpan fields (span_id, message_id, role,
  timestamp, content) unchanged.
- SQLiteExporter persists full object (including evidence timestamps) in
  knowledge_objects.raw_json.
- evidence_spans relational table stores span_id, object_id, message_id, role,
  content (timestamp intentionally omitted from table schema).
- SQLiteKnowledgeReader returns raw_json from which the original EvidenceSpan
  can be rehydrated intact.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from okc.compiler.package_compiler import PackageCompiler
from okc.exporters.sqlite_exporter import SQLiteExporter
from okc.models.knowledge_package import (
    EvidenceSpan,
    KnowledgeObject,
    KnowledgePackage,
    Provenance,
)
from okc.server.sqlite_reader import SQLiteKnowledgeReader


def _prov():
    return Provenance(
        source_platform="local",
        source_file="source.txt",
        source_record_ids=["src:msg-1"],
        tenant_id="t1",
        silo_id="s1",
    )


def _span(span_id="sp1", message_id="msg-1", role="user", timestamp="2026-12-07T02:00:00+00:00", content="evidence body"):
    return EvidenceSpan(
        span_id=span_id,
        message_id=message_id,
        role=role,
        timestamp=timestamp,
        content=content,
    )


def _pkg_with_span():
    obj = KnowledgeObject(
        object_id="o1",
        title="t",
        provenance=_prov(),
        content="object content",
        evidence=[_span()],
    )
    return KnowledgePackage(package_id="p1", objects=[obj])


def test_compiler_preserves_evidence_span_fields():
    pkg = _pkg_with_span()
    original_span = pkg.objects[0].evidence[0]

    compiled = PackageCompiler().compile(pkg)

    assert compiled is not pkg
    assert len(compiled.objects[0].evidence) == 1
    span = compiled.objects[0].evidence[0]
    assert span.span_id == original_span.span_id
    assert span.message_id == original_span.message_id
    assert span.role == original_span.role
    assert span.timestamp == original_span.timestamp
    assert span.content == original_span.content
    # Input unchanged
    assert pkg.objects[0].evidence[0].timestamp == original_span.timestamp


def test_sqlite_export_preserves_evidence_in_raw_json_and_table(tmp_path: Path):
    pkg = _pkg_with_span()
    compiled = PackageCompiler().compile(pkg)
    db = tmp_path / "evidence.db"

    SQLiteExporter(str(db)).export(compiled, "t1", "s1")

    # Relational table omits timestamp (current schema contract)
    with sqlite3.connect(db) as conn:
        cur = conn.cursor()
        cur.execute("PRAGMA table_info(evidence_spans)")
        columns = {row[1] for row in cur.fetchall()}
        assert "timestamp" not in columns
        assert {"span_id", "object_id", "message_id", "role", "content"}.issubset(columns)

        cur.execute("SELECT span_id, message_id, role, content FROM evidence_spans WHERE object_id = ?", ("o1",))
        row = cur.fetchone()
        assert row is not None
        assert row[0] == "sp1"
        assert row[1] == "msg-1"
        assert row[2] == "user"
        assert row[3] == "evidence body"

    # raw_json preserves the full EvidenceSpan including timestamp
    reader = SQLiteKnowledgeReader(str(db))
    rows = reader.list_knowledge_objects("t1", "s1")
    assert len(rows) == 1
    raw = json.loads(rows[0]["raw_json"])
    evidence = raw["evidence"]
    assert len(evidence) == 1
    assert evidence[0]["span_id"] == "sp1"
    assert evidence[0]["message_id"] == "msg-1"
    assert evidence[0]["role"] == "user"
    assert evidence[0]["timestamp"] == "2026-12-07T02:00:00+00:00"
    assert evidence[0]["content"] == "evidence body"

    # Rehydrate confirms intact
    rehydrated_obj = KnowledgeObject.model_validate_json(rows[0]["raw_json"])
    assert rehydrated_obj.evidence[0].timestamp == "2026-12-07T02:00:00+00:00"
