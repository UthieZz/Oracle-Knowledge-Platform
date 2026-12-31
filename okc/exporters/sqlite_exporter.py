from contextlib import closing
import sqlite3
import json
import logging
import os
import re
from typing import AbstractSet, Optional

from okc.models.text_identity import file_owner, text_object_id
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

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS revoked_identities (
                    tenant_id TEXT NOT NULL,
                    silo_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    identity_id TEXT NOT NULL,
                    object_id TEXT NOT NULL,
                    sources TEXT NOT NULL,
                    PRIMARY KEY (tenant_id, silo_id, kind, identity_id)
                )
            """)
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
        After scope validation, explicit denials commit independently before
        ordinary writes. A failed replacement still raises and rolls back, but
        cannot restore revoked objects or spans. Mixed payloads must identify
        their sources and cannot reclaim IDs removed by the denial.

        Each supplied object carries its complete evidence list. A reused
        object or span ID cannot transfer ownership across sources.
        Revoked IDs stay reserved after regrant. Reuse requires explicit
        read grants for the exact source set and the original span parent.

        Permission filtering (aligned with KnowledgePackageRetriever):
        - Explicit read=False entries are always excluded (fail-closed for recorded denials).
        - strict_permissions=False (default, pilot): objects without a permission entry are included.
        - strict_permissions=True: objects with a source identity but no permission entry are excluded.
        """
        self._require_isolated_target(package, tenant_id, silo_id)
        permissions = package.metadata.get("permissions")
        denied = set()
        if isinstance(permissions, dict):
            denied = {
                key for key, rule in permissions.items()
                if isinstance(key, str) and key.strip()
                and isinstance(rule, dict) and rule.get("read") is False
            }
        if denied:
            # A savepoint cannot survive a transaction-wide SQLite rollback.
            with closing(sqlite3.connect(self.db_path)) as conn:
                cursor = conn.cursor()
                cursor.execute("BEGIN IMMEDIATE")
                revoked, spans, unresolved, denied = self._remove_sources(
                    cursor, tenant_id, silo_id, denied, revocation=True
                )
                conn.commit()
            logger.info("Committed SQLite revocations: %d objects, %d spans.", len(revoked), len(spans))
            if unresolved:
                raise SQLiteExportError("Invalid stored provenance; only known revocations committed.")
            for key, rule in permissions.items():
                if (not isinstance(key, str) or not key.strip() or not isinstance(rule, dict)
                        or not isinstance(rule.get("read"), bool)):
                    raise SQLiteExportError("Invalid permission in mixed revocation.")

        if snapshot_source_ids is not None and (
            not isinstance(snapshot_source_ids, (set, frozenset))
            or any(not isinstance(key, str) or not key.strip() for key in snapshot_source_ids)
        ):
            raise SQLiteExportError("Expected a set of nonempty snapshot source IDs.")
        objects_to_export = []
        for obj in package.objects:
            if self._is_forbidden(obj, package, strict_permissions):
                continue
            if denied:
                owners = self._source_ids(obj.provenance.source_record_ids)
                if not owners or any(not key.strip() for key in owners):
                    raise SQLiteExportError("Mixed revocation requires explicit source identity.")
                if not owners.isdisjoint(denied):
                    raise SQLiteExportError("Cannot override an explicit source denial.")
                if strict_permissions and not owners.issubset(permissions):
                    raise SQLiteExportError("Missing source permission in mixed revocation.")
                if obj.object_id in revoked or any(span.span_id in spans for span in obj.evidence):
                    raise SQLiteExportError("Cannot transfer revoked object or span ownership.")
            objects_to_export.append(obj)
        with closing(sqlite3.connect(self.db_path)) as conn:
            cursor = conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            if snapshot_source_ids:
                self._remove_sources(cursor, tenant_id, silo_id, snapshot_source_ids)
            for obj in objects_to_export:
                self._check_revoked_ids(cursor, tenant_id, silo_id, obj, permissions)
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

    @classmethod
    def _check_revoked_ids(cls, cursor, tenant_id, silo_id, obj, permissions):
        if cursor.execute(
            """SELECT 1 FROM revoked_identities WHERE tenant_id=? AND silo_id=?
               AND kind='quarantine' AND identity_id=?""",
            (tenant_id, silo_id, obj.object_id),
        ).fetchone():
            raise SQLiteExportError("Unresolved legacy ownership.")
        # Legacy raw identifiers are denial aliases only. A new object
        # with the original file owner must still carry an explicit grant.
        for owner in cls._source_ids(obj.provenance.source_record_ids):
            if (owner.startswith("file:") or obj.object_id == text_object_id(owner)) and cursor.execute(
                """SELECT 1 FROM revoked_identities WHERE tenant_id=? AND silo_id=?
                   AND sources=? AND (kind='legacy_text' OR
                     (kind='object' AND length(identity_id)=21 AND substr(identity_id,1,5)='text_'))""",
                (tenant_id, silo_id, json.dumps([owner])),
            ).fetchone():
                grant = permissions.get(owner) if isinstance(permissions, dict) else None
                if not isinstance(grant, dict) or grant.get("read") is not True:
                    raise SQLiteExportError("Legacy text requires explicit original grants.")
        # Under the same write lock as snapshot removal and insertion.
        identities = [("object", obj.object_id)]
        identities.extend(("span", span.span_id) for span in obj.evidence)
        for kind, key in identities:
            reservation = cursor.execute(
                """SELECT object_id, sources FROM revoked_identities
                   WHERE tenant_id=? AND silo_id=? AND kind=? AND identity_id=?""",
                (tenant_id, silo_id, kind, key),
            ).fetchone()
            if reservation is None:
                continue
            owners = cls._source_ids(obj.provenance.source_record_ids)
            if (not owners or reservation != (obj.object_id, json.dumps(sorted(owners)))
                    or not isinstance(permissions, dict)
                    or any(not owner.strip() or not isinstance(permissions.get(owner), dict)
                           or permissions[owner].get("read") is not True for owner in owners)):
                raise SQLiteExportError("Revoked ownership requires explicit original grants.")

    @staticmethod
    def _source_ids(records):
        return {rid[4:] for rid in records if rid.startswith("src:")}

    @classmethod
    def _stored_sources(cls, raw):
        if not raw:
            return set()  # Legacy rows have no known source markers.
        records = json.loads(raw).get("provenance", {}).get("source_record_ids", [])
        if not isinstance(records, list):
            raise SQLiteExportError("Invalid stored provenance.")
        return cls._source_ids(records)

    @classmethod
    def _remove_sources(cls, cursor, tenant_id, silo_id, source_ids, *, revocation=False):
        """Remove projections by stored provenance, never by title or content."""
        scope = (tenant_id, silo_id)
        rows = cursor.connection.execute(
            "SELECT object_id, raw_json FROM knowledge_objects WHERE tenant_id=? AND silo_id=?",
            scope,
        )
        targets = {}
        unresolved = False
        owners_by_id = {}
        legacy = {}
        denied = set(source_ids)
        if revocation:
            # Old denial messages may recur after a valid v2 restoration.
            for key in source_ids:
                alias = cursor.execute(
                    """SELECT sources FROM revoked_identities
                       WHERE tenant_id=? AND silo_id=? AND kind='legacy_text' AND identity_id=?""",
                    (*scope, key),
                ).fetchone()
                if alias:
                    denied.update(json.loads(alias[0]))
        for object_id, raw in rows:
            try:
                owners = cls._stored_sources(raw)
                if revocation and not owners:
                    prov = json.loads(raw or "{}").get("provenance", {})
                    if (prov.get("source_record_ids") == [object_id] and object_id.strip()
                            and prov.get("tenant_id") == tenant_id and prov.get("silo_id") == silo_id):
                        # Exact raw conversation identity permits denial only.
                        if object_id in source_ids:
                            targets[object_id] = "[]"
                        continue
                if revocation and not owners and re.fullmatch(r"text_[a-f0-9]{16}", object_id):
                    # v1 used a truncated content hash. It can identify a
                    # denial, never a grant. Bind restoration to the recorded
                    # absolute source path without storing the path itself.
                    key = object_id[5:]
                    path = prov.get("source_file")
                    if (prov.get("source_record_ids") == [key]
                            and prov.get("tenant_id") == tenant_id and prov.get("silo_id") == silo_id
                            and isinstance(path, str) and os.path.isabs(path)):
                        owner = file_owner(path)
                        legacy[object_id] = owner
                        owners = {owner}
                        if key in source_ids:
                            denied.add(owner)
                    elif key in source_ids and prov.get("source_record_ids") == [key]:
                        # Denial can identify the old row even if its path
                        # cannot establish a safe new owner.
                        targets[object_id] = "[]"
                        unresolved = True
                        continue
            except (ValueError, TypeError, AttributeError):
                if not revocation:
                    raise SQLiteExportError("Invalid stored provenance.")
                owners = set()
            if revocation and (not owners or any(not key.strip() for key in owners)):
                # Never guess which unrelated legacy data to delete. Prevent
                # reads and replacement until ownership can be established.
                unresolved = True
                cursor.execute(
                    """INSERT OR IGNORE INTO revoked_identities
                       (tenant_id,silo_id,kind,identity_id,object_id,sources)
                       VALUES (?,?,'quarantine',?,?,'[]')""",
                    (*scope, object_id, object_id),
                )
            owners_by_id[object_id] = owners
        for object_id, owners in owners_by_id.items():
            if not denied.isdisjoint(owners):
                if object_id in legacy:
                    # Never delete unrelated rows by a derived v2 ID. Save
                    # only the denial alias and its canonical owner.
                    targets[object_id] = "[]"
                    owner = legacy[object_id]
                    cursor.execute(
                        """INSERT OR IGNORE INTO revoked_identities
                           (tenant_id,silo_id,kind,identity_id,object_id,sources)
                           VALUES (?,?,'legacy_text',?,?,?)""",
                        (*scope, object_id[5:], text_object_id(owner), json.dumps([owner])),
                    )
                else:
                    targets[object_id] = json.dumps(sorted(owners))
        spans = {}
        if revocation and targets:
            # Reserve identifiers before deleting either table. Keep the
            # first owner even across repeated denial and restoration.
            spans = {
                span_id: object_id for object_id, span_id in cursor.execute(
                    "SELECT object_id, span_id FROM evidence_spans WHERE tenant_id=? AND silo_id=?", scope
                ) if object_id in targets
            }
            reserve = """
                INSERT INTO revoked_identities
                    (tenant_id, silo_id, kind, identity_id, object_id, sources)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(tenant_id, silo_id, kind, identity_id) DO NOTHING
            """
            # Reserve the canonical replacement separately from the
            # deletion set. Do not appropriate live unrelated IDs.
            for old_id, owner in legacy.items():
                if old_id not in targets:
                    continue
                current = text_object_id(owner)
                if current in owners_by_id and current not in targets:
                    continue
                grant = json.dumps([owner])
                cursor.execute(reserve, (*scope, "object", current, current, grant))
                span = current + "_span_0"
                existing = cursor.execute(
                    """SELECT object_id FROM evidence_spans
                       WHERE tenant_id=? AND silo_id=? AND span_id=?""",
                    (*scope, span),
                ).fetchone()
                if existing is None or existing[0] == current:
                    cursor.execute(reserve, (*scope, "span", span, current, grant))
            cursor.executemany(reserve, (
                (*scope, "object", key, key, sources) for key, sources in targets.items()
            ))
            cursor.executemany(reserve, (
                (*scope, "span", key, parent, targets[parent]) for key, parent in spans.items()
            ))
        where = " WHERE tenant_id=? AND silo_id=? AND object_id=?"
        identities = [(*scope, key) for key in targets]
        cursor.executemany("DELETE FROM evidence_spans" + where, identities)
        cursor.executemany("DELETE FROM knowledge_objects" + where, identities)
        return set(targets), set(spans), unresolved, denied

    def _is_forbidden(
        self, obj, package: KnowledgePackage, strict_permissions: bool
    ) -> bool:
        """Return True if the object should be excluded from export under the permission model."""
        raw_permissions = package.metadata.get("permissions", {})
        permissions = raw_permissions if isinstance(raw_permissions, dict) else {}
        src_ids = self._source_ids(obj.provenance.source_record_ids)
        if not src_ids:
            if re.fullmatch(r"text_(?:[a-f0-9]{16}|[a-f0-9]{64})", obj.object_id):
                raise SQLiteExportError("Legacy text requires reimport with source ownership.")
            if obj.provenance.source_record_ids == [obj.object_id]:
                rule = permissions.get(obj.object_id)
                return isinstance(rule, dict) and rule.get("read") is False
            return False  # Non-text packages may not carry a source marker.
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
