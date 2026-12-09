# ADR-0001 — Studio Local SQLite and Firestore Data Boundary

**Status:** ACCEPTED — decision retained; implementation evidence reconciled 2026-12-09  
**Decision owners:** OKP project owner  
**Scope:** Studio data access, local SQLite persistence/read path, Firestore alternative, local-pilot security boundary.

## Context

The repository already contains a local-first Studio data-mode implementation:

- `okc/exporters/sqlite_exporter.py` writes compiled KnowledgePackage data to SQLite.
- `okc/server/sqlite_reader.py` provides tenant/silo-scoped reads from `knowledge_objects`.
- `studio/src/services/localApiStore.ts` calls local API routes for dashboard, knowledge objects, search, and health.
- `studio/src/services/knowledgeStore.ts` selects local mode by default and preserves Firestore as an explicit alternative through `VITE_OKP_DATA_MODE=firestore`.
- `studio/src/components/AuthGate.tsx` bypasses Firebase authentication in local mode, which is explicitly single-user/local-pilot behavior.
- The P2 integration test verifies the Connect → KnowledgePackage IR v2 → SQLite export → SQLite reader → retriever/ContextGateway path, including EvidenceSpan continuity and cross-tenant/silo isolation at those tested boundaries.

Historical context (2026-12-01): the initial inspection found that `okc/server/app.py` lacked the `/api/dashboard`, `/api/knowledge-objects`, and `/api/search` routes expected by Studio. Those routes were subsequently registered and locked by `tests/test_p2_studio_read_routes.py` (7 passed, recorded 2026-12-01); upload/status/compile response shapes are locked by `tests/test_p2_studio_api_contract.py` (8 passed). A later live local workflow (2026-12-06) confirmed upload + compile persisted a KnowledgeObject row, but Studio's Knowledge Objects view still returned empty results. Route-level contracts are verified; the complete Studio client-to-UI visibility path remains an open P2 integration defect.

## Decision

1. **Keep the existing local-first Studio data mode.** Do not remove or replace `LocalApiStore`, `KnowledgeStore`, `SQLiteExporter`, or `SQLiteKnowledgeReader` merely to return to a Firestore-only Beta.
2. **Preserve the completed local API boundary.** The three read routes are registered in `okc/server/app.py` and covered by route tests. They must continue to use the existing `SQLiteKnowledgeReader`, configured `OKC_SQLITE_PATH`, and explicit tenant/silo scope. Remaining P2 work is to trace and prove the real Studio client/UI read path against objects written by upload + compile. Do not create a second reader, database or parallel API service.
3. **Keep Firestore as an explicit alternative, not a dual-write requirement.** `VITE_OKP_DATA_MODE=firestore` may continue to select `FirestoreService`. The compiler and canonical KnowledgePackage must remain independent of the selected delivery store.
4. **Keep one canonical knowledge model.** `okc.models.knowledge_package.KnowledgePackage` remains the canonical IR for the Connect path. SQLite and Firestore are delivery/persistence boundaries; neither becomes a competing IR.
5. **Treat local mode as a trusted, single-user pilot only.** Local AuthGate bypass and client/environment-provided tenant/silo values are not authenticated authorization. Do not claim B2B or multi-tenant security from SQLite query filters or local tests alone. A business/multi-user deployment requires a separately verified trusted identity-to-tenant/silo authorization boundary and appropriate server-side enforcement.
6. **Do not expand architecture scope.** No second SQLite schema, duplicate API, broad storage abstraction rewrite, automatic dual-write, or redesign of the compiler/IR is authorized by this decision.

## Required implementation and verification

- Preserve the existing route registrations and tests; inspect current code before changing them.
- Verify the end-to-end Studio path: compile writes a KnowledgeObject to the configured SQLite database, Studio selects the expected store and sends matching route/query/scope, the server returns the object, and the browser renders it.
- Add a regression test at the narrowest meaningful boundary that fails when the Studio read client cannot retrieve the object produced by upload + compile.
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
- P2 cannot claim the Studio local read path complete until the actual Flask routes and Studio contracts are integration-tested.

## Supersession and authority

This ADR supersedes the earlier chat-level recommendation to defer all SQLite Studio work. It does **not** supersede the existing P2 execution authority, canonical IR, source/provenance, or security requirements. If later repository evidence contradicts this record, agents must document the evidence and request a decision rather than silently changing the architecture.
