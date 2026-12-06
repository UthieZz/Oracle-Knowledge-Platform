# OKP Roadmap — Knowledge Infrastructure, Connect Reliability, and B2B Pilot
## Recent verified advances (2026-12-06)
- Studio read-path default scope aligned: localApiStore.ts and apiService.ts hard defaults changed from "default"/"default" to "tenant_default"/"silo_default" matching server. New regression test_upload_compile_read_with_hard_defaults locks upload (omit scope) → compile → read. Targeted P2 suite 20 passed. Resolves empty Knowledge Objects view after local compile. No production IR change.

**Updated:** 2026-12-06
**Basis:** Current source on branch okp2/fix-studio-read-path-scope, `docs/agent/P2_EXECUTION.md`, `docs/AGENT_COMMIT_LOG.md`, and targeted verification evidence.
Implementation, recorded test evidence, runtime verification and planned work are intentionally distinguished.

## Recent verified advances (2026-12-05)
- P2 AuthGate/Firebase rules emulator VERIFIED: `studio/tests/firestore.rules.test.mjs` (modular API, firebase 12.19.0) under Temurin JDK 21.0.5 → 5 passed, 0 failed. Locks unauthenticated deny, missing-claim deny, matching-claim allow, admin allow, write deny. Prior service registration failure resolved. Local workflow reconfirmed. No production IR change.
- Restored corrupted `docs/agent/P2_EXECUTION.md` (placeholder overwrite).
- Third regression reconfirm: 19 targeted P2 tests passed on main a042861e (0.42s). Fourth: 19 passed on main a5973db6 (0.37s) + stale routes note corrected.

**Updated:** 2026-12-05
**Basis:** Current-main source, `docs/agent/P2_EXECUTION.md`, `docs/AGENT_COMMIT_LOG.md`, and targeted verification evidence.
Implementation, recorded test evidence, runtime verification and planned work are intentionally distinguished.

## Recent verified advances (2026-12-03 run 3)
- P2 local workflow reconfirmed on main: `tests/test_p2_e2e_workflow.py` + Studio routes 19 passed. Portable Temurin JDK 21.0.5 allows Firebase emulator to start. Rules unit test fails with "Service firestore is not available" (rules-unit-testing SDK registration issue in Node ESM). Explicit host/port and older package version attempted; no resolution. No production code change.

## Recent verified advances (2026-12-03)
- P2 local workflow reconfirmed on main: `tests/test_p2_e2e_workflow.py` + Studio routes 19 passed. Portable Temurin JDK 21.0.5 allows Firebase emulator to start. Rules unit test fails with "Service firestore is not available" (rules-unit-testing SDK registration issue). No production code change.

## Recent verified advances (2026-12-01)
- Studio local read routes: implemented `/api/dashboard`, `/api/knowledge-objects`, `/api/search` in `okc/server/app.py` reusing `SQLiteKnowledgeReader`. Locked by `tests/test_p2_studio_read_routes.py` (7 passed). Fail-closed scope and cross-tenant isolation confirmed at HTTP boundary.
- Studio typecheck/build: added `studio/src/vite-env.d.ts` so `import.meta.env` is typed. `cd studio && npm run build` (tsc && vite build) exits 0. No production code or contract change.
- P2 e2e reconfirmed: `tests/test_p2_e2e_workflow.py` 4 passed. AuthGate/Firebase rules emulator still blocked (JDK 21 required; agent env has OpenJDK 17; package install restricted).

## Recent verified advances (2026-11-30)
- Full Python suite: 271 passed, 4 failed (all in `tests/test_grounded_ask.py`; GEMINI_API_KEY missing on legacy ChatService). P2 path unaffected.
- Studio/API response shapes locked by `tests/test_p2_studio_api_contract.py` (8 passed). Upload crash fixed.

## Recent verified advances (2026-11-29)
- P2 end-to-end workflow verified: `tests/test_p2_e2e_workflow.py` (4 passed). LocalFolderConnector → KnowledgePackage IR v2 → SQLiteExporter → SQLiteKnowledgeReader → KnowledgePackageRetriever → ContextGateway. Cross-scope isolation and EvidenceSpan continuity locked. No mocks on persistence/retrieval boundary.

## Recent verified advances (2026-11-27 and earlier)
- Local pilot verification: `scripts/verify_local_pilot.py` locks restart + source-update convergence. Script exits 0.
- Surface alignment: deprecation warning on legacy `run.py compiler` locked by regression.
- Multiple Connect reliability advances (journal quarantine, concurrent mutation, incremental sync, etc.) recorded in prior logs.

## Active priorities

### P2 — Architecture Reconciliation and Full-Workflow Verification
**Status:** IN PROGRESS. Runtime ownership documented. Local source-to-package, SQLite persistence-to-reader, EvidenceSpan continuity, and tenant/silo isolation at tested retrieval boundaries are VERIFIED. Upload/compile/status API response shapes are tested. Studio local read-path defaults now aligned with server hard defaults (tenant_default/silo_default); regression locks full default-scope path. Studio build green. Full-suite regression recorded. AuthGate/Firebase rules emulator VERIFIED (5 passed under JDK 21, 2026-12-05).
**Gaps:** Local AuthGate bypass/client-supplied scope is single-user pilot behavior, not business authorization. Deployed multi-tenant authorization remains unverified (out of scope for local pilot).
**Next:** Maintain ownership map and checkpoint. Confirm no regressions. Remaining open items intentional local-pilot scope and deployed auth.
**Acceptance:** See `docs/agent/P2_EXECUTION.md`. P2 is 100% only when all listed criteria have reproducible evidence.

### P1 — (subsequent after P2)
Ownership and verification gates remain sequential. Do not start until P2 acceptance criteria are met.

### P3 — Local pilot operability
**Status:** Strong progress. Config files, recovery CLI, health recovery_hints, cursor/snapshot visibility, operator guide.
**Next:** diagnostics under optional deps or further one-command packaging refinements after P2.

### P4 — Business integration
**Status:** Planned. Local-folder is the proven path.
**Next:** select one valuable, feasible, secure integration after prior gates.

### P5 — B2B validation
**Status:** Not ready. Identity, access, onboarding, tenant admin, deployment, operations, and measurable pilot outcomes required.
**Acceptance:** defined readiness evidence (not architecture claims or unit tests alone).

## Constraints
- Firebase Spark / no-cost. No unapproved paid services.
- KnowledgePackage sole canonical IR for Connect path (`okc.models`).
- Preserve pipeline: IMPORT → NORMALIZE → PROCESS → ENRICH → VALIDATE → COMPILE → PACKAGE.
- Small, reversible, tested changes. Protect unrelated work.
- Do not claim B2B readiness without evidence.
- Dual `src/` / `okc/` surfaces intentional until migration evidence exists.
