# P2 — Architecture Reconciliation & Full-Workflow Verification

**Status:** IN PROGRESS — core local workflow and route contracts have recorded passing evidence, but Studio Knowledge Objects visibility remains an open integration defect.
**Implementation baseline inspected:** `main` at `52fe25476dc7f371383111c53491446f64726bff` (2026-12-05), reconciled 2026-12-09 before the docs-only sync. **Documentation sync:** merged to main as `d9bd6039f34ce78df8976d64bd67b2011e32c85e` on 2026-12-09. Latest recorded local runtime evidence: 2026-12-06.
**Authority:** This document defines the P2 work and its closure criteria. Current repository code and reproducible test output outrank historical notes or estimates.

## Mission

Prove that OKP's active runtime surfaces form one understandable, supportable workflow without creating competing knowledge models or weakening provenance, permissions, or tenant/silo isolation.

P2 is not a rewrite or a mandate to merge `src/` and `okc/`. The current dual-surface arrangement is intentional until active consumers, contracts, and migration safety are evidenced.

## Locked architectural decisions

1. `okc/` owns the Connect local-folder pilot and local OKC API.
2. `okc.models.knowledge_package.KnowledgePackage` is the canonical IR for the Connect vertical slice.
3. `src/` remains the owner of the legacy compiler/desktop UI and Gemini importer until a separately evidenced migration is approved. Its distinct `src.models.knowledge_package.KnowledgePackage` is legacy, not a second canonical IR.
4. Studio (`studio/`) is a downstream React/PWA surface. It is not a parallel compiler.
5. Connectors emit events; `KnowledgeAccumulator` processes those events into the package. Connectors must not mutate the package directly.
6. Keep the established import/normalize/process/enrich/validate/compile/package responsibilities and preserve source identity, provenance, tenant and silo through every supported boundary.
7. Prefer deterministic processing. AI enrichment must not replace source traceability.
8. Do not delete, merge, or redirect legacy modules merely to make the tree look simpler. Require evidence of no remaining consumers, a migration plan, and regression coverage first.
9. Do not claim deployed authorization or B2B readiness from unit tests or local pilot verification alone.
10. Studio local SQLite mode and Firestore alternative are retained as already implemented; follow `docs/architecture/ADR-0001-studio-local-sqlite-boundary.md`. Do not create another database, reader, or Flask service.
11. Local AuthGate bypass is single-user/local-pilot behavior only, not multi-tenant authorization.

## Verified repository baseline (2026-11-28)

The following is documented in current `main`:

- `python run.py server` launches `okc.server.app` (local OKC API).
- LocalFolderConnector + KnowledgeAccumulator + SQLiteExporter + SQLiteKnowledgeReader form the verified local path.
- KnowledgePackage (okc.models) is the sole IR for this path.
- Provenance, source IDs, tenant/silo preserved through the tested boundaries.
- Permission model: pilot default keeps missing visible; explicit deny enforced; strict mode available via OKP_STRICT_PERMISSIONS.
- Studio local data mode defaults to LocalApiStore; Firestore alternative retained.
- AuthGate skips Firebase in local mode (single-user/local-pilot only).

## Current checkpoint

