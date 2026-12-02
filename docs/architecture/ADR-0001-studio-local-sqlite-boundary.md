# ADR-0001 — Studio Local SQLite and Firestore Data Boundary

**Status:** ACCEPTED — implementation status reconciled with current `main` on 2026-12-02  
**Decision owners:** OKP project owner  
**Scope:** Studio data access, local SQLite persistence/read path, Firestore alternative, local-pilot security boundary.

## Context

The repository already contains a local-first Studio data-mode implementation:

- `okc/exporters/sqlite_exporter.py` writes compiled KnowledgePackage data to SQLite.
- `okc/server/sqlite_reader.py` provides tenant/silo-scoped reads from `knowledge_objects`.
- `studio/src/services/localApiStore.ts` calls local API routes for dashboard, knowledge objects, search, and health.
- `studio/src/services/knowledgeStore.ts` selects local mode by default and preserves Firestore as an explicit alternative through `VITE_OKP_DATA_MODE=firestore`.
- `studio/src/components/AuthGate.tsx` bypasses Firebase authentication in local mode, which is explicitly single-user/local-pilot behavior.
- P2 tests cover SQLite export/SQLiteKnowledgeReader queries and, separately, in-memory KnowledgePackageRetriever → ContextGateway retrieval. They do not prove a persisted SQLiteReader-to-ContextGateway chain. EvidenceSpan IDs reach gateway items from the in-memory package, but the timestamp assertion checks only non-empty presence; source-mtime continuity is not proven.

The initial source inspection on 2026-12-01 found that the three local Studio read routes were absent from `okc/server/app.py`. Commit `87492b7` subsequently registered `GET /api/dashboard`, `GET /api/knowledge-objects`, and `POST /api/search` using the existing `SQLiteKnowledgeReader`; `tests/test_p2_studio_read_routes.py` now contains seven Flask client tests. The current tests cover valid scoped reads, empty data, missing scope/query, and cross-tenant filtering, but not malformed/non-object search JSON or same-tenant/different-silo isolation. A separate integration mismatch remains: ImportPage defaults to `tenant_default/silo_default`, while LocalApiStore defaults to `default/default` unless its environment variables are set. The default ingest and read scopes can therefore diverge.

## Decision

1. **Keep the existing local-first Studio data mode.** Do not remove or replace `LocalApiStore`, `KnowledgeStore`, `SQLiteExporter`, or `SQLiteKnowledgeReader` merely to return to a Firestore-only Beta.
2. **Maintain the existing local API boundary as the single read path.** The three read routes are now registered in `okc/server/app.py` and use the existing `SQLiteKnowledgeReader` and configured SQLite path. Preserve explicit tenant/silo filtering. Close the remaining HTTP validation and same-tenant/different-silo test gaps, and align the default scope used by ImportPage and LocalApiStore. Do not create a second reader, database, or parallel Flask service.
3. **Keep Firestore as an explicit alternative, not a dual-write requirement.** `VITE_OKP_DATA_MODE=firestore` may continue to select `FirestoreService`. The compiler and canonical KnowledgePackage must remain independent of the selected delivery store.
4. **Keep one canonical knowledge model.** `okc.models.knowledge_package.KnowledgePackage` remains the canonical IR for the Connect path. SQLite and Firestore are delivery/persistence boundaries; neither becomes a competing IR.
5. **Treat local mode as a trusted, single-user pilot only.** Local AuthGate bypass and client/environment-provided tenant/silo values are not authenticated authorization. Do not claim B2B or multi-tenant security from SQLite query filters or local tests alone. A business/multi-user deployment requires a separately verified trusted identity-to-tenant/silo authorization boundary and appropriate server-side enforcement.
6. **Do not expand architecture scope.** No second SQLite schema, duplicate API, broad storage abstraction rewrite, automatic dual-write, or redesign of the compiler/IR is authorized by this decision.

## Required implementation and verification

- Confirm route registrations in the current `okc/server/app.py` before editing.
- Existing Flask HTTP tests cover the three routes, empty database, valid tenant/silo, missing scope/query, and cross-tenant filtering. Add explicit same-tenant/different-silo isolation and malformed/non-object search-body/non-string-query cases; malformed requests must produce a controlled response rather than an uncaught exception.
- Verify response shapes against `localApiStore.ts` and Studio's consuming components.
- Ensure the configured SQLite path is shared by exporter and reader.
- Keep parameterized SQL and strict tenant/silo filtering; missing scope must return no data, never an unscoped query.
- Run the focused HTTP tests, P2 workflow tests, relevant reader/exporter tests, full Python suite when feasible, and Studio typecheck/build.
- Record exact commands, results, environment limitations, and commit SHA. A class-level reader test is not an HTTP integration test.
- Keep local authentication bypass explicitly limited to local pilot mode. Firebase/emulator/deployed authorization remains a separate P2/P1 evidence gate.

## Consequences

- The current architecture is retained and completed incrementally rather than redesigned.
- Studio local mode has one coherent path: Studio → local API → SQLiteKnowledgeReader → SQLite database populated by SQLiteExporter.
- Firestore remains available as an alternative Studio data source without requiring the compiler to know about Firestore.
- Local pilot convenience is not confused with secure multi-tenant business deployment.
- The three Flask read routes and basic HTTP contract tests now exist. P2 remains incomplete until the default ingest/read scopes are aligned, malformed-search and same-tenant/different-silo cases are tested, and the separate persistence/retrieval and authorization evidence gaps are resolved.

## Supersession and authority

This ADR supersedes the earlier chat-level recommendation to defer all SQLite Studio work. It does **not** supersede the existing P2 execution authority, canonical IR, source/provenance, or security requirements. If later repository evidence contradicts this record, agents must document the evidence and request a decision rather than silently changing the architecture.
