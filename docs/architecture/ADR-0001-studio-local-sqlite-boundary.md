# ADR-0001 — Studio Local SQLite and Firestore Data Boundary

**Status:** ACCEPTED — reconciled with current `main` on 2026-12-01  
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

A current-source inspection on 2026-12-01 found an important integration discrepancy: `okc/server/app.py` contains upload, compile, pipeline-status, and health routes, but does **not** register `/api/dashboard`, `/api/knowledge-objects`, or `/api/search`. The legacy `src/studio/api_server.py` has routes with those names, but it is not the configured `okc/server/app.py` runtime. Therefore, the local Studio read client currently targets routes that are not present in its documented server counterpart. Existing reader and class-level tests do not prove the Flask HTTP contract.

## Decision

1. **Keep the existing local-first Studio data mode.** Do not remove or replace `LocalApiStore`, `KnowledgeStore`, `SQLiteExporter`, or `SQLiteKnowledgeReader` merely to return to a Firestore-only Beta.
2. **Complete the existing local API boundary.** The active P2 agent must verify and, if the current source remains as inspected, implement and test the three missing read routes in `okc/server/app.py`: `GET /api/dashboard`, `GET /api/knowledge-objects`, and `POST /api/search`. They must use the existing `SQLiteKnowledgeReader`, configured `OKC_SQLITE_PATH`, and explicit tenant/silo scope. Do not create a second reader, database, or parallel Flask service.
3. **Keep Firestore as an explicit alternative, not a dual-write requirement.** `VITE_OKP_DATA_MODE=firestore` may continue to select `FirestoreService`. The compiler and canonical KnowledgePackage must remain independent of the selected delivery store.
4. **Keep one canonical knowledge model.** `okc.models.knowledge_package.KnowledgePackage` remains the canonical IR for the Connect path. SQLite and Firestore are delivery/persistence boundaries; neither becomes a competing IR.
5. **Treat local mode as a trusted, single-user pilot only.** Local AuthGate bypass and client/environment-provided tenant/silo values are not authenticated authorization. Do not claim B2B or multi-tenant security from SQLite query filters or local tests alone. A business/multi-user deployment requires a separately verified trusted identity-to-tenant/silo authorization boundary and appropriate server-side enforcement.
6. **Do not expand architecture scope.** No second SQLite schema, duplicate API, broad storage abstraction rewrite, automatic dual-write, or redesign of the compiler/IR is authorized by this decision.

## Required implementation and verification

- Confirm route registrations in the current `okc/server/app.py` before editing.
- Add Flask HTTP contract tests for all three read routes, including empty database, valid tenant/silo, cross-tenant denial-by-filter, cross-silo denial-by-filter, malformed/missing scope, and search input validation.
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
