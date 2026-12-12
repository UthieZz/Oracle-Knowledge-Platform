# P2 — Architecture Reconciliation & Full-Workflow Verification

**Status:** ACCEPTED (2026-12-12, UthieZz) — local workflow, Studio read-path (KnowledgeStore + tenant_default/silo_default defaults), and route contracts verified. Deployed multi-tenant authorization remains out of scope.
**Implementation baseline inspected:** `main` at `e218296f` (2026-12-10 merge: okp2 scope fix + owner KnowledgeStore routing). OKP3 independent verification on `agent/okp3-verification-hardening` at merge `e7a9583e` (2026-12-09).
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
| Studio Knowledge Objects UI visibility | VERIFIED (local pilot) | Root cause was dual: (1) client hard defaults mismatched server (`default` vs `tenant_default`/`silo_default`) — fixed in okp2/fix-studio-read-path-scope; (2) UI components still imported FirestoreService directly — fixed by owner in `02cde6af` routing App, KnowledgeObjectsBrowser, Search, Chat, Settings through `KnowledgeStore` (default local). Owner live browser verification recorded in `docs/agent/OWNER_VERIFICATION_2026-12-10.md`. OKP3 independent code-path inspection + targeted suite 60 passed on merged tree `e7a9583e`. |
| Regression/full-suite verification | RECORDED | OKP3 2026-12-09: `PYTHONPATH=. python -m pytest tests/test_p2_e2e_workflow.py tests/test_p2_studio_read_routes.py tests/test_p2_studio_api_contract.py tests/test_p2_studio_client_defaults.py tests/test_importer_failure_modes.py tests/test_knowledge_package_integrity.py tests/test_compiler_determinism.py tests/test_evidence_span_preservation.py tests/test_sqlite_export_query_integrity.py tests/test_cross_platform_entrypoint.py -q` → **60 passed, 0 failed** in 9.63s. |
| Documentation closure | CLOSED | Status, checkpoint, and Studio visibility row reconciled to current main + owner verification. |

**Last completed action:** 2026-12-09 OKP3 DELTA_AUDIT: merged main `e218296f` into `agent/okp3-verification-hardening` as `e7a9583e`; independently verified Studio KnowledgeStore routing and expanded targeted suite (60 passed).

**Next action:** Project-owner acceptance of P2. Deployed multi-tenant authorization and client-supplied scope overrides remain intentional local-pilot limitations (out of scope). Do not start P1 without owner direction.

### Current checkpoint (reconciled 2026-12-09; runtime evidence through owner 2026-12-10)

- Implementation/runtime baseline: `main` at `e218296f` (merge of okp2 scope fix + owner KnowledgeStore routing).
- OKP3 hardening branch: `e7a9583e` (merge + docs reconciliation); Phase B deep-audit coverage retained.
- Studio visibility blocker closed by owner live verification + automated contracts (`test_p2_studio_client_defaults`, `test_upload_compile_read_with_hard_defaults`).
- Remaining out-of-scope: deployed multi-tenant authorization; GEMINI_API_KEY-gated grounded-ask tests.
