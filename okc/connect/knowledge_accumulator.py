"""KnowledgeAccumulator: applies SyncEvents to a living KnowledgePackage.

Connectors and SyncEngine never write KnowledgePackage. This processor
feeds the existing PlainTextImporter path for create/update, then upserts
or removes objects so that retrieval reflects deletions and updates.

Source object identity is preserved in provenance.source_record_ids as
"src:<scoped_id>" where scoped_id = source|tenant_id|silo_id|object_id
so deletes can locate the corresponding KnowledgeObject without inventing
a parallel IR, and identical paths cannot collide across scopes.

Optional package_path makes the living package durable across process restarts.

On init, a non-dict permissions metadata entry is normalized to an empty dict
so subsequent operations remain robust if the living package was externally
corrupted.
"""
from __future__ import annotations
import copy
import os

import tempfile
from pathlib import Path
from typing import Optional

from okc.connect.interfaces import SyncEvent
from okc.importers.text_importer import PlainTextImporter
from okc.models.knowledge_package import KnowledgePackage


def _scoped_source_id(source: str, tenant_id: str, silo_id: str, object_id: str) -> str:
    """Composite key that isolates the same object_id across source/tenant/silo."""
    return f"{source}|{tenant_id}|{silo_id}|{object_id}"


class KnowledgeAccumulator:
    """Maintains one KnowledgePackage by processing SyncEvents.

    Create/update: import via PlainTextImporter, inject scoped source identity,
    replace any prior object with the same scoped source id.
    Delete: remove the object whose source_record_ids contain the scoped id.
    Permission_change: recorded in package.metadata["permissions"] keyed by scoped id;
    retrieval can consult it later. Does not alter object content.

    If package_path is provided, the package is loaded on init (if the file
    exists) and written after every successful process. This makes the
    living knowledge durable without changing the IR or Connect contract.
    """

    def __init__(
        self,
        package: Optional[KnowledgePackage] = None,
        package_path: Optional[str] = None,
    ) -> None:
        self.package_path = package_path
        if package is not None:
            self.package = package
        elif package_path and Path(package_path).exists():
            self.package = KnowledgePackage.from_json(Path(package_path).read_text(encoding="utf-8"))
        else:
            self.package = KnowledgePackage(
                package_id="accumulator",
                objects=[],
                metadata={"accumulator": "okp_connect"},
            )
        # Normalize permissions metadata to dict if corrupted
        if not isinstance(self.package.metadata.get("permissions"), dict):
            self.package.metadata["permissions"] = {}
        self._src_to_obj: dict[str, str] = {}
        self._rebuild_index()

    def _rebuild_index(self) -> None:
        self._src_to_obj = {}
        for obj in self.package.objects:
            for rid in obj.provenance.source_record_ids:
                if rid.startswith("src:"):
                    # Prefer scoped markers; legacy unscoped "src:object_id" still indexed for compatibility.
                    key = rid[4:]
                    self._src_to_obj[key] = obj.object_id

    def _persist(self) -> None:
        if not self.package_path:
            return
        path = Path(self.package_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(self.package.to_json(), encoding="utf-8")
        os.replace(tmp, path)

    def process(self, event: SyncEvent) -> None:
        """Apply event transactionally relative to the living package.

        Mutations are applied, then persisted. On any exception the in-memory
        package and source index are restored to their pre-process state so a
        subsequent retry (same long-lived accumulator) starts from a consistent
        package. Persistence remains atomic via temp+replace.
        """
        src_id = event.payload.get("object_id")
        if not src_id:
            return
        scoped = _scoped_source_id(event.source, event.tenant_id, event.silo_id, src_id)

        # Snapshot for rollback if mutation or persist fails
        old_objects = list(self.package.objects)
        old_src = dict(self._src_to_obj)
        old_meta = copy.deepcopy(self.package.metadata)

        try:
            if event.kind in ("create", "update"):
                text = event.payload.get("text")
                if not text:
                    return
                self._upsert_from_text(event, text, scoped)
            elif event.kind == "delete":
                self._remove(scoped)
            elif event.kind == "permission_change":
                # Only record well-formed permission records. A missing or non-bool
                # 'read' is ignored so malformed events cannot pollute the map
                # that retrieval treats as authoritative for explicit deny/allow.
                read_flag = event.payload.get("read")
                if not isinstance(read_flag, bool):
                    return
                perms = self.package.metadata.setdefault("permissions", {})
                perms[scoped] = {**event.payload, "recorded_from_event": event.event_id, "recorded_at": event.occurred_at}
            self._persist()
        except Exception:
            # Restore pre-process state so retry is safe
            self.package.objects = old_objects
            self._src_to_obj = old_src
            self.package.metadata.clear()
            self.package.metadata.update(old_meta)
            raise

    def _upsert_from_text(self, event: SyncEvent, text: str, scoped_id: str) -> None:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".txt", delete=False, encoding="utf-8"
        ) as f:
            f.write(text)
            path = f.name
        try:
            imported = PlainTextImporter().process(
                path,
                event.tenant_id,
                event.silo_id,
                source_platform=event.source,
            )
        finally:
            Path(path).unlink(missing_ok=True)

        obj = imported.objects[0]
        # Inject stable scoped source identity so delete can find it later.
        marker = f"src:{scoped_id}"
        if marker not in obj.provenance.source_record_ids:
            obj.provenance.source_record_ids.append(marker)

        # Remove prior version of the same scoped source object, if any.
        # Filter by the scoped marker rather than object_id because object_id
        # is derived from content hash and is not unique across different paths.
        prior_marker = f"src:{scoped_id}"
        self.package.objects = [
            o for o in self.package.objects
            if prior_marker not in (o.provenance.source_record_ids or [])
        ]

        self.package.objects.append(obj)
        self._src_to_obj[scoped_id] = obj.object_id

        # Keep package metadata aligned with last event.
        self.package.metadata["tenant_id"] = event.tenant_id
        self.package.metadata["silo_id"] = event.silo_id
        self.package.metadata["last_source"] = event.source
        self.package.metadata["object_count"] = len(self.package.objects)

    def _remove(self, scoped_id: str) -> None:
        marker = f"src:{scoped_id}"
        # Remove only objects that carry this exact scoped marker.
        # object_id is content-hash based and not unique across different source paths
        # with identical content; filtering by object_id would incorrectly drop
        # unrelated objects that share the same content.
        self._src_to_obj.pop(scoped_id, None)
        self.package.objects = [
            o for o in self.package.objects
            if marker not in (o.provenance.source_record_ids or [])
        ]
        self.package.metadata["object_count"] = len(self.package.objects)
        # Clean permission metadata for the deleted object
        perms = self.package.metadata.get("permissions")
        if isinstance(perms, dict) and scoped_id in perms:
            del perms[scoped_id]
