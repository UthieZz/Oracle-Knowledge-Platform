from contextlib import closing
import sqlite3
import json
import logging
from typing import Optional
from okc.models.knowledge_package import KnowledgePackage

logger = logging.getLogger(__name__)


class SQLiteExportError(ValueError):
    """Export refused because tenant/silo identity does not match object provenance."""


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
    ) -> None:
        """Saves compiled knowledge package contents into SQLite.

        Refuses the whole export if any object provenance does not match the
        target tenant/silo. Does not rewrite object content or provenance.

        Permission filtering (aligned with KnowledgePackageRetriever):
        - Explicit read=False entries are always excluded (fail-closed for recorded denials).
        - strict_permissions=False (default, pilot): objects without a permission entry are included.
        - strict_permissions=True: objects with a source identity but no permission entry are excluded.
        """
        self._require_isolated_target(package, tenant_id, silo_id)
        objects_to_export = [
            obj for obj in package.objects
            if not self._is_forbidden(obj, package, strict_permissions)
        ]
        with closing(sqlite3.connect(self.db_path)) as conn:
            cursor = conn.cursor()
            for obj in objects_to_export:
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
                        ON CONFLICT(span_id, tenant_id, silo_id) DO UPDATE SET
                            object_id = excluded.object_id,
                            message_id = excluded.message_id,
                            role = excluded.role,
                            content = excluded.content
                    """, (
                        span.span_id,
                        obj.object_id,
                        tenant_id,
                        silo_id,
                        span.message_id,
                        span.role,
                        span.content
                    ))
            conn.commit()
        logger.info(
            f"Exported {len(objects_to_export)} of {len(package.objects)} objects "
            f"to local SQLite DB: {self.db_path} (strict_permissions={strict_permissions})"
        )

    def _is_forbidden(
        self, obj, package: KnowledgePackage, strict_permissions: bool
    ) -> bool:
        """Return True if the object should be excluded from export under the permission model."""
        raw_permissions = package.metadata.get("permissions", {})
        permissions = raw_permissions if isinstance(raw_permissions, dict) else {}
        src_ids = [
            rid[4:] for rid in obj.provenance.source_record_ids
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

    def _require_isolated_target(
        self, package: KnowledgePackage, tenant_id: str, silo_id: str
    ) -> None:
        if not tenant_id or not silo_id:
            raise SQLiteExportError("tenant_id and silo_id are required.")
        if package is None:
            raise SQLiteExportError("KnowledgePackage is required.")
        for obj in package.objects:
            provenance = obj.provenance
            if provenance.tenant_id != tenant_id or provenance.silo_id != silo_id:
                raise SQLiteExportError(
                    f"Object {obj.object_id} provenance "
                    f"{provenance.tenant_id}/{provenance.silo_id} does not match "
                    f"export target {tenant_id}/{silo_id}."
                )