| Workstream | Status | Evidence / next action |
|---|---|---|
| Runtime ownership | DOCUMENTED (unknowns reduced) | `docs/IMPLEMENTATION_OWNERSHIP.md` + `docs/P2_RUNTIME_ENTRYPOINTS.md` (updated 2026-12-05 for AuthGate emulator evidence); remaining open are local-pilot scope and deployed auth. |
| Local source-to-package path | VERIFIED | `tests/test_local_folder_connector.py`, `scripts/verify_local_pilot.py`, and `tests/test_p2_e2e_workflow.py` (4 passed, reconfirmed 2026-12-05). |
| Persistence-to-retrieval workflow | VERIFIED | `tests/test_p2_e2e_workflow.py`: LocalFolderConnector → KnowledgePackage IR v2 → SQLiteExporter → SQLiteKnowledgeReader → KnowledgePackageRetriever → ContextGateway. No mocks on the persistence or retrieval boundary. |
| EvidenceSpan/source timestamp continuity | VERIFIED | Same test locks `span.span_id`, `span.timestamp`, and `evidence_ids` continuity into ContextGateway items. |
| Tenant/silo isolation at retrieval | VERIFIED | Same test locks cross-tenant and cross-silo empty results at both SQLiteKnowledgeReader and ContextGateway. |
| Studio/API contract | VERIFIED (route/API contract only) | Upload/status/compile shapes locked by `tests/test_p2_studio_api_contract.py` (8 passed). Dashboard/knowledge-objects/search routes now registered in `okc/server/app.py` and locked by `tests/test_p2_studio_read_routes.py` (7 passed). Fail-closed missing-scope behavior confirmed. Local pilot still accepts client-supplied scope. Frontend build green after vite-env.d.ts. Reconfirmed 19 targeted passed 2026-12-05. |
| AuthGate/Firebase authorization | VERIFIED (rules emulator) | Rules source identical (root + studio/firestore.rules). Unit test `studio/tests/firestore.rules.test.mjs` (modular API, firebase 12.19.0) executed under Firestore emulator (Temurin JDK 21.0.5): 5 passed, 0 failed. Locks unauthenticated deny, missing-claim deny, matching-claim allow, admin allow, write deny. Emulator execution confirmed 2026-12-05. Local AuthGate bypass remains single-user pilot only; not deployed multi-tenant authorization. |
| Studio Knowledge Objects UI visibility | BLOCKED | 2026-12-06 live local upload + compile persisted a KnowledgeObject row in `okp_local.db` for `tenant_default/silo_default`, but Studio's Knowledge Objects view returned empty results despite local mode and matching environment scope. Trace frontend mode/scope/query routing and prove the Studio read client retrieves the persisted object. |
| Regression/full-suite verification | RECORDED | Full Python suite: 271 passed, 4 failed (all in `tests/test_grounded_ask.py`, legacy ChatService; GEMINI_API_KEY missing). P2 path unaffected. Studio build: `npm run build` succeeds (tsc + vite) after adding `studio/src/vite-env.d.ts`. Targeted P2 suite reconfirmed 19 passed 2026-12-05 (three times). |
| Documentation closure | IN PROGRESS | Maintain this file, runtime map, ownership record, log and roadmap together. |

**Last completed action:** 2026-12-05 fourth regression reconfirm on main (a5973db6). 19 targeted P2 tests passed (0.37s). Corrected stale Studio routes note in runtime entrypoints. Ownership map confirmed. No production IR or permission contract change.

**Next action:** Reproduce and trace the Studio Knowledge Objects visibility defect. Inspect `studio/src/services/localApiStore.ts`, `studio/src/services/knowledgeStore.ts`, `studio/src/components/AuthGate.tsx`, the Knowledge Objects browser component, and the matching `okc/server/app.py` route/reader contract. Add a regression test that exercises the Studio client path and proves a KnowledgeObject created by upload + compile is returned for the configured tenant/silo. Fix only the demonstrated mismatch, then verify the browser/UI path. Keep local-pilot scope limitations and deployed multi-tenant authorization separate. Do not mark P2 100% until every acceptance criterion has reproducible evidence.

### Current checkpoint (reconciled 2026-12-09; latest runtime record 2026-12-06)

- Implementation/runtime baseline inspected: `52fe25476dc7f371383111c53491446f64726bff` (2026-12-05). Documentation-only agent synchronization subsequently merged to main as `d9bd6039f34ce78df8976d64bd67b2011e32c85e` (2026-12-09).
- Windows local server compatibility fix recorded at `7f20c980`; 278 offline Python tests passed on 2026-12-06, with `tests/test_grounded_ask.py` excluded because it requires `GEMINI_API_KEY`.
- **Active P2 blocker:** Local upload + compile returned HTTP 200 and wrote KnowledgeObject rows to `okp_local.db` under `tenant_default/silo_default`, but Studio's Knowledge Objects view remained empty despite local-mode and matching `.env.local` settings.
- Next run: reproduce against current main; trace Studio data-mode selection, request scope/query parameters, AuthGate and server/reader contract; add a regression test for the actual Studio read client; make the smallest proven correction; verify the UI. Do not assume the defect remains without reproducing it.
