"""Reuse one projection across exports, including explicit source deletion."""
import sqlite3
from contextlib import closing

import pytest

from okc.exporters.sqlite_exporter import SQLiteExporter, SQLiteExportError
from okc.models.knowledge_package import EvidenceSpan, KnowledgeObject, KnowledgePackage, Provenance
from okc.server.sqlite_reader import SQLiteKnowledgeReader


def package(key=None, source="a", tenant="t", silo="s", read=True):
    pkg = KnowledgePackage(package_id="demo", metadata={"permissions": {source: {"read": read}}})
    if key:
        pkg.objects.append(KnowledgeObject(
            object_id=key, title="demo", content=key,
            provenance=Provenance(source_platform="local", source_file="demo.txt",
                                  tenant_id=tenant, silo_id=silo, source_record_ids=["src:" + source]),
            evidence=[EvidenceSpan(span_id=key, message_id=key, timestamp="2026-01-01",
                                   role="user", content=key)],
        ))
    return pkg


def spans(path):
    with closing(sqlite3.connect(path)) as db:
        return sorted(db.execute("SELECT tenant_id, silo_id, span_id FROM evidence_spans"))


def test_revocation_purges_existing_versions_even_without_payload(tmp_path):
    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    for key in ("first", "second"):
        exporter.export(package(key), "t", "s", strict_permissions=True)
    exporter.export(package(read=False), "t", "s", strict_permissions=True)
    assert not SQLiteKnowledgeReader(str(path)).search("t", "s", "demo")
    assert not spans(path)


def test_scoped_snapshot_update_and_delete(tmp_path):
    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    reader = SQLiteKnowledgeReader(str(path))
    exporter.export(package("other", source="b"), "t", "s")
    for tenant, silo in [("t", "s"), ("u", "s"), ("t", "x")]:
        exporter.export(package("old", tenant=tenant, silo=silo), tenant, silo)
    exporter.export(package(), "t", "s")
    assert reader.search("t", "s", "old")  # empty incremental export
    exporter.export(package("new"), "t", "s", snapshot_source_ids={"a"})
    assert not reader.search("t", "s", "old")
    assert reader.search("t", "s", "new")
    assert ("t", "s", "old") not in spans(path)
    exporter.export(package(), "t", "s", snapshot_source_ids={"a"})
    assert not reader.search("t", "s", "new")
    assert reader.search("t", "s", "other")
    assert reader.search("u", "s", "old")
    assert reader.search("t", "x", "old")
    assert spans(path) == [("t", "s", "other"), ("t", "x", "old"), ("u", "s", "old")]


