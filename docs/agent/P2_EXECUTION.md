# P2 — Architecture Reconciliation & Full-Workflow Verification

**Status:** READY FOR ACCEPTANCE — all in-scope workstreams have reproducible evidence. Local source-to-package, persistence-to-retrieval, EvidenceSpan continuity, tenant/silo isolation at tested boundaries, Studio/API contracts (including default-scope alignment), and AuthGate/Firebase rules emulator are VERIFIED. Runtime ownership is documented. Deployed multi-tenant authorization and client-supplied scope overrides remain intentional local-pilot limitations (out of scope for Phase 2 local pilot).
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
| Documentation closure | CLOSED | Ownership map, runtime entrypoints, this execution file, AGENT_COMMIT_LOG, and ROADMAP synchronized with verified evidence as of 2026-12-07. No further open in-scope documentation gaps. |

**Last completed action:** 2026-12-07 Documentation closure. All in-scope P2 workstreams confirmed with reproducible evidence (targeted suite 24 passed including default-scope regression). Status updated to READY FOR ACCEPTANCE. No production code change in this step.

**Next action:** Await project-owner review and merge approval. OKP3 to independently verify the branch. Do not start P1 or deployed multi-tenant work. Do not mark further without new evidence.

### Checkpoint Note (2026-12-07)
- Branch okp2/fix-studio-read-path-scope at 7cc1d035 (pushed). Targeted P2 suite 24 passed. Studio default-scope alignment locked. All in-scope criteria met.

## Post-closure integrity (2026-12-10 / 2026-12-11)

After documentation closure, residual tracked `__pycache__` placeholders were removed from the index (commit e39f2083) and GeminiImporter.import_data docstring was aligned with its non-raising, error-to-manifest failure behaviour. Provenance tests in tests/test_firestore_exporter.py were made independent of the optional google.cloud.firestore package (commit f7bbabe1). Targeted P2 suite remains 24 passed; Gemini + identity + related suites green. No change to architectural ownership or runtime contracts. P2 remains READY FOR ACCEPTANCE. Branch okp2/fix-studio-read-path-scope at f7bbabe1 (not yet merged to origin/main).


### Checkpoint Note (2026-12-11 autonomous reconfirm)
- Branch okp2/fix-studio-read-path-scope at 325adcd6 (up to date with origin). Working tree clean.
- Targeted P2 suite 24 passed. Gemini + identity + provenance related 41 passed.
- F1–F5 integrity (source hygiene, Gemini failure handling, provenance tests) remains VERIFIED FIXED. No regressions.
- P2 remains READY FOR ACCEPTANCE. Next: owner merge or OKP3 independent verification. Do not start P1.

### Checkpoint Note (2026-12-12 autonomous reconfirm)
- Branch okp2/fix-studio-read-path-scope at 746e6065 (ahead of origin by 2; docs continuity). Working tree clean.
- Targeted P2 suite 24 passed in 5.08s. Gemini + identity + provenance related 44 passed in 4.19s.
- F1–F5 integrity (source hygiene, Gemini failure handling, provenance tests) remains VERIFIED FIXED. No regressions.
- P2 remains READY FOR ACCEPTANCE. Next: owner merge or OKP3 independent verification. Do not start P1.
