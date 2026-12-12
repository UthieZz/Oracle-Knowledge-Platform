"""Regression tests for importer failure modes and edge cases.

Locks contracts for:
- JsonToV2Importer: required scope, malformed JSON, empty documents.
- PlainTextImporter: required scope, empty/non-UTF-8/wrong extension.
- LocalFolderConnector already covers empty dirs and skip-invalid in
  tests/test_local_folder_connector.py; these tests focus on the
  importer entry points themselves.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from okc.importers.json_importer import JsonImportError, JsonToV2Importer
from okc.importers.text_importer import PlainTextImportError, PlainTextImporter


def test_json_importer_rejects_empty_tenant_or_silo(tmp_path: Path):
    path = tmp_path / "conv.json"
    path.write_text("[]", encoding="utf-8")
    imp = JsonToV2Importer()
    with pytest.raises(JsonImportError, match="tenant_id and silo_id"):
        imp.process(str(path), "", "silo")
    with pytest.raises(JsonImportError, match="tenant_id and silo_id"):
        imp.process(str(path), "tenant", "")


def test_json_importer_rejects_malformed_json(tmp_path: Path):
    path = tmp_path / "bad.json"
    path.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(JsonImportError, match="Invalid JSON"):
        JsonToV2Importer().process(str(path), "t", "s")


def test_json_importer_rejects_non_utf8(tmp_path: Path):
    path = tmp_path / "binary.json"
    path.write_bytes(b"\xff\xfe not utf-8")
    with pytest.raises(JsonImportError, match="UTF-8 decode failed"):
        JsonToV2Importer().process(str(path), "t", "s")


def test_json_importer_empty_array_yields_no_objects(tmp_path: Path):
    path = tmp_path / "empty.json"
    path.write_text("[]", encoding="utf-8")
    pkg = JsonToV2Importer().process(str(path), "t", "s")
    assert pkg.objects == []
    assert pkg.metadata["object_count"] == 0


def test_json_importer_empty_object_yields_no_objects(tmp_path: Path):
    path = tmp_path / "empty.json"
    path.write_text("{}", encoding="utf-8")
    pkg = JsonToV2Importer().process(str(path), "t", "s")
    assert pkg.objects == []


def test_json_importer_skips_conversations_without_content(tmp_path: Path):
    path = tmp_path / "sparse.json"
    payload = [
        {"id": "c1", "title": "empty", "messages": []},
        {"id": "c2", "title": "has content", "messages": [{"role": "user", "content": "hello"}]},
    ]
    path.write_text(json.dumps(payload), encoding="utf-8")
    pkg = JsonToV2Importer().process(str(path), "t", "s")
    assert len(pkg.objects) == 1
    assert "hello" in pkg.objects[0].content


def test_plain_text_importer_rejects_empty_tenant_or_silo(tmp_path: Path):
    path = tmp_path / "note.txt"
    path.write_text("content", encoding="utf-8")
    imp = PlainTextImporter()
    with pytest.raises(PlainTextImportError, match="tenant_id and silo_id"):
        imp.process(str(path), "", "silo")
    with pytest.raises(PlainTextImportError, match="tenant_id and silo_id"):
        imp.process(str(path), "tenant", "")


def test_plain_text_importer_rejects_empty_and_whitespace(tmp_path: Path):
    path = tmp_path / "blank.txt"
    path.write_text("   \n\t  ", encoding="utf-8")
    with pytest.raises(PlainTextImportError, match="Empty source"):
        PlainTextImporter().process(str(path), "t", "s")


def test_plain_text_importer_rejects_non_utf8(tmp_path: Path):
    path = tmp_path / "bad.txt"
    path.write_bytes(b"\xff\xfe\x00\x00")
    with pytest.raises(PlainTextImportError, match="UTF-8 decode failed"):
        PlainTextImporter().process(str(path), "t", "s")


def test_plain_text_importer_rejects_wrong_extension(tmp_path: Path):
    path = tmp_path / "data.json"
    path.write_text('{"a":1}', encoding="utf-8")
    with pytest.raises(PlainTextImportError, match="accepts .txt/.md only"):
        PlainTextImporter().process(str(path), "t", "s")
