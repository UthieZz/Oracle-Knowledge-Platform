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


@pytest.mark.parametrize("strict", [False, True])
@pytest.mark.parametrize("conflict", ["object", "span"])
@pytest.mark.parametrize("restart", [False, True])
def test_identical_mixed_denial_retry_cannot_transfer_revoked_ids(
    tmp_path, strict, conflict, restart,
):
    import subprocess
    import sys
    from pathlib import Path

    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    for tenant, silo in [("t", "s"), ("u", "s"), ("t", "x")]:
        exporter.export(package("revoked", tenant=tenant, silo=silo), tenant, silo)
    exporter.export(package("protected", "c"), "t", "s")
    exporter.export(package("previous", "b"), "t", "s")
    mixed = package("replacement", "b")
    mixed.metadata["permissions"]["a"] = {"read": False}
    if conflict == "object":
        mixed.objects[0].object_id = "revoked"
    else:
        mixed.objects[0].evidence[0].span_id = "revoked"

    kwargs = {"strict_permissions": strict, "snapshot_source_ids": {"b"}}
    expected_spans = [
        ("t", "s", "previous"), ("t", "s", "protected"),
        ("t", "x", "revoked"), ("u", "s", "revoked"),
    ]

    def assert_protected():
        reader = SQLiteKnowledgeReader(str(path))
        assert sorted(o["id"] for o in reader.list_knowledge_objects("t", "s")) == [
            "previous", "protected"
        ]
        assert not reader.search("t", "s", "revoked")
        assert reader.search("t", "x", "revoked")
        assert reader.search("u", "s", "revoked")
        assert spans(path) == expected_spans

    with pytest.raises(SQLiteExportError, match="ownership"):
        exporter.export(mixed, "t", "s", **kwargs)
    assert_protected()

    if restart:
        # Use a new Python interpreter, not just a replacement exporter instance.
        result = subprocess.run(
            [sys.executable, "-c", '''
import sys
from okc.exporters.sqlite_exporter import SQLiteExporter, SQLiteExportError
from okc.models.knowledge_package import KnowledgePackage
try:
    SQLiteExporter(sys.argv[1]).export(
        KnowledgePackage.model_validate_json(sys.stdin.read()), "t", "s",
        strict_permissions=sys.argv[2] == "True", snapshot_source_ids={"b"})
except SQLiteExportError as exc:
    if "ownership" not in str(exc):
        raise
    sys.exit(42)
''', str(path), str(strict)],
            cwd=Path(__file__).resolve().parents[1],
            input=mixed.model_dump_json(), text=True, capture_output=True, timeout=30,
        )
        assert result.returncode == 42, result.stderr
    else:
        with pytest.raises(SQLiteExportError, match="ownership"):
            exporter.export(mixed, "t", "s", **kwargs)
    assert_protected()


def test_revocation_history_survives_legacy_upgrade_and_regrant(tmp_path):
    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    original = package("key")
    obj = original.objects[0]
    obj.title, obj.content, obj.evidence[0].content = "private title", "private body", "private span"
    exporter.export(original, "t", "s")
    with closing(sqlite3.connect(path)) as db:
        # Simulate a populated pre-metadata projection.
        db.execute("DROP TABLE IF EXISTS revoked_identities")
    exporter = SQLiteExporter(str(path))
    reader = SQLiteKnowledgeReader(str(path))
    assert reader.search("t", "s", "private")
    for _ in range(2):
        exporter.export(package(read=False), "t", "s")
    assert not reader.search("t", "s", "private")
    assert not spans(path)
    with closing(sqlite3.connect(path)) as db:
        assert "private" not in " ".join(db.iterdump())
        assert db.execute("SELECT count(*) FROM revoked_identities").fetchone() == (2,)
    for source, grant in [("a", None), ("a", 1), ("b", True), ("", True)]:
        retry = package("key", source)
        retry.metadata["permissions"] = {} if grant is None else {source: {"read": grant}}
        with pytest.raises(SQLiteExportError, match="ownership"):
            exporter.export(retry, "t", "s")
    exporter.export(package("key"), "t", "s", strict_permissions=True)
    assert reader.search("t", "s", "key")
    assert spans(path) == [("t", "s", "key")]
    with pytest.raises(SQLiteExportError, match="ownership"):
        exporter.export(package("key", "b"), "t", "s", snapshot_source_ids={"a"})
    assert spans(path) == [("t", "s", "key")]


def test_revocation_history_and_delete_are_atomic(tmp_path):
    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    exporter.export(package("key"), "t", "s")
    with closing(sqlite3.connect(path)) as db:
        db.execute("""CREATE TRIGGER fail_delete BEFORE DELETE ON knowledge_objects
                      BEGIN SELECT RAISE(ROLLBACK, 'delete failed'); END""")
        with pytest.raises(sqlite3.IntegrityError, match="delete failed"):
            exporter.export(package(read=False), "t", "s")
        assert db.execute("SELECT count(*) FROM revoked_identities").fetchone() == (0,)
    assert spans(path) == [("t", "s", "key")]


