"""Regression tests for PackageCompiler determinism and failure handling.

Locks:
- Successful compile never mutates the input package (deep copy).
- Repeated compiles of a valid package are identical except for compiled_at.
- Failed compile (validation error) never mutates the input package.
- Validation is fail-fast: first invalid object raises; later objects are not inspected.
- None / missing package raises PackageCompileError.
- Stamp contains the expected structural keys and object count.
"""

import time
from datetime import datetime, timezone

import pytest

from okc.compiler.package_compiler import PackageCompiler, PackageCompileError
from okc.models.knowledge_package import KnowledgePackage, KnowledgeObject, Provenance


def _prov(tenant="t1", silo="s1", platform="local", source="f.txt"):
    return Provenance(
        source_platform=platform,
        source_file=source,
        tenant_id=tenant,
        silo_id=silo,
    )


def _obj(oid="o1", content="body", **prov_kwargs):
    return KnowledgeObject(
        object_id=oid,
        title="title",
        provenance=_prov(**prov_kwargs),
        content=content,
    )


def _pkg(*objects, package_id="p1", metadata=None):
    return KnowledgePackage(
        package_id=package_id,
        objects=list(objects),
        metadata=metadata or {"source": "kept"},
    )


def test_none_package_raises():
    with pytest.raises(PackageCompileError, match="KnowledgePackage is required"):
        PackageCompiler().compile(None)


def test_compile_does_not_mutate_input_package():
    original = _pkg(_obj())
    original_json = original.model_dump_json()
    compiled = PackageCompiler().compile(original)
    assert original.model_dump_json() == original_json
    assert "compilation" not in original.metadata
    assert "compilation" in compiled.metadata
    assert compiled is not original


def test_failed_compile_does_not_mutate_input():
    bad = _pkg(_obj(oid=""))  # empty object_id
    before = bad.model_dump_json()
    with pytest.raises(PackageCompileError):
        PackageCompiler().compile(bad)
    assert bad.model_dump_json() == before


def test_repeated_compile_is_idempotent_except_timestamp():
    pkg = _pkg(_obj("o1"), _obj("o2", content="second"))
    c1 = PackageCompiler().compile(pkg)
    # Ensure clocks can differ
    time.sleep(0.01)
    c2 = PackageCompiler().compile(pkg)

    # Content and structure identical except compiled_at
    d1 = c1.model_dump()
    d2 = c2.model_dump()
    assert d1["objects"] == d2["objects"]
    assert d1["package_id"] == d2["package_id"]
    assert d1["schema_version"] == d2["schema_version"]
    assert d1["metadata"]["source"] == d2["metadata"]["source"]

    stamp1 = d1["metadata"]["compilation"]
    stamp2 = d2["metadata"]["compilation"]
    for key in ("compiler", "version", "status", "object_count", "transformations"):
        assert stamp1[key] == stamp2[key]
    assert stamp1["compiled_at"] != stamp2["compiled_at"]
    assert stamp1["object_count"] == 2
    assert stamp1["status"] == "validated"
    assert stamp1["compiler"] == "package_compiler"


def test_fail_fast_on_first_invalid_object():
    # First object is bad; second is also bad but must not be reached
    objs = [
        _obj(oid="", content="bad-first"),
        _obj(oid="also-bad", content="should-not-be-checked"),
    ]
    # Force the second to have missing provenance too
    objs[1].provenance.tenant_id = ""
    pkg = _pkg(*objs)
    with pytest.raises(PackageCompileError, match="object_id is required"):
        PackageCompiler().compile(pkg)


def test_stamp_contains_expected_keys_and_object_count():
    pkg = _pkg(_obj("a"), _obj("b"), _obj("c"))
    compiled = PackageCompiler().compile(pkg)
    stamp = compiled.metadata["compilation"]
    expected_keys = {"compiler", "version", "status", "object_count", "compiled_at", "transformations"}
    assert set(stamp.keys()) == expected_keys
    assert stamp["object_count"] == 3
    assert stamp["transformations"] == [
        "validate_identity",
        "validate_provenance",
        "stamp_compilation",
    ]
    # compiled_at is a valid ISO timestamp
    datetime.fromisoformat(stamp["compiled_at"].replace("Z", "+00:00"))


def test_empty_package_stamp_succeeds():
    empty = KnowledgePackage(package_id="empty")
    compiled = PackageCompiler().compile(empty)
    assert compiled.metadata["compilation"]["object_count"] == 0
    assert compiled.objects == []