def test_failed_replacement_restores_objects_and_spans(tmp_path):
    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    exporter.export(package("old"), "t", "s")
    with closing(sqlite3.connect(path)) as db:
        db.execute("""CREATE TRIGGER reject_span BEFORE INSERT ON evidence_spans
                      BEGIN SELECT RAISE(ABORT, 'failed span'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="failed span"):
        exporter.export(package("new"), "t", "s", snapshot_source_ids={"a"})
    reader = SQLiteKnowledgeReader(str(path))
    assert reader.search("t", "s", "old")
    assert not reader.search("t", "s", "new")
    assert spans(path) == [("t", "s", "old")]


def test_snapshot_cannot_overwrite_another_source_with_same_object_id(tmp_path):
    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    exporter.export(package("same", source="b"), "t", "s")
    with pytest.raises(SQLiteExportError, match="outside this snapshot"):
        exporter.export(package("same"), "t", "s", snapshot_source_ids={"a"})
    exporter.export(package(), "t", "s", snapshot_source_ids={"a"})
    assert SQLiteKnowledgeReader(str(path)).search("t", "s", "same")
    assert spans(path) == [("t", "s", "same")]


def test_same_object_update_replaces_its_evidence(tmp_path):
    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    exporter.export(package("old"), "t", "s")
    exporter.export(package("other", source="b"), "t", "s")
    revised = package("new")
    revised.objects[0].object_id = "old"
    exporter.export(revised, "t", "s")
    reader = SQLiteKnowledgeReader(str(path))
    assert not reader.search("t", "s", "old")
    assert reader.search("t", "s", "new")
    assert spans(path) == [("t", "s", "new"), ("t", "s", "other")]


def test_snapshot_cannot_take_another_objects_span(tmp_path):
    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    exporter.export(package("old"), "t", "s")
    exporter.export(package("other", source="b"), "t", "s")
    revised = package("new")
    revised.objects[0].evidence[0].span_id = "other"
    with pytest.raises(SQLiteExportError, match="span"):
        exporter.export(revised, "t", "s", snapshot_source_ids={"a"})
    reader = SQLiteKnowledgeReader(str(path))
    assert sorted(row["id"] for row in reader.list_knowledge_objects("t", "s")) == ["old", "other"]
    with closing(sqlite3.connect(path)) as db:
        assert sorted(db.execute("SELECT object_id, span_id, content FROM evidence_spans")) == [
            ("old", "old", "old"), ("other", "other", "other")
        ]


def test_incremental_collision_cannot_change_source_ownership(tmp_path):
    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    exporter.export(package("same", source="b"), "t", "s")
    with pytest.raises(SQLiteExportError):
        exporter.export(package("same"), "t", "s")
    exporter.export(package(read=False), "t", "s", strict_permissions=True)
    assert SQLiteKnowledgeReader(str(path)).search("t", "s", "same")
    assert spans(path) == [("t", "s", "same")]


@pytest.mark.parametrize("field", ["tenant_id", "silo_id"])
def test_payload_free_denial_must_match_declared_scope(tmp_path, field):
    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    exporter.export(package("old"), "t", "s")
    denial = package(read=False)
    denial.metadata[field] = "foreign"
    with pytest.raises(SQLiteExportError):
        exporter.export(denial, "t", "s", strict_permissions=True)
    assert SQLiteKnowledgeReader(str(path)).search("t", "s", "old")
    assert spans(path) == [("t", "s", "old")]


@pytest.mark.parametrize("strict", [False, True])
def test_denial_survives_unrelated_span_collision(tmp_path, strict, caplog):
    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    reader = SQLiteKnowledgeReader(str(path))
    for tenant, silo in [("t", "s"), ("u", "s"), ("t", "x")]:
        exporter.export(package("revoked1", tenant=tenant, silo=silo), tenant, silo)
    exporter.export(package("revoked2"), "t", "s")
    exporter.export(package("protected", "b"), "t", "s")
    exporter.export(package("previous", "c"), "t", "s")

    mixed = package("replacement", "c")
    mixed.metadata["permissions"]["a"] = {"read": False}
    mixed.objects[0].evidence[0].span_id = "protected"
    with caplog.at_level("INFO", logger="okc.exporters.sqlite_exporter"):
        with pytest.raises(SQLiteExportError, match="span"):
            exporter.export(mixed, "t", "s", strict_permissions=strict, snapshot_source_ids={"c"})

    for current in (reader, SQLiteKnowledgeReader(str(path))):
        assert sorted(o["id"] for o in current.list_knowledge_objects("t", "s")) == [
            "previous", "protected"
        ]
        assert not current.search("t", "s", "revoked")
        assert current.search("t", "x", "revoked1")
        assert current.search("u", "s", "revoked1")
    with closing(sqlite3.connect(path)) as db:
        assert sorted(db.execute(
            "SELECT object_id, span_id, content FROM evidence_spans WHERE tenant_id='t' AND silo_id='s'"
        )) == [("previous", "previous", "previous"), ("protected", "protected", "protected")]
    assert ("t", "x", "revoked1") in spans(path)
    assert ("u", "s", "revoked1") in spans(path)
    assert "Committed SQLite revocations" in caplog.text

    restarted = SQLiteExporter(str(path))
    restarted.export(package(read=False), "t", "s")  # idempotent retry
    restarted.export(package("restored"), "t", "s", strict_permissions=True)
    assert reader.search("t", "s", "restored")
    assert ("t", "s", "restored") in spans(path)
    assert not reader.search("t", "s", "revoked")


def test_denial_survives_database_rollback_of_replacement(tmp_path):
    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    exporter.export(package("revoked"), "t", "s")
    exporter.export(package("previous", "b"), "t", "s")
    with closing(sqlite3.connect(path)) as db:
        db.execute("""CREATE TRIGGER reject_span BEFORE INSERT ON evidence_spans
                      BEGIN SELECT RAISE(ROLLBACK, 'failed span'); END""")
    mixed = package("replacement", "b")
    mixed.metadata["permissions"]["a"] = {"read": False}
    with pytest.raises(sqlite3.IntegrityError, match="failed span"):
        exporter.export(mixed, "t", "s", snapshot_source_ids={"b"})
    assert [o["id"] for o in SQLiteKnowledgeReader(str(path)).list_knowledge_objects("t", "s")] == [
        "previous"
    ]
    assert spans(path) == [("t", "s", "previous")]


def test_denial_cannot_be_undone_by_unattributed_payload(tmp_path):
    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    exporter.export(package("revoked"), "t", "s")
    mixed = package("revoked", read=False)
    mixed.objects[0].provenance.source_record_ids = ["opaque"]
    with pytest.raises(SQLiteExportError, match="source"):
        exporter.export(mixed, "t", "s")
    assert not SQLiteKnowledgeReader(str(path)).list_knowledge_objects("t", "s")
    assert not spans(path)


def test_malformed_stored_provenance_cannot_block_known_denial(tmp_path):
    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    exporter.export(package("revoked"), "t", "s")
    exporter.export(package("unresolved", "b"), "t", "s")
    with closing(sqlite3.connect(path)) as db:
        db.execute("UPDATE knowledge_objects SET raw_json='{' WHERE object_id='unresolved'")
        db.commit()
    with pytest.raises(SQLiteExportError, match="provenance"):
        exporter.export(package(read=False), "t", "s")
    assert not SQLiteKnowledgeReader(str(path)).search("t", "s", "revoked")
    assert spans(path) == [("t", "s", "unresolved")]


@pytest.mark.parametrize("conflict", ["object", "span"])
def test_mixed_denial_does_not_transfer_revoked_ids(tmp_path, conflict):
    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    exporter.export(package("revoked"), "t", "s")
    mixed = package("replacement", "b")
    if conflict == "object":
        mixed.objects[0].object_id = "revoked"
    else:
        mixed.objects[0].evidence[0].span_id = "revoked"
    mixed.metadata["permissions"]["a"] = {"read": False}
    with pytest.raises(SQLiteExportError, match="ownership"):
        exporter.export(mixed, "t", "s")
    assert not SQLiteKnowledgeReader(str(path)).list_knowledge_objects("t", "s")
    assert not spans(path)


def test_mixed_denial_rejects_invalid_grant_but_accepts_corrected_retry(tmp_path):
    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    exporter.export(package("revoked"), "t", "s")
    exporter.export(package("previous", "b"), "t", "s")
    mixed = package("replacement", "b")
    mixed.metadata["permissions"] = {"a": {"read": False}, "b": {"read": "false"}}
    with pytest.raises(SQLiteExportError, match="permission"):
        exporter.export(mixed, "t", "s", strict_permissions=True, snapshot_source_ids={"b"})
    assert spans(path) == [("t", "s", "previous")]
    mixed.metadata["permissions"]["b"]["read"] = True
    exporter.export(mixed, "t", "s", strict_permissions=True, snapshot_source_ids={"b"})
    assert spans(path) == [("t", "s", "replacement")]
    assert [o["id"] for o in SQLiteKnowledgeReader(str(path)).list_knowledge_objects("t", "s")] == [
        "replacement"
    ]