def test_revoked_span_requires_same_parent_and_all_source_grants(tmp_path):
    exporter = SQLiteExporter(str(tmp_path / "projection.db"))
    pkg = package("key")
    pkg.objects[0].provenance.source_record_ids.append("src:b")
    pkg.metadata["permissions"]["b"] = {"read": True}
    exporter.export(pkg, "t", "s")
    exporter.export(package(read=False), "t", "s")
    del pkg.metadata["permissions"]["b"]
    with pytest.raises(SQLiteExportError, match="ownership"):
        exporter.export(pkg, "t", "s")
    pkg.metadata["permissions"]["b"] = {"read": True}
    pkg.objects[0].object_id = "other"
    with pytest.raises(SQLiteExportError, match="ownership"):
        exporter.export(pkg, "t", "s")
    pkg.objects[0].object_id = "key"
    exporter.export(pkg, "t", "s")


def test_missing_legacy_owner_blocks_mixed_writes_without_guessing(tmp_path):
    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    exporter.export(package("known"), "t", "s")
    exporter.export(package("legacy", "b"), "t", "s")
    with closing(sqlite3.connect(path)) as db:
        db.execute("UPDATE knowledge_objects SET raw_json=NULL WHERE object_id='legacy'")
        db.commit()
    mixed = package("new", "c")
    mixed.metadata["permissions"]["a"] = {"read": False}
    with pytest.raises(SQLiteExportError, match="provenance"):
        exporter.export(mixed, "t", "s")
    assert spans(path) == [("t", "s", "legacy")]


def test_direct_file_identity_survives_edit_and_separates_identical_sources(tmp_path):
    from okc.importers.text_importer import PlainTextImporter

    importer = PlainTextImporter()
    left, right = tmp_path / "a.md", tmp_path / "b.md"
    for file in (left, right):
        file.write_text("shared words", encoding="utf-8")
    a, b = (importer.process(str(file), "t", "s") for file in (left, right))
    owner = a.objects[0].provenance.source_record_ids[0]
    assert owner != b.objects[0].provenance.source_record_ids[0]
    assert str(tmp_path) not in owner
    assert "src:" + owner in a.objects[0].provenance.source_record_ids
    assert a.metadata["content_hash"] == b.metadata["content_hash"]
    left.write_text("private revision", encoding="utf-8")
    edited = importer.process(str(left), "t", "s")
    assert edited.objects[0].object_id == a.objects[0].object_id
    assert edited.objects[0].provenance.source_record_ids[0] == owner
    path = tmp_path / "projection.db"
    reader = SQLiteKnowledgeReader(str(path))
    for pkg in (a, b, edited):
        SQLiteExporter(str(path)).export(pkg, "t", "s")
    assert len(spans(path)) == 2
    assert len(reader.search("t", "s", "shared")) == 1
    for _ in range(2):
        SQLiteExporter(str(path)).export(package(source=owner, read=False), "t", "s")
    assert not reader.search("t", "s", "revision")
    assert len(reader.search("t", "s", "shared")) == len(spans(path)) == 1
    with pytest.raises(SQLiteExportError):
        SQLiteExporter(str(path)).export(edited, "t", "s")
    edited.metadata["permissions"] = {owner: {"read": True}}
    SQLiteExporter(str(path)).export(edited, "t", "s", strict_permissions=True)
    assert reader.search("t", "s", "revision")


