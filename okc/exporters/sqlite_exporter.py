from contextlib import closing
import sqlite3
import json
import logging
from typing import AbstractSet, Optional
from okc.models.knowledge_package import KnowledgePackage

logger = logging.getLogger(__name__)


class SQLiteExportError(ValueError):
    """Export refused because scope or projection ownership is inconsistent."""


class SQLiteExporter:
    """Persists KnowledgePackages locally into an embedded SQLite database.

    The export target must match each object's provenance tenant and silo.
    Caller-supplied identity is not allowed to relabel knowledge.
    """

    def __init__(self, db_path: str = "okp_local.db"):
        self.db_path = db_path
        self._init_db()

    def _init_db(self) -> None:
        """Initializes relational tables for Knowledge Objects, provenance, and chunks."""
        with closing(sqlite3.connect(self.db_path)) as conn:
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS knowledge_objects (
                    object_id TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    silo_id TEXT NOT NULL,
                    source_platform TEXT NOT NULL,
                    title TEXT,
                    content TEXT,
                    raw_json TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (object_id, tenant_id, silo_id)
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS evidence_spans (
                    span_id TEXT NOT NULL,
                    object_id TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    silo_id TEXT NOT NULL,
                    message_id TEXT,
                    role TEXT,
                    content TEXT,
                    PRIMARY KEY (span_id, tenant_id, silo_id),
                    FOREIGN KEY(object_id, tenant_id, silo_id)
                        REFERENCES knowledge_objects(object_id, tenant_id, silo_id)
                )
            """)
            # Migrate legacy single-column PK tables if present
            ko_cols = [r[1] for r in cursor.execute("PRAGMA table_info(knowledge_objects)").fetchall()]
            ko_pks = [r[1] for r in cursor.execute("PRAGMA table_info(knowledge_objects)").fetchall() if r[5] > 0]
            if ko_cols and ko_pks == ["object_id"]:
                cursor.execute("ALTER TABLE knowledge_objects RENAME TO _legacy_knowledge_objects")
                cursor.execute("""
                    CREATE TABLE knowledge_objects (
                        object_id TEXT NOT NULL,
                        tenant_id TEXT NOT NULL,
                        silo_id TEXT NOT NULL,
                        source_platform TEXT NOT NULL,
                        title TEXT,
                        content TEXT,
                        raw_json TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY (object_id, tenant_id, silo_id)
                    )
                """)
                cursor.execute("""
                    INSERT INTO knowledge_objects (object_id, tenant_id, silo_id, source_platform, title, content, raw_json, created_at)
                    SELECT object_id, tenant_id, silo_id, source_platform, title, content, raw_json, created_at
                    FROM _legacy_knowledge_objects
                """)
                cursor.execute("DROP TABLE _legacy_knowledge_objects")

            es_cols = [r[1] for r in cursor.execute("PRAGMA table_info(evidence_spans)").fetchall()]
            if es_cols and "tenant_id" not in es_cols:
                cursor.execute("ALTER TABLE evidence_spans RENAME TO _legacy_evidence_spans")
                cursor.execute("""
                    CREATE TABLE evidence_spans (
                        span_id TEXT NOT NULL,
                        object_id TEXT NOT NULL,
                        tenant_id TEXT NOT NULL,
                        silo_id TEXT NOT NULL,
                        message_id TEXT,
                        role TEXT,
                        content TEXT,
                        PRIMARY KEY (span_id, tenant_id, silo_id),
                        FOREIGN KEY(object_id, tenant_id, silo_id)
                            REFERENCES knowledge_objects(object_id, tenant_id, silo_id)
                    )
                """)
                cursor.execute("""
                    INSERT OR IGNORE INTO evidence_spans (span_id, object_id, tenant_id, silo_id, message_id, role, content)
                    SELECT e.span_id, e.object_id, k.tenant_id, k.silo_id, e.message_id, e.role, e.content
                    FROM _legacy_evidence_spans e
                    JOIN knowledge_objects k ON k.object_id = e.object_id
                """)
                cursor.execute("DROP TABLE _legacy_evidence_spans")

            conn.commit()

    def export(
        self,
        package: KnowledgePackage,
        tenant_id: str,
        silo_id: str,
        strict_permissions: bool = False,
        *,
        snapshot_source_ids: Optional[AbstractSet[str]] = None,
    ) -> None:
        """Saves compiled knowledge package contents into SQLite.

        Refuses the whole export if any object provenance does not match the
        target tenant/silo. Does not rewrite object content or provenance.

        Exports are incremental unless the caller supplies authoritative
        snapshot_source_ids (permission keys without the 'src:' prefix).
        Supply the previous source ID even when deletion leaves no objects.
        An explicit denial revokes stored versions even in incremental mode.

        Each supplied object carries its complete evidence list. A reused
        object or span ID cannot transfer ownership across sources.

        Permission filtering (aligned with KnowledgePackageRetriever):
        - Explicit read=False entries are always excluded (fail-closed for recorded denials).
        - strict_permissions=False (default, pilot): objects without a permission entry are included.
        - strict_permissions=True: objects with a source identity but no permission entry are excluded.
        """
        self._require_isolated_target(package, tenant_id, silo_id)
        if snapshot_source_ids is not None and (
            not isinstance(snapshot_source_ids, (set, frozenset))
            or any(not isinstance(key, str) or not key.strip() for key in snapshot_source_ids)
        ):
            raise SQLiteExportError("Expected a set of nonempty snapshot source IDs.")
        replace = set(snapshot_source_ids or ())
        permissions = package.metadata.get("permissions")
        if isinstance(permissions, dict):
            replace.update(
                key for key, rule in permissions.items()
                if isinstance(rule, dict) and rule.get("read") is False
            )
        objects_to_export = [
            obj for obj in package.objects
            if not self._is_forbidden(obj, package, strict_permissions)
        ]
        with closing(sqlite3.connect(self.db_path)) as conn:
            cursor = conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            if replace:
                self._remove_sources(cursor, tenant_id, silo_id, replace)
            for obj in objects_to_export:
                identity = (tenant_id, silo_id, obj.object_id)
                previous = cursor.execute(
                    "SELECT raw_json FROM knowledge_objects WHERE tenant_id=? AND silo_id=? AND object_id=?",
                    identity,
                ).fetchone()
                if previous is not None:
                    # A scoped replacement was already removed above. An
                    # incremental update must keep the same source markers.
                    owners = self._source_ids(obj.provenance.source_record_ids)
                    if owners != self._stored_sources(previous[0]):
                        raise SQLiteExportError("Object ID already owned outside this snapshot.")
                    cursor.execute(
                        "DELETE FROM evidence_spans WHERE tenant_id=? AND silo_id=? AND object_id=?",
                        identity,
                    )
                cursor.execute("""
                    INSERT INTO knowledge_objects
                    (object_id, tenant_id, silo_id, source_platform, title, content, raw_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(object_id, tenant_id, silo_id) DO UPDATE SET
                        source_platform = excluded.source_platform,
                        title = excluded.title,
                        content = excluded.content,
                        raw_json = excluded.raw_json
                """, (
                    obj.object_id,
                    tenant_id,
                    silo_id,
                    obj.provenance.source_platform,
                    obj.title,
                    obj.content,
                    obj.model_dump_json()
                ))
                for span in obj.evidence:
                    cursor.execute("""
                        INSERT INTO evidence_spans
                        (span_id, object_id, tenant_id, silo_id, message_id, role, content)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(span_id, tenant_id, silo_id) DO NOTHING
                    """, (
                        span.span_id,
                        obj.object_id,
                        tenant_id,
                        silo_id,
                        span.message_id,
                        span.role,
                        span.content
                    ))
                    if cursor.rowcount != 1:
                        raise SQLiteExportError("Duplicate or already owned evidence span ID.")
            conn.commit()
        logger.info(
            f"Exported {len(objects_to_export)} of {len(package.objects)} objects "
            f"to local SQLite DB: {self.db_path} (strict_permissions={strict_permissions})"
        )

    @staticmethod
    def _source_ids(records):
        return {rid[4:] for rid in records if rid.startswith("src:")}

    @classmethod
    def _stored_sources(cls, raw):
        if not raw:
            return set()  # Legacy rows have no known source markers.
        return cls._source_ids(json.loads(raw).get("provenance", {}).get("source_record_ids", []))

    @classmethod
    def _remove_sources(cls, cursor, tenant_id, silo_id, source_ids):
        """Remove projections by stored provenance, never by title or content."""
        scope = (tenant_id, silo_id)
        rows = cursor.execute(
            "SELECT object_id, raw_json FROM knowledge_objects WHERE tenant_id=? AND silo_id=?",
            scope,
        )
        targets = []
        for object_id, raw in rows:
            if not source_ids.isdisjoint(cls._stored_sources(raw)):
                targets.append((*scope, object_id))
        where = " WHERE tenant_id=? AND silo_id=? AND object_id=?"
        cursor.executemany("DELETE FROM evidence_spans" + where, targets)
        cursor.executemany("DELETE FROM knowledge_objects" + where, targets)

    def _is_forbidden(
        self, obj, package: KnowledgePackage, strict_permissions: bool
    ) -> bool:
        """Return True if the object should be excluded from export under the permission model."""
        raw_permissions = package.metadata.get("permissions", {})
        permissions = raw_permissions if isinstance(raw_permissions, dict) else {}
        src_ids = self._source_ids(obj.provenance.source_record_ids)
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

    def _require_isolated_target(
        self, package: KnowledgePackage, tenant_id: str, silo_id: str
    ) -> None:
        if not tenant_id or not silo_id:
            raise SQLiteExportError("tenant_id and silo_id are required.")
        if package is None:
            raise SQLiteExportError("KnowledgePackage is required.")
        # Revocations and deletion snapshots may have no objects to validate.
        for field, expected in (("tenant_id", tenant_id), ("silo_id", silo_id)):
            if package.metadata.get(field, expected) != expected:
                raise SQLiteExportError(f"Package {field} does not match export target.")
        for obj in package.objects:
            provenance = obj.provenance
            if provenance.tenant_id != tenant_id or provenance.silo_id != silo_id:
                raise SQLiteExportError(
                    f"Object {obj.object_id} provenance "
                    f"{provenance.tenant_id}/{provenance.silo_id} does not match "
                    f"export target {tenant_id}/{silo_id}."
                )
