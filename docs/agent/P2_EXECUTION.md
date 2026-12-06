# P2 — Architecture Reconciliation & Full-Workflow Verification

**Status:** IN PROGRESS — architecture ownership is documented; full cross-surface workflow and security verification are not yet proven.
**Last reconciled against:** `main`, 2026-12-05.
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
| Studio/API contract | VERIFIED (local read path) | Upload/status/compile shapes locked by `tests/test_p2_studio_api_contract.py` (8 passed). Dashboard/knowledge-objects/search routes now registered in `okc/server/app.py` and locked by `tests/test_p2_studio_read_routes.py` (7 passed + new default-scope e2e). Fail-closed missing-scope behavior confirmed. Local pilot still accepts client-supplied scope. Frontend build green after vite-env.d.ts. Targeted P2 suite 20 passed 2026-12-06 after default alignment. |
| AuthGate/Firebase authorization | VERIFIED (rules emulator) | Rules source identical (root + studio/firestore.rules). Unit test `studio/tests/firestore.rules.test.mjs` (modular API, firebase 12.19.0) executed under Firestore emulator (Temurin JDK 21.0.5): 5 passed, 0 failed. Locks unauthenticated deny, missing-claim deny, matching-claim allow, admin allow, write deny. Emulator execution confirmed 2026-12-05. Local AuthGate bypass remains single-user pilot only; not deployed multi-tenant authorization. |
| Regression/full-suite verification | RECORDED | Full Python suite: 271 passed, 4 failed (all in `tests/test_grounded_ask.py`, legacy ChatService; GEMINI_API_KEY missing). P2 path unaffected. Studio build: `npm run build` succeeds (tsc + vite) after adding `studio/src/vite-env.d.ts`. Targeted P2 suite 20 passed 2026-12-06 (default-scope alignment). |
| Documentation closure | IN PROGRESS | Maintain this file, runtime map, ownership record, log and roadmap together. |

**Last completed action:** 2026-12-06 Studio read-path default scope aligned. localApiStore.ts and apiService.ts hard defaults changed from "default"/"default" to "tenant_default"/"silo_default" matching server hard defaults. New regression test_upload_compile_read_with_hard_defaults locks upload (omit scope) → compile → read under tenant_default/silo_default. Targeted P2 suite 20 passed.

**Next action:** Maintain ownership map. Confirm no regressions on subsequent runs. Remaining open items are intentional local-pilot scope behavior (client-supplied override still accepted) and deployed multi-tenant authorization (out of scope for local pilot). Do not mark full P2 100% until all acceptance criteria have reproducible evidence.

### Checkpoint Note (2026-12-06)
- Windows local server (okc/server/app.py) and 278 offline tests verified passing (7f20c980).
- **Resolved:** Studio Knowledge Objects empty view. Frontend LocalApiStore/apiService defaults now match server hard defaults (tenant_default/silo_default). Regression test locks the full upload→compile→read path with defaults. 20 targeted passed.