@pytest.mark.parametrize("strict", [True, False])
def test_existing_raw_text_denial_no_hash_only_restore(tmp_path, strict):
    import hashlib
    from okc.importers.text_importer import PlainTextImporter

    file = tmp_path / "source.md"
    file.write_text("secret canary", encoding="utf-8")
    raw = hashlib.sha256(file.read_bytes()).hexdigest()[:16]
    pkg = PlainTextImporter().process(str(file), "t", "s")
    obj = pkg.objects[0]
    obj.provenance.source_record_ids = [raw]
    obj.object_id = "text_" + raw
    obj.evidence[0].span_id = obj.object_id + "_span_0"
    obj.evidence[0].message_id = raw
    path = tmp_path / "projection.db"
    SQLiteExporter(str(path))
    # Seed a historical row directly, independent of new insertion policy.
    with closing(sqlite3.connect(path)) as db:
        db.execute("INSERT INTO knowledge_objects(object_id,tenant_id,silo_id,source_platform,title,content,raw_json) VALUES (?, 't','s','local_file',?,?,?)",
                   (obj.object_id, obj.title, obj.content, obj.model_dump_json()))
        db.execute("INSERT INTO evidence_spans(span_id,object_id,tenant_id,silo_id,content) VALUES (?,?,'t','s',?)",
                   (obj.evidence[0].span_id, obj.object_id, obj.content))
        db.commit()
    for _ in range(2):
        SQLiteExporter(str(path)).export(package(source=raw, read=False), "t", "s", strict_permissions=strict)
        assert not SQLiteKnowledgeReader(str(path)).search("t", "s", "canary")
        assert not spans(path)
    with closing(sqlite3.connect(path)) as db:
        dump = " ".join(db.iterdump())
        assert "canary" not in dump and str(file) not in dump
    pkg.metadata["permissions"] = {raw: {"read": True}}
    with pytest.raises(SQLiteExportError):
        SQLiteExporter(str(path)).export(pkg, "t", "s")
    fresh = PlainTextImporter().process(str(file), "t", "s")
    with pytest.raises(SQLiteExportError):
        SQLiteExporter(str(path)).export(fresh, "t", "s")
    owner = fresh.objects[0].provenance.source_record_ids[0]
    for conflict in ("object", "span"):
        other = package("unrelated", "other")
        if conflict == "object":
            other.objects[0].object_id = fresh.objects[0].object_id
        else:
            other.objects[0].evidence[0].span_id = fresh.objects[0].evidence[0].span_id
        with pytest.raises(SQLiteExportError):
            SQLiteExporter(str(path)).export(other, "t", "s")
    fresh.metadata["permissions"] = {owner: {"read": True}, raw: {"read": False}}
    with pytest.raises(SQLiteExportError):
        SQLiteExporter(str(path)).export(fresh, "t", "s")
    fresh.metadata["permissions"] = {owner: {"read": True}}
    SQLiteExporter(str(path)).export(fresh, "t", "s", strict_permissions=True)
    assert SQLiteKnowledgeReader(str(path)).search("t", "s", "canary")
    SQLiteExporter(str(path)).export(package(source=raw, read=False), "t", "s")
    assert not SQLiteKnowledgeReader(str(path)).search("t", "s", "canary")
    assert not spans(path)


def test_unowned_rows_quarantined_on_deny(tmp_path):
    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    exporter.export(package("opaque"), "t", "s")
    with closing(sqlite3.connect(path)) as db:
        db.execute("UPDATE knowledge_objects SET raw_json=NULL")
        db.commit()
    with pytest.raises(SQLiteExportError, match="provenance"):
        exporter.export(package(read=False), "t", "s")
    reader = SQLiteKnowledgeReader(str(path))
    assert not reader.list_knowledge_objects("t", "s")
    assert not reader.search("t", "s", "opaque")
    with pytest.raises(SQLiteExportError):
        exporter.export(package("opaque", "other"), "t", "s")


def test_connector_scoped_marker_wins_over_temporary_file_and_content(tmp_path):
    from okc.connect.interfaces import SyncEvent
    from okc.connect.knowledge_accumulator import KnowledgeAccumulator

    acc = KnowledgeAccumulator()
    db = tmp_path / "db"
    def event(name, text, kind):
        acc.process(SyncEvent(event_id=name + text, source="folder", tenant_id="t", silo_id="s",
                              kind=kind, payload={"object_id": name, "text": text}))
        SQLiteExporter(str(db)).export(acc.package, "t", "s")

    event("one", "match", "create")
    event("two", "match", "create")
    assert len(spans(db)) == 2
    event("one", "revision", "update")
    reader = SQLiteKnowledgeReader(str(db))
    assert len(reader.search("t", "s", "match")) == len(reader.search("t", "s", "revision")) == 1
    assert len(spans(db)) == 2


def test_unmarked_record_exact_denial_preserves_unrelated_rows(tmp_path):
    path = tmp_path / "projection.db"
    exporter = SQLiteExporter(str(path))
    old = package("conversation", "conversation")
    old.objects[0].provenance.source_record_ids = ["conversation"]
    exporter.export(old, "t", "s")
    exporter.export(package("protected"), "t", "s")
    exporter.export(package(read=False), "t", "s")
    reader = SQLiteKnowledgeReader(str(path))
    assert reader.search("t", "s", "conversation")
    exporter.export(package(source="conversation", read=False), "t", "s")
    assert not reader.search("t", "s", "conversation")
    assert not spans(path)
    with pytest.raises(SQLiteExportError):
        exporter.export(old, "t", "s")


def test_pre_upgrade_connect_reservation_requires_explicit_grant(tmp_path):
    from okc.importers.text_importer import PlainTextImporter

    db = tmp_path / "projection.db"
    source = "folder|t|s|one.txt"
    old = package("text_0123456789abcdef", source)
    old.objects[0].provenance.source_record_ids.insert(0, "0123456789abcdef")
    exporter = SQLiteExporter(str(db))
    exporter.export(old, "t", "s")
    exporter.export(package(source=source, read=False), "t", "s")
    file = tmp_path / "temporary.txt"
    file.write_text("new version", encoding="utf-8")
    new = PlainTextImporter().process(str(file), "t", "s", scoped_source_id=source)
    with pytest.raises(SQLiteExportError):
        exporter.export(new, "t", "s")
    new.metadata["permissions"] = {source: {"read": True}}
    exporter.export(new, "t", "s")
    assert len(spans(db)) == 1
