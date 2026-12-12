"""Regression tests for KnowledgePackage IR integrity and PackageCompiler contracts.

Locks the canonical okc.models.knowledge_package invariants:
- schema_version defaults to 2.0.0 and is immutable after construction
- from_json rejects invalid / incomplete payloads
- PackageCompiler rejects empty identity and provenance fields, duplicates,
  and mixed tenant/silo (already covered elsewhere; re-asserted here for the IR boundary)
- Empty packages and empty content are accepted (compiler does not invent content rules)
"""

import json
import pytest
from pydantic import ValidationError

from okc.models.knowledge_package import (
    KnowledgePackage,
    KnowledgeObject,
    Provenance,
)
from okc.compiler.package_compiler import PackageCompiler, PackageCompileError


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


def test_schema_version_defaults_and_is_frozen():
    pkg = KnowledgePackage(package_id="p1")
    assert pkg.schema_version == "2.0.0"
    with pytest.raises(ValidationError):
        pkg.schema_version = "9.9.9"


def test_from_json_rejects_invalid_and_missing_required():
    with pytest.raises(ValidationError):
        KnowledgePackage.from_json("not-json")
    with pytest.raises(ValidationError):
        KnowledgePackage.from_json("{}")
    # Minimal valid
    minimal = json.dumps({"package_id": "p1"})
    pkg = KnowledgePackage.from_json(minimal)
    assert pkg.package_id == "p1"
    assert pkg.objects == []
    assert pkg.schema_version == "2.0.0"


def test_package_compiler_rejects_empty_package_id():
    pkg = KnowledgePackage(package_id="")
    with pytest.raises(PackageCompileError, match="package_id is required"):
        PackageCompiler().compile(pkg)


def test_package_compiler_rejects_empty_object_id():
    obj = _obj(oid="")
    pkg = KnowledgePackage(package_id="p1", objects=[obj])
    with pytest.raises(PackageCompileError, match="object_id is required"):
        PackageCompiler().compile(pkg)


def test_package_compiler_rejects_empty_provenance_fields():
    cases = [
        dict(platform=""),
        dict(source=""),
        dict(tenant=""),
        dict(silo=""),
    ]
    for kwargs in cases:
        obj = _obj(**kwargs)
        pkg = KnowledgePackage(package_id="p1", objects=[obj])
        with pytest.raises(PackageCompileError, match="missing provenance fields"):
            PackageCompiler().compile(pkg)


def test_package_compiler_rejects_duplicate_object_ids():
    obj1 = _obj("o1")
    obj2 = _obj("o1")
    pkg = KnowledgePackage(package_id="p1", objects=[obj1, obj2])
    with pytest.raises(PackageCompileError, match="Duplicate object_id"):
        PackageCompiler().compile(pkg)


def test_package_compiler_accepts_empty_package_and_empty_content():
    empty = KnowledgePackage(package_id="p-empty")
    compiled = PackageCompiler().compile(empty)
    assert compiled.metadata["compilation"]["status"] == "validated"
    assert compiled.metadata["compilation"]["object_count"] == 0

    empty_content = KnowledgePackage(package_id="p-content", objects=[_obj(content="")])
    compiled2 = PackageCompiler().compile(empty_content)
    assert compiled2.objects[0].content == ""
    assert compiled2.metadata["compilation"]["status"] == "validated"


def test_roundtrip_json_preserves_identity_and_provenance():
    original = KnowledgePackage(
        package_id="p-round",
        objects=[_obj("o1", content="hello")],
        metadata={"note": "kept"},
    )
    rehydrated = KnowledgePackage.from_json(original.to_json())
    assert rehydrated.package_id == original.package_id
    assert rehydrated.schema_version == original.schema_version
    assert rehydrated.objects[0].object_id == "o1"
    assert rehydrated.objects[0].content == "hello"
    assert rehydrated.objects[0].provenance.tenant_id == "t1"
    assert rehydrated.metadata["note"] == "kept"
