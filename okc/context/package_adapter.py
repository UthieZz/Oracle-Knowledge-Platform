"""Pure adapter from KnowledgePackage to evidence spans for Context-Aware Reasoning.

Extracts existing evidence spans and any explicitly declared constraints from package metadata.
No inference, no domain interpretation, no promotion of unvalidated facts.
Preserves provenance while sanitizing transient temp-file paths.

Permission & boundary filtering (aligned with KnowledgePackageRetriever, HybridRAG, exporters):
- Tenant/silo boundaries are enforced when tenant_id / silo_id are supplied (before snapshot freezing).
- Explicit read=False entries are always excluded (fail-closed for recorded denials).
- strict_permissions=False (default, pilot): objects without a permission entry are included.
- strict_permissions=True: objects with a source identity but no permission entry are excluded.
- Never inherits ContextGateway's AllowAllContextPolicy.

Locked contracts: I-02 (package declarations never substitute for evidence), I-10.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from okc.models.knowledge_package import KnowledgePackage


def _is_temp_path(path_str: str) -> bool:
    """Return True if path_str points to a transient temp directory."""
    if not path_str:
        return False
    norm = path_str.replace("\\", "/")
    temp_root = tempfile.gettempdir().replace("\\", "/").rstrip("/")
    if norm.startswith("/tmp/") or norm.startswith("/var/folders/"):
        return True
    if temp_root and norm.startswith(temp_root + "/"):
        return True
    if "/appdata/local/temp/" in norm.lower():
        return True
    return False


def _recover_relative_source_file(obj) -> str:
    """Recover original relative path from scoped source_record_ids or object_id."""
    for rid in (obj.provenance.source_record_ids or []):
        if rid.startswith("src:"):
            raw = rid[4:]
            parts = raw.split("|", 3)
            if len(parts) == 4 and parts[3]:
                return parts[3]
            if raw:
                return raw
    return obj.object_id or ""


def _sanitize_provenance(obj) -> Dict[str, Any]:
    """Dump provenance and strip any transient /tmp/ source_file paths."""
    prov = obj.provenance.model_dump() if hasattr(obj.provenance, "model_dump") else {}
    src_file = prov.get("source_file", "")
    if isinstance(src_file, str) and _is_temp_path(src_file):
        recovered = _recover_relative_source_file(obj)
        prov["source_file"] = recovered or Path(src_file).name
    return prov


def _is_forbidden(obj, package: KnowledgePackage, strict_permissions: bool) -> bool:
    """Return True if the object should be excluded under the permission model."""
    raw_permissions = package.metadata.get("permissions", {}) if package.metadata else {}
    permissions = raw_permissions if isinstance(raw_permissions, dict) else {}
    src_ids = [
        rid[4:] for rid in (obj.provenance.source_record_ids or [])
        if rid.startswith("src:")
    ]
    if not src_ids:
        return False  # No source identity -> no permission gate
    has_explicit = False
    for src_id in src_ids:
        perm = permissions.get(src_id)
        if perm is not None:
            has_explicit = True
            if perm.get("read") is False:
                return True
    if strict_permissions and not has_explicit:
        return True
    return False


def extract_evidence_spans(
    package: KnowledgePackage,
    strict_permissions: bool = False,
    tenant_id: Optional[str] = None,
    silo_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return evidence spans as dicts suitable for the compatibility engine.

    Enforces tenant_id / silo_id isolation (when supplied) and permission
    exclusions before spans can be frozen into an EvidenceSnapshot.
    Sanitizes transient /tmp/ source_file paths from provenance.
    """
    if tenant_id is not None and not tenant_id.strip():
        raise ValueError("tenant_id must be non-empty when provided")
    if silo_id is not None and not silo_id.strip():
        raise ValueError("silo_id must be non-empty when provided")

    spans: List[Dict[str, Any]] = []
    pkg_constraints = package.metadata.get("context_constraints", {}) if package.metadata else {}

    for obj in package.objects:
        if tenant_id is not None and obj.provenance.tenant_id != tenant_id:
            continue
        if silo_id is not None and obj.provenance.silo_id != silo_id:
            continue
        if _is_forbidden(obj, package, strict_permissions):
            continue

        obj_constraints = {}
        if hasattr(obj, "metadata") and isinstance(getattr(obj, "metadata", None), dict):
            obj_constraints = obj.metadata.get("constraints") or obj.metadata.get("context_constraints", {})
        # Prefer object-level if present; else package-level keyed by object_id
        constraints = obj_constraints or pkg_constraints.get(obj.object_id, {})
        sanitized_prov = _sanitize_provenance(obj)
        relationships = getattr(obj, "relationships", None) or []

        for span in obj.evidence:
            span_dict: Dict[str, Any] = {
                "span_id": span.span_id,
                "object_id": obj.object_id,
                "content": span.content,
                "timestamp": getattr(span, "timestamp", None),
                "provenance": sanitized_prov,
                "constraints": constraints,  # may be empty
            }
            if relationships:
                span_dict["relationships"] = relationships
            spans.append(span_dict)
    return spans
